<#
.SYNOPSIS
    Installe et pilote le collecteur « station d'épaisseur de colle » sur le
    poste SIFA (Windows, PowerShell 5.1) — DELL-INTEGR.

.DESCRIPTION
    Le collecteur (scripts/collecteur_epaisseur_colle.py) interroge l'API de
    lecture de la station (Node-RED, 192.168.100.189:1880) en LECTURE SEULE et
    relaie les mesures a MySifa, par le meme bridge que le collecteur OPC UA.
    Aucune dependance : urllib/json de la bibliotheque standard, donc pas de
    venv — juste Python 3 sur le poste.

    Ce script :
      -Essai        lit la station et affiche, n'envoie rien (jeton requis)
      -Installer    cree la tache planifiee (PowerShell en administrateur)
      -Etat         affiche la tache et la fin du journal
      -Desinstaller retire la tache (garde les journaux)

    Prerequis : Python 3.8+ installe (python.org, ou winget install Python.Python.3.12).

    Configuration — dans le .env a la racine du projet (celui du collecteur OPC UA) :
        MYSIFA_COLLE_STATION=http://192.168.100.189:1880
        MYSIFA_COLLE_JETON=<jeton Bearer fourni par le prestataire>
        MYSIFA_COLLE_SOURCE=<id de la source ; 2 sur v1, a confirmer sur prod>
        # MYSIFA_COLLE_URL / MYSIFA_COLLE_CLE : facultatifs, retombent sinon sur
        # MYSIFA_MACHINE_URL / MYSIFA_MACHINE_CLE deja presents pour l'OPC UA.

.EXAMPLE
    .\scripts\collecteur_epaisseur_colle.ps1 -Essai
    .\scripts\collecteur_epaisseur_colle.ps1 -Installer     (PowerShell en administrateur)
    .\scripts\collecteur_epaisseur_colle.ps1 -Etat
#>
[CmdletBinding()]
param(
    [switch] $Essai,
    [switch] $Installer,
    [switch] $Etat,
    [switch] $Desinstaller
)

$ErrorActionPreference = 'Stop'
$racine     = Split-Path -Parent $PSScriptRoot
$script     = Join-Path $racine 'scripts\collecteur_epaisseur_colle.py'
$dossierLog = Join-Path $racine 'data\logs'
$journal    = Join-Path $dossierLog 'collecteur_colle.log'
$envFile    = Join-Path $racine '.env'
$tache      = 'MySifa - Collecteur epaisseur colle'

function Reste-Args($c) {
    # En PowerShell, 1..0 compte a rebours ; sans ce test une commande d'un seul
    # mot ('python') se passerait elle-meme en argument.
    if ($c.Length -gt 1) { return ,@($c[1..($c.Length - 1)]) }
    return ,@()
}

function Trouver-PythonExe {
    # On teste l'EXECUTION, pas la presence : l'alias du Microsoft Store repond
    # present puis echoue. Retourne le chemin complet de python.exe (pour la tache).
    foreach ($c in @(@('py', '-3'), @('python'), @('python3'))) {
        try {
            $reste = Reste-Args $c
            $ok = & $c[0] @reste -c 'import sys; print(sys.version_info >= (3, 8))' 2>$null
            if ($LASTEXITCODE -eq 0 -and "$ok".Trim() -eq 'True') {
                $exe = & $c[0] @reste -c 'import sys; print(sys.executable)' 2>$null
                if ($LASTEXITCODE -eq 0 -and $exe) { return "$exe".Trim() }
            }
        } catch { }
    }
    return $null
}

if (-not (Test-Path $dossierLog)) { New-Item -ItemType Directory -Path $dossierLog -Force | Out-Null }

if ($Essai) {
    $pyExe = Trouver-PythonExe
    if (-not $pyExe) {
        Write-Host 'Python 3.8+ introuvable. Installer Python (python.org, ou :' -ForegroundColor Red
        Write-Host '  winget install Python.Python.3.12 ) puis relancer.' -ForegroundColor Red
        exit 1
    }
    & $pyExe $script --env $envFile --essai
    if ($LASTEXITCODE -eq 0) {
        Write-Host "Station joignable depuis ce poste. Rien n'a ete envoye." -ForegroundColor Green
    } else {
        Write-Host "Echec : station injoignable, jeton absent/invalide, ou .env incomplet." -ForegroundColor Red
    }
    exit $LASTEXITCODE
}

