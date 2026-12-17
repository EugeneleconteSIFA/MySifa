<#
.SYNOPSIS
    Installe et pilote le collecteur de donnees machine OPC UA sur le poste
    SIFA (Windows, PowerShell 5.1).

.DESCRIPTION
    Le collecteur (scripts/collecteur_opcua.py) lit un automate en LECTURE
    SEULE et pousse les changements de valeur a MySifa. Etude complete :
    docs/donnees-machine-opcua.md.

    Ce script :
      -Essai        lit l'automate 30 s, n'envoie rien (aucune cle requise)
      -Installer    cree l'environnement Python et la tache planifiee
      -Etat         affiche la tache et la fin du journal
      -Desinstaller retire la tache (garde le tampon et les journaux)

    Prerequis : Python 3.10 ou plus recent installe sur le poste
    (python.org, ou : winget install Python.Python.3.12).

    Configuration - dans le .env a la racine du projet :
        MYSIFA_MACHINE_URL=https://v1.mysifa.com
        MYSIFA_MACHINE_CLE=<cle API, portee machine:write>
        MYSIFA_MACHINE_SOURCE=<id de la source>
    Le reste (adresse de l'automate, rythme, bandes mortes) vient de MySifa.
    Copie facultative vers une seconde instance (v1 quand la premiere est la prod) :
        MYSIFA_MACHINE_COPIE_URL=https://v1.mysifa.com
        MYSIFA_MACHINE_COPIE_CLE=<cle API creee sur cette instance>
        MYSIFA_MACHINE_COPIE_SOURCE=<id de la source sur cette instance>
    L'automate n'est lu qu'une fois ; chaque instance a son tampon. Relancer la tache.

.EXAMPLE
    .\scripts\collecteur_opcua.ps1 -Essai
    .\scripts\collecteur_opcua.ps1 -Installer      (PowerShell en administrateur)
    .\scripts\collecteur_opcua.ps1 -Etat
#>
[CmdletBinding()]
param(
    [switch] $Essai,
    [string] $Adresse = 'opc.tcp://192.168.100.55:4840',
    [switch] $Installer,
    [switch] $Etat,
    [switch] $Desinstaller
)

$ErrorActionPreference = 'Stop'
$racine    = Split-Path -Parent $PSScriptRoot
$script    = Join-Path $racine 'scripts\collecteur_opcua.py'
$venv      = Join-Path $racine '.venv-collecteur'
$venvPy    = Join-Path $venv 'Scripts\python.exe'
$dossierLog = Join-Path $racine 'data\logs'
$envFile   = Join-Path $racine '.env'
$tache     = 'MySifa - Collecteur machine'
# Version figee : celle validee contre l'automate le 16/12/2026.
$asyncua   = 'asyncua==2.1.0'

function Reste-Args($c) {
    # Attention : en PowerShell 1..0 compte a rebours ; sans ce test, une
    # commande d'un seul mot ('python') se passerait elle-meme en argument.
    if ($c.Length -gt 1) { return ,@($c[1..($c.Length - 1)]) }
    return ,@()
}

function Trouver-Python {
    # On teste l'EXECUTION, pas la presence : l'alias du Microsoft Store
    # repond present puis echoue (cf. scripts/ci_local.sh).
    foreach ($c in @(@('py', '-3'), @('python'), @('python3'))) {
        try {
            $reste = Reste-Args $c
            $sortie = & $c[0] @reste -c 'import sys; print(sys.version_info >= (3, 10))' 2>$null
            if ($LASTEXITCODE -eq 0 -and "$sortie".Trim() -eq 'True') { return ,$c }
        } catch { }
    }
    return $null
}

function Preparer-Environnement {
    if (Test-Path $venvPy) {
        & $venvPy -c 'import asyncua' 2>$null
        if ($LASTEXITCODE -eq 0) { return }
    }
    $py = Trouver-Python
    if (-not $py) {
        Write-Host 'Python 3.10+ introuvable. Installer Python (python.org, ou :' -ForegroundColor Red
        Write-Host '  winget install Python.Python.3.12 ) puis relancer.' -ForegroundColor Red
        exit 1
    }
    Write-Host "Creation de l'environnement $venv ..."
    $reste = Reste-Args $py
    & $py[0] @reste -m venv $venv
    if ($LASTEXITCODE -ne 0) { Write-Host 'Creation du venv impossible.' -ForegroundColor Red; exit 1 }
    & $venvPy -m pip install --quiet --upgrade pip
    & $venvPy -m pip install --quiet --only-binary=cryptography $asyncua certifi
    if ($LASTEXITCODE -ne 0) { Write-Host "Installation de $asyncua impossible." -ForegroundColor Red; exit 1 }
    Write-Host "Environnement pret ($asyncua)." -ForegroundColor Green
}

if (-not (Test-Path $dossierLog)) { New-Item -ItemType Directory -Path $dossierLog -Force | Out-Null }

if ($Essai) {
    Preparer-Environnement
    & $venvPy $script --essai 30 --adresse $Adresse
    if ($LASTEXITCODE -eq 0) {
        Write-Host "Automate joignable depuis ce poste. Rien n'a ete envoye." -ForegroundColor Green
    } else {
        Write-Host "Aucune valeur lue : poste hors reseau machine, ou automate eteint." -ForegroundColor Red
    }
    exit $LASTEXITCODE
}

if ($Etat) {
    $t = Get-ScheduledTask -TaskName $tache -ErrorAction SilentlyContinue
    $admin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
        [Security.Principal.WindowsBuiltInRole]::Administrator)
    # Une tache SYSTEM est invisible hors administrateur : ne pas conclure a son absence.
    if (-not $t -and -not $admin) { Write-Host "Tache non visible sans droits administrateur : relancer -Etat en administrateur. Journal :" -ForegroundColor Yellow }
    elseif (-not $t) { Write-Host "Tache '$tache' absente." -ForegroundColor Yellow }
    else {
        $i = $t | Get-ScheduledTaskInfo
        Write-Host ("Tache : {0} - dernier lancement {1} (code {2})" -f $t.State, $i.LastRunTime, $i.LastTaskResult)
    }
    $log = Join-Path $dossierLog 'collecteur_opcua.log'
    if (Test-Path $log) { Get-Content -LiteralPath $log -Tail 15 -Encoding UTF8 }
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
    Write-Host "Tache '$tache' retiree. Tampon et journaux conserves dans data\." -ForegroundColor Green
    exit 0
}

