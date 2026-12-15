# Mise a jour Gestion Ecole avec sauvegarde et retour arriere automatique.
# Usage: powershell -ExecutionPolicy Bypass -File update-ecole-gestion.ps1 -ZipPath C:\chemin\maj.zip
param([Parameter(Mandatory=$true)][string]$ZipPath)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
if (-not (Test-Path $ZipPath)) { Write-Host "Fichier de mise a jour introuvable: $ZipPath"; exit 1 }

$stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$backupDir = Join-Path (Split-Path $PSScriptRoot -Parent) "ecole-gestion-backup-pre-update-$stamp"
Write-Host "1/5 Sauvegarde complete vers $backupDir ..."
robocopy $PSScriptRoot $backupDir /E /XD .venv node_modules __pycache__ .pytest_cache /NFL /NDL /NJH /NJS | Out-Null
if (-not (Test-Path (Join-Path $backupDir "ecole.db")) -and (Test-Path "ecole.db")) {
    Write-Host "ECHEC sauvegarde: ecole.db absent de la copie. Mise a jour annulee."; exit 1
}

Write-Host "2/5 Arret du backend et du watchdog (WhatsApp reste en marche)..."
Get-CimInstance Win32_Process | Where-Object {
    $_.Name -eq 'pythonw.exe' -and $_.CommandLine -match 'ecole-gestion'
} | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
Start-Sleep -Seconds 2

try {
    Write-Host "3/5 Installation du nouveau code (donnees preservees)..."
    # Le zip ne doit jamais contenir ecole.db, backups/ ou whatsapp-service/auth.
    Expand-Archive -Force $ZipPath $PSScriptRoot
    Write-Host "4/5 Dependances..."
    & ".venv\Scripts\python.exe" -m pip install -q -r requirements.txt

    Write-Host "5/5 Redemarrage et verification..."
    $cmd = '"' + (Join-Path $PSScriptRoot ".venv\Scripts\pythonw.exe") + '" "' +
           (Join-Path $PSScriptRoot "GestionEcole-Launcher.pyw") + '" --watchdog'
    Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{
        CommandLine = $cmd; CurrentDirectory = $PSScriptRoot } | Out-Null
    $ok = $false
    foreach ($i in 1..20) {
        Start-Sleep -Seconds 1
        try {
            $h = Invoke-RestMethod "http://127.0.0.1:8010/health" -TimeoutSec 2
            if ($h.ok) { $ok = $true; Write-Host "Version active: $($h.version)"; break }
        } catch { }
    }
    if (-not $ok) { throw "Le serveur ne repond pas apres mise a jour" }
    Write-Host "Mise a jour terminee. Sauvegarde conservee: $backupDir"
}
catch {
    Write-Host "ECHEC: $_"
    Write-Host "Retour arriere depuis $backupDir ..."
    robocopy $backupDir $PSScriptRoot /E /XD .venv node_modules /NFL /NDL /NJH /NJS | Out-Null
    $cmd = '"' + (Join-Path $PSScriptRoot ".venv\Scripts\pythonw.exe") + '" "' +
           (Join-Path $PSScriptRoot "GestionEcole-Launcher.pyw") + '" --watchdog'
    Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{
        CommandLine = $cmd; CurrentDirectory = $PSScriptRoot } | Out-Null
    Write-Host "Ancienne version restauree. Verifiez http://127.0.0.1:8010"
    exit 1
}
