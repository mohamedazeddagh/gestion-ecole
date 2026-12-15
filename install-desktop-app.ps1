param(
    [switch]$AutoStart,
    [switch]$NoAutoStart,
    [switch]$RemoveAutoStart,
    [switch]$Launch
)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$pythonw = Join-Path $PSScriptRoot ".venv\Scripts\pythonw.exe"
if (-not (Test-Path $pythonw)) {
    Write-Host "Environnement introuvable. Lancez d'abord Installer-Ecole-Gestion.bat."
    exit 1
}
$launcher = Join-Path $PSScriptRoot "GestionEcole-Launcher.pyw"

# Icon: custom logo.ico if present, else the default Gestion Ecole icon.
$icon = Join-Path $PSScriptRoot "gestion-ecole.ico"
$customIcon = Join-Path $PSScriptRoot "logo.ico"
if (Test-Path $customIcon) { $icon = $customIcon }

$shell = New-Object -ComObject WScript.Shell
function New-AppShortcut($path, $arguments) {
    $shortcut = $shell.CreateShortcut($path)
    $shortcut.TargetPath = $pythonw
    $shortcut.Arguments = $arguments
    $shortcut.WorkingDirectory = $PSScriptRoot
    $shortcut.Description = "Gestion Ecole"
    if (Test-Path $icon) { $shortcut.IconLocation = $icon }
    $shortcut.Save()
}

$desktop = [Environment]::GetFolderPath("Desktop")
New-AppShortcut (Join-Path $desktop "Gestion Ecole.lnk") ('"' + $launcher + '"')
$startMenu = Join-Path ([Environment]::GetFolderPath("Programs")) "Gestion Ecole.lnk"
New-AppShortcut $startMenu ('"' + $launcher + '"')
Write-Host "Raccourci 'Gestion Ecole' cree sur le Bureau et dans le menu Demarrer."

# Auto-start + watchdog at Windows logon is ON by default: services start
# hidden and are restarted automatically if they die. Opt out with
# -NoAutoStart (or remove an existing one with -RemoveAutoStart).
$startup = Join-Path ([Environment]::GetFolderPath("Startup")) "Gestion Ecole.lnk"
if ($RemoveAutoStart -or $NoAutoStart) {
    if (Test-Path $startup) { Remove-Item $startup -Force }
    Write-Host "Demarrage automatique desactive."
} else {
    New-AppShortcut $startup ('"' + $launcher + '" --watchdog')
    Write-Host "Demarrage automatique + surveillance actives (services au demarrage de Windows, redemarrage auto si arret)."
    # Start the watchdog now too, so protection applies without a logoff.
    Start-Process $pythonw -ArgumentList ('"' + $launcher + '" --watchdog') -WorkingDirectory $PSScriptRoot
}

if ($Launch) {
    Start-Process $pythonw -ArgumentList ('"' + $launcher + '"') -WorkingDirectory $PSScriptRoot
}