if ($Installer) {
    if (-not (Test-Path $envFile)) { Write-Host "Fichier $envFile absent." -ForegroundColor Red; exit 1 }
    $manque = @('MYSIFA_MACHINE_URL', 'MYSIFA_MACHINE_CLE', 'MYSIFA_MACHINE_SOURCE') | Where-Object {
        -not (Select-String -LiteralPath $envFile -Pattern "^\s*$_\s*=\s*\S" -Quiet)
    }
    if ($manque) { Write-Host ("A renseigner dans .env : " + ($manque -join ', ')) -ForegroundColor Red; exit 1 }

    Preparer-Environnement
    $arguments = "`"$script`" --env `"$envFile`" --journal `"$dossierLog`""
    $action    = New-ScheduledTaskAction -Execute $venvPy -Argument $arguments -WorkingDirectory $racine
    $principal = New-ScheduledTaskPrincipal -UserId 'SYSTEM' -LogonType ServiceAccount -RunLevel Highest
    # Duree illimitee : sans ExecutionTimeLimit 0, Windows tue la tache apres 72 h.
    # Relance toutes les minutes en cas d'arret anormal, et jamais deux instances.
    $reglages  = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -StartWhenAvailable `
                   -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 9999 `
                   -RestartInterval (New-TimeSpan -Minutes 1) -AllowStartIfOnBatteries `
                   -DontStopIfGoingOnBatteries
    # Au demarrage du poste, plus un filet quotidien si toutes les relances ont echoue.
    $demarrage = New-ScheduledTaskTrigger -AtStartup
    $filet     = New-ScheduledTaskTrigger -Daily -At '04:30'
    Register-ScheduledTask -TaskName $tache -Force -Action $action -Principal $principal `
        -Settings $reglages -Trigger @($demarrage, $filet) | Out-Null
    Start-ScheduledTask -TaskName $tache
    Write-Host "Tache '$tache' installee et demarree." -ForegroundColor Green
    Write-Host 'Suivi : .\scripts\collecteur_opcua.ps1 -Etat'
    exit 0
}

Write-Host 'Preciser -Essai, -Installer, -Etat ou -Desinstaller (voir Get-Help).'
exit 1
