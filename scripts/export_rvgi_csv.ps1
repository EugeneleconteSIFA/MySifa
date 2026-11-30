<#
    export_rvgi_csv.ps1 - MySifa
    ============================

    Export LECTURE SEULE de la base HFSQL de l'ERP RVGI (sifa_cs) vers des CSV,
    pour alimenter le miroir `erp_mirror.db` de MySifa.

    Aucune ecriture sur l'ERP : uniquement SELECT.

    Ce que le script garantit
    -------------------------
      - `corbeille = 0` : seules les lignes vivantes sortent, sur toutes les
        tables qui portent le marqueur. RVGI ne supprime pas, il marque.
      - Colonnes sensibles JAMAIS lues : mots de passe salaries et acces FTP
        clients / fournisseurs sont retires de la liste de colonnes AVANT la
        requete (cf. $COLS_INTERDITES). La valeur n'entre jamais en memoire.
      - Tables de mots de passe jamais ouvertes ($TABLES_INTERDITES).
      - Vue PHYSIQUE des colonnes : les tableaux WinDev sortent depiles
        (`pafou1`, `pafou1_2`, ... `pafou1_10`), c'est ce que le miroir stocke.

    Sorties
    -------
      <Dossier>\<table>.csv        un fichier par table, UTF-8 BOM, separateur ;
      <Dossier>\_manifeste.json    tables, colonnes, lignes, filtre applique

    Le dossier par defaut est `data\rvgi_export\`, ignore par git : ces fichiers
    contiennent des noms de clients, des adresses et des prix reels.

    Identifiants
    ------------
    Trois sources, par ordre de priorite :

      1. les variables d'environnement du processus ($env:HFSQL_UID...) ;
      2. le fichier .env a la racine du projet - c'est la voie normale ;
      3. rien : le script s'arrete en le disant.

    Dans .env (fichier deja ignore par git) :

        HFSQL_CONN=provider=PCSoft.HFSQL;initial catalog=sifa_cs;data source=192.168.100.199:4949;extended properties="Language=ISO-8859-1"
        HFSQL_UID=compte_lecture
        HFSQL_PWD=le_mot_de_passe

    Le Planificateur de taches Windows n'herite pas des variables d'un
    terminal : pour la synchro planifiee, le .env est la seule voie qui marche.

    Usage
    -----
        .\scripts\export_rvgi_csv.ps1                     # tout le perimetre
        .\scripts\export_rvgi_csv.ps1 -Domaine cde,fic    # deux domaines
        .\scripts\export_rvgi_csv.ps1 -Tables cde_entete,cde_ligne
        .\scripts\export_rvgi_csv.ps1 -Max 2000           # echantillon rapide
#>
[CmdletBinding()]
param(
    [string[]] $Tables,
    [string[]] $Domaine,
    [int]      $Max = 0,
    [int]      $Bloc = 2000,
    [string]   $Dossier
)

$ErrorActionPreference = 'Stop'

# -- Configuration ----------------------------------------------------
$CONN_DEFAUT = 'provider=PCSoft.HFSQL;initial catalog=sifa_cs;data source=192.168.100.199:4949;extended properties="Language=ISO-8859-1"'
$Timeout    = 120

# Lecture du .env : une cle par ligne, `CLE=valeur`. La valeur peut contenir
# des `=` (la chaine de connexion en est pleine) : on coupe au PREMIER seulement.
# Les guillemets qui entourent toute la valeur sont retires ; ceux qui sont
# dedans - `extended properties="..."` - sont gardes tels quels.
function Read-DotEnv {
    param([string]$Chemin)
    $valeurs = @{}
    if (-not (Test-Path $Chemin)) { return $valeurs }
    foreach ($ligne in (Get-Content -LiteralPath $Chemin -Encoding UTF8)) {
        $l = $ligne.Trim()
        if (-not $l -or $l.StartsWith('#')) { continue }
        $i = $l.IndexOf('=')
        if ($i -lt 1) { continue }
        $cle = $l.Substring(0, $i).Trim()
        $val = $l.Substring($i + 1).Trim()
        if ($val.Length -ge 2) {
            if (($val.StartsWith('"') -and $val.EndsWith('"')) -or
                ($val.StartsWith("'") -and $val.EndsWith("'"))) {
                $val = $val.Substring(1, $val.Length - 2)
            }
        }
        $valeurs[$cle] = $val
    }
    return $valeurs
}

$racineProjet = Split-Path -Parent $PSScriptRoot
$dotenv = Read-DotEnv (Join-Path $racineProjet '.env')

function Get-Param {
    param([string]$Nom, [string]$Defaut = $null)
    $duProcessus = [Environment]::GetEnvironmentVariable($Nom)
    if ($duProcessus) { return $duProcessus }
    if ($dotenv.ContainsKey($Nom) -and $dotenv[$Nom]) { return $dotenv[$Nom] }
    return $Defaut
}

$ConnStr    = Get-Param 'HFSQL_CONN' $CONN_DEFAUT
$Uid        = Get-Param 'HFSQL_UID'
$MotDePasse = Get-Param 'HFSQL_PWD'

# Jamais lues. Mots de passe salaries en clair, acces FTP clients/fournisseurs.
$COLS_INTERDITES = @('mdp','mdpbloq','pasmail','inftpmdp','ftpmdp','inftp','ftp')

# Jamais ouvertes. Tables de mots de passe applicatifs.
$TABLES_INTERDITES = @('gen_mdp','gen_mdpsal')

# Perimetre : les tables qui portent des ecrans. Un domaine = un prefixe.
$PERIMETRE = [ordered]@{
    'fic' = @('fic_art','fic_artv','fic_arta','fic_artc','fic_clt','fic_clta',
              'fic_fou','fic_foui','fic_depot','fic_pays','fic_ua','fic_uc',
              'fic_uv','fic_tva','fic_reg','fic_para','fic_rep','fic_tar')
    'mat' = @('mat_mat','mat_fmat','mat_nomen')
    'mac' = @('mac_pro','mac_tra','mac_ptps')
    'out' = @('out_dec','out_deca','out_cyl')
    'gen' = @('gen_sala','gen_soc')
    'dev' = @('dev_entete','dev_ligne')
    'cde' = @('cde_entete','cde_ligne','cde_exped')
    'cdm' = @('cdm_entete','cdm_ligne','cdm_appel')
    'liv' = @('liv_entete','liv_ligne')
    'vte' = @('vte_entete','vte_ligne')
    'ecc' = @('ecc_ech','ecc_reg')
    'col' = @('col_ligne')
    'cdf' = @('cdf_entete','cdf_ligne')
    'lif' = @('lif_ligne')
    'vtf' = @('vtf_entete','vtf_ligne')
    'stk' = @('stk_hist')
    'stm' = @('stm_hist')
    'gpr' = @('gpr_ff','gpr_ff1','gpr_gpr','gpr_mat')
    'cdi' = @('cdi_entete','cdi_ligne','cdi_res')
    'aof' = @('aof_entete','aof_ligne')
    'cpr' = @('cpr_pv')
}

if (-not $Dossier) {
    $racine  = Split-Path -Parent $PSScriptRoot
    $Dossier = Join-Path $racine 'data\rvgi_export'
}
if (-not (Test-Path $Dossier)) { New-Item -ItemType Directory -Path $Dossier -Force | Out-Null }

# -- Selection --------------------------------------------------------
$voulues = New-Object System.Collections.ArrayList
if ($Tables) {
    foreach ($t in $Tables) { [void]$voulues.Add($t.ToLower()) }
} elseif ($Domaine) {
    foreach ($d in $Domaine) {
        $k = $d.ToLower()
        if ($PERIMETRE.Contains($k)) { foreach ($t in $PERIMETRE[$k]) { [void]$voulues.Add($t) } }
        else { Write-Host ("Domaine inconnu : {0}" -f $d) -ForegroundColor Yellow }
    }
} else {
    foreach ($k in $PERIMETRE.Keys) { foreach ($t in $PERIMETRE[$k]) { [void]$voulues.Add($t) } }
}
$voulues = @($voulues | Where-Object { $TABLES_INTERDITES -notcontains $_ } | Select-Object -Unique)

if ($voulues.Count -eq 0) { Write-Host 'Aucune table selectionnee.' -ForegroundColor Yellow; exit 1 }

# -- Outils -----------------------------------------------------------
$CULTURE = [System.Globalization.CultureInfo]::InvariantCulture

function Get-NomCite {
    param([string]$Nom)
    if ($Nom -match '^[A-Za-z_][A-Za-z0-9_]*$') { return $Nom }
    return '"' + $Nom + '"'
}

# Mise en forme CSV en code compile. En PowerShell, deux appels de fonction par
# cellule (formater, proteger) coutaient ~6 ms par ligne de 90 colonnes : 8 min
# pour cde_entete, 88 min pour l'export complet, alors que HFSQL rend la table
# entiere en moins d'une seconde. Meme sortie, octet pour octet, que les
# anciennes fonctions Format-Valeur / Protege-Csv.
if (-not ('MySifaCsv' -as [type])) {
    Add-Type -TypeDefinition @'
using System;
using System.Globalization;
using System.IO;
using System.Text;

public static class MySifaCsv {
    static readonly CultureInfo C = CultureInfo.InvariantCulture;
    static readonly char[] Speciaux = new char[] { ';', '"', '\r', '\n' };

    public static string Valeur(object v) {
        if (v == null || v is DBNull) return "";
        if (v is DateTime) return ((DateTime)v).ToString("yyyy-MM-dd HH:mm:ss", C);
        if (v is bool) return ((bool)v) ? "1" : "0";
        if (v is string) return (string)v;
        // Un tableau sortait de [string] PowerShell en elements separes d'un espace.
        Array a = v as Array;
        if (a != null) {
            StringBuilder sb = new StringBuilder();
            foreach (object x in a) { if (sb.Length > 0) sb.Append(' '); sb.Append(Valeur(x)); }
            return sb.ToString();
        }
        IFormattable f = v as IFormattable;
        if (f != null) return f.ToString(null, C);
        return v.ToString();
    }

    public static string Protege(string s) {
        if (s == null) return "";
        if (s.IndexOfAny(Speciaux) < 0) return s;
        return "\"" + s.Replace("\"", "\"\"") + "\"";
    }

    // Ecrit un paquet rendu par Recordset.GetRows (indexe [colonne, ligne]).
    // `reste` < 0 : tout le paquet ; sinon au plus `reste` lignes. Rend le
    // nombre de lignes ecrites.
    public static int Ecrire(TextWriter w, object[,] paquet, int reste) {
        int nbCol = paquet.GetLength(0);
        int nbLig = paquet.GetLength(1);
        if (reste >= 0 && reste < nbLig) nbLig = reste;
        StringBuilder sb = new StringBuilder(1024);
        for (int r = 0; r < nbLig; r++) {
            sb.Length = 0;
            for (int c = 0; c < nbCol; c++) {
                if (c > 0) sb.Append(';');
                sb.Append(Protege(Valeur(paquet[c, r])));
            }
            w.WriteLine(sb.ToString());
        }
        return nbLig;
    }
}
'@
}

# -- Connexion --------------------------------------------------------
Write-Host ("Process PowerShell : {0} bits" -f $(if ([Environment]::Is64BitProcess) { 64 } else { 32 })) -ForegroundColor DarkGray
$source = if ([Environment]::GetEnvironmentVariable('HFSQL_UID')) { 'terminal' } elseif ($dotenv.ContainsKey('HFSQL_UID')) { '.env' } else { 'aucune' }
Write-Host ("Identifiants       : {0} (compte {1})" -f $source, $(if ($Uid) { $Uid } else { '-' })) -ForegroundColor DarkGray

$chaine = $ConnStr
if ($Uid -and ($ConnStr -notmatch '(?i)user\s*id')) {
    $chaine = "$ConnStr;User ID=$Uid;Password=$MotDePasse"
}

if (-not $Uid) {
    Write-Host ''
    Write-Host 'Identifiants HFSQL absents.' -ForegroundColor Red
    Write-Host ("Ajouter HFSQL_UID et HFSQL_PWD dans {0}" -f (Join-Path $racineProjet '.env')) -ForegroundColor Yellow
    Write-Host 'ou les definir dans le terminal ($env:HFSQL_UID = ...).' -ForegroundColor Yellow
    exit 1
}

function Ouvrir-Connexion {
    $c = New-Object -ComObject ADODB.Connection
    $c.ConnectionTimeout = $Timeout
    $c.CommandTimeout    = $Timeout
    $c.Open($chaine)
    return $c
}

try {
    $conn = Ouvrir-Connexion
} catch {
    Write-Host ''
    Write-Host "Connexion impossible : $($_.Exception.Message)" -ForegroundColor Red
    Write-Host 'Pistes : provider 32 bits (relancer depuis SysWOW64), chaine HFSQL_CONN incomplete,' -ForegroundColor Yellow
    Write-Host 'identifiants absents, ou poste hors reseau SIFA.' -ForegroundColor Yellow
    exit 1
}
Write-Host 'Connecte.' -ForegroundColor Green
Write-Host ("{0} table(s) a exporter vers {1}" -f $voulues.Count, $Dossier)
Write-Host ''

# -- Export -----------------------------------------------------------
$manifeste = New-Object System.Collections.ArrayList
$totalLignes = 0

function Exporter-Table {
    param([string]$table)

    Write-Host ("{0,-16}" -f $table) -NoNewline

    # 1. Colonnes physiques : metadonnees seules, aucune valeur lue.
    $cols = New-Object System.Collections.ArrayList
    try {
        $rsm = New-Object -ComObject ADODB.Recordset
        $rsm.MaxRecords = 1
        $rsm.Open(("SELECT * FROM {0}" -f (Get-NomCite $table)), $script:conn, 0, 1, 1)
        for ($i = 0; $i -lt $rsm.Fields.Count; $i++) {
            [void]$cols.Add([string]$rsm.Fields.Item($i).Name)
        }
        $rsm.Close()
    } catch {
        Write-Host (" ECHEC lecture du schema : {0}" -f $_.Exception.Message) -ForegroundColor Red
        [void]$manifeste.Add([pscustomobject]@{ table = $table; erreur = $_.Exception.Message })
        return $false
    }

    if ($cols.Count -eq 0) {
        Write-Host ' vide (aucune colonne physique).' -ForegroundColor DarkGray
        [void]$manifeste.Add([pscustomobject]@{ table = $table; lignes = 0; colonnes = @(); note = 'aucune colonne physique' })
        return $false
    }

    $aCorbeille = $false
    $gardees = New-Object System.Collections.ArrayList
    $retirees = New-Object System.Collections.ArrayList
    foreach ($c in $cols) {
        if ($c -eq 'corbeille') { $aCorbeille = $true }
        if ($COLS_INTERDITES -contains $c.ToLower()) { [void]$retirees.Add($c); continue }
        [void]$gardees.Add($c)
    }

    # 2. Requete sur colonnes explicites - les interdites ne sont jamais demandees.
    $listeCols = ($gardees | ForEach-Object { Get-NomCite $_ }) -join ', '
    $filtre = if ($aCorbeille) { ' WHERE corbeille = 0' } else { '' }
    $sql = "SELECT $listeCols FROM $(Get-NomCite $table)$filtre"

    $chemin = Join-Path $Dossier ("{0}.csv" -f $table)
    $nb = 0
    $blocTable = if ($Max -gt 0) { [Math]::Min($Bloc, $Max) } else { $Bloc }
    try {
        $rs = New-Object -ComObject ADODB.Recordset
        # MaxRecords n'est pas honore par le provider HFSQL : la coupe se fait
        # a l'ecriture, ligne a ligne, et le bloc de lecture est reduit pour ne
        # pas ramener 2 000 lignes quand on en demande 500.
        if ($Max -gt 0) { $rs.MaxRecords = $Max }
        $rs.Open($sql, $script:conn, 0, 1, 1)   # adOpenForwardOnly, adLockReadOnly, adCmdText

        $enc = New-Object System.Text.UTF8Encoding($true)
        $sw  = New-Object System.IO.StreamWriter($chemin, $false, $enc)
        try {
            $sw.WriteLine((($gardees | ForEach-Object { [MySifaCsv]::Protege($_) }) -join ';'))

            while (-not $rs.EOF) {
                $paquet = $rs.GetRows($blocTable)
                $reste = if ($Max -gt 0) { $Max - $nb } else { -1 }
                $nb += [MySifaCsv]::Ecrire($sw, $paquet, $reste)
                if ($Max -gt 0 -and $nb -ge $Max) { break }
            }
        } finally {
            $sw.Flush(); $sw.Close(); $sw.Dispose()
        }
        $rs.Close()
    } catch {
        Write-Host (" ECHEC : {0}" -f $_.Exception.Message) -ForegroundColor Red
        [void]$manifeste.Add([pscustomobject]@{ table = $table; erreur = $_.Exception.Message })
        return $false
    }

    $script:totalLignes += $nb
    $taille = 0
    try { $taille = (Get-Item $chemin).Length } catch { $taille = 0 }
    $suffixe = ''
    if ($retirees.Count -gt 0) { $suffixe = (" - {0} colonne(s) sensible(s) exclue(s)" -f $retirees.Count) }
    if (-not $aCorbeille)      { $suffixe += ' - pas de colonne corbeille' }
    Write-Host (" {0,9:N0} lignes  {1,7:N0} Ko{2}" -f $nb, ($taille / 1KB), $suffixe) -ForegroundColor Green

    [void]$manifeste.Add([pscustomobject]@{
        table            = $table
        fichier          = ("{0}.csv" -f $table)
        lignes           = $nb
        octets           = $taille
        filtre_corbeille = $aCorbeille
        colonnes         = @($gardees)
        colonnes_exclues = @($retirees)
        tronque          = ($Max -gt 0 -and $nb -ge $Max)
    })

    return $true
}

# Le pilote HFSQL peut rendre une erreur interne (72326) qui tue la connexion :
# toutes les tables suivantes echouent alors sur "La connexion <sifa_cs> est
# inconnue" (72901), et un export de 3 tables sur 61 passe pour un succes.
# On verifie donc l'etat avant chaque table, on rouvre si besoin, et on repasse
# une fois sur celles qui sont tombees.
function Assurer-Connexion {
    try { if ($script:conn -and $script:conn.State -eq 1) { return $true } } catch { }
    Write-Host '  connexion perdue, reouverture...' -ForegroundColor Yellow
    try { if ($script:conn) { $script:conn.Close() } } catch { }
    try {
        $script:conn = Ouvrir-Connexion
        return $true
    } catch {
        Write-Host ("  reouverture impossible : {0}" -f $_.Exception.Message) -ForegroundColor Red
        return $false
    }
}

$echecs = New-Object System.Collections.ArrayList
foreach ($table in $voulues) {
    if (-not (Assurer-Connexion)) { break }
    if (-not (Exporter-Table $table)) { [void]$echecs.Add($table) }
}

if ($echecs.Count -gt 0) {
    Write-Host ''
    Write-Host ("Seconde passe sur {0} table(s) en echec." -f $echecs.Count) -ForegroundColor Yellow
    $restants = @($echecs)
    $echecs.Clear()
    foreach ($table in $restants) {
        # Connexion neuve : c'est elle qui a lache au premier passage.
        try { if ($conn) { $conn.Close() } } catch { }
        $conn = $null
        if (-not (Assurer-Connexion)) { break }
        # On retire la trace de l'echec precedent avant de reessayer.
        foreach ($vieux in @($manifeste | Where-Object { $_.table -eq $table })) {
            [void]$manifeste.Remove($vieux)
        }
        if (-not (Exporter-Table $table)) { [void]$echecs.Add($table) }
    }
}

if ($echecs.Count -gt 0) {
    Write-Host ''
    Write-Host ("{0} table(s) restent en echec : {1}" -f $echecs.Count, ($echecs -join ', ')) -ForegroundColor Red
}
try { if ($conn) { $conn.Close() } } catch { }

# -- Manifeste --------------------------------------------------------
$meta = [pscustomobject]@{
    genere_le  = (Get-Date).ToString('yyyy-MM-ddTHH:mm:ss')
    base       = 'sifa_cs'
    erp        = 'RVGI'
    source     = ($ConnStr -split ';extended')[0]
    separateur = ';'
    encodage   = 'UTF-8 (BOM)'
    date_format= 'yyyy-MM-dd HH:mm:ss'
    max_lignes = $Max
    tables     = @($manifeste)
}
$cheminManifeste = Join-Path $Dossier '_manifeste.json'
$meta | ConvertTo-Json -Depth 6 | Set-Content -Path $cheminManifeste -Encoding UTF8

Write-Host ''
Write-Host ("Termine : {0:N0} lignes dans {1}" -f $totalLignes, $Dossier) -ForegroundColor Green
Write-Host ("Manifeste : {0}" -f $cheminManifeste) -ForegroundColor DarkGray
Write-Host ''
Write-Host 'Ces CSV contiennent des donnees reelles (clients, adresses, prix).' -ForegroundColor Yellow
Write-Host 'Le dossier data\rvgi_export\ est ignore par git - le laisser la.' -ForegroundColor Yellow

# Un export partiel ne doit pas passer pour un succes aupres de l'appelant.
if ($echecs.Count -gt 0) { exit 2 }
exit 0