if ($Etat) {
    $t = Get-ScheduledTask -TaskName $tache -ErrorAction SilentlyContinue
    $admin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
        [Security.Principal.WindowsBuiltInRole]::Administrator)
    if (-not $t -and -not $admin) { Write-Host "Tache non visible sans droits administrateur : relancer -Etat en administrateur. Journal :" -ForegroundColor Yellow }
    elseif (-not $t) { Write-Host "Tache '$tache' absente." -ForegroundColor Yellow }
    else {
        $i = $t | Get-ScheduledTaskInfo
        Write-Host ("Tache : {0} - dernier lancement {1} (code {2})" -f $t.State, $i.LastRunTime, $i.LastTaskResult)
    }
    if (Test-Path $journal) { Get-Content -LiteralPath $journal -Tail 15 -Encoding UTF8 }
    exit 0
}

if ($Desinstaller -or $Installer) {
    $admin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
        [Security.Principal.WindowsBuiltInRole]::Administrator)
    if (-not $admin) {
        Write-Host 'Lancer PowerShell EN ADMINISTRATEUR.' -ForegroundColor Red
        exit 1
    }
}

if ($Desinstaller) {
    Stop-ScheduledTask -TaskName $tache -ErrorAction SilentlyContinue
    Unregister-ScheduledTask -TaskName $tache -Confirm:$false -ErrorAction SilentlyContinue
    Write-Host "Tache '$tache' retiree. Journaux conserves dans data\logs." -ForegroundColor Green
    exit 0
}

if ($Installer) {
    if (-not (Test-Path $envFile)) { Write-Host "Fichier $envFile absent." -ForegroundColor Red; exit 1 }
    $manque = @('MYSIFA_COLLE_STATION', 'MYSIFA_COLLE_JETON', 'MYSIFA_COLLE_SOURCE') | Where-Object {
        -not (Select-String -LiteralPath $envFile -Pattern "^\s*$_\s*=\s*\S" -Quiet)
    }
    if ($manque) { Write-Host ("A renseigner dans .env : " + ($manque -join ', ')) -ForegroundColor Red; exit 1 }
    # L'URL et la cle du bridge retombent sur MYSIFA_MACHINE_* si MYSIFA_COLLE_* absents.
    $aUrl = (Select-String -LiteralPath $envFile -Pattern "^\s*(MYSIFA_COLLE_URL|MYSIFA_MACHINE_URL)\s*=\s*\S" -Quiet)
    $aCle = (Select-String -LiteralPath $envFile -Pattern "^\s*(MYSIFA_COLLE_CLE|MYSIFA_MACHINE_CLE)\s*=\s*\S" -Quiet)
    if (-not $aUrl -or -not $aCle) {
        Write-Host "A renseigner dans .env : MYSIFA_COLLE_URL + MYSIFA_COLLE_CLE (ou MYSIFA_MACHINE_URL + MYSIFA_MACHINE_CLE)." -ForegroundColor Red
        exit 1
    }

    $pyExe = Trouver-PythonExe
    if (-not $pyExe) {
        Write-Host 'Python 3.8+ introuvable. Installer Python puis relancer.' -ForegroundColor Red
        exit 1
    }
    $arguments = "`"$script`" --env `"$envFile`" --journal `"$journal`""
    $action    = New-ScheduledTaskAction -Execute $pyExe -Argument $arguments -WorkingDirectory $racine
    $principal = New-ScheduledTaskPrincipal -UserId 'SYSTEM' -LogonType ServiceAccount -RunLevel Highest
    # Duree illimitee (sinon Windows tue la tache apres 72 h), relance en cas
    # d'arret anormal, jamais deux instances.
    $reglages  = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -StartWhenAvailable `
                   -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 9999 `
                   -RestartInterval (New-TimeSpan -Minutes 1) -AllowStartIfOnBatteries `
                   -DontStopIfGoingOnBatteries
    $demarrage = New-ScheduledTaskTrigger -AtStartup
    $filet     = New-ScheduledTaskTrigger -Daily -At '04:35'
    Register-ScheduledTask -TaskName $tache -Force -Action $action -Principal $principal `
        -Settings $reglages -Trigger @($demarrage, $filet) | Out-Null
    Start-ScheduledTask -TaskName $tache
    Write-Host "Tache '$tache' installee et demarree." -ForegroundColor Green
    Write-Host 'Suivi : .\scripts\collecteur_epaisseur_colle.ps1 -Etat'
    exit 0
}

Write-Host 'Preciser -Essai, -Installer, -Etat ou -Desinstaller (voir Get-Help).'
exit 1
