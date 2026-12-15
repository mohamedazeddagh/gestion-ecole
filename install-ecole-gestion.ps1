$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$py = $null
if (Get-Command py -ErrorAction SilentlyContinue) { $py = "py" }
elseif (Get-Command python -ErrorAction SilentlyContinue) { $py = "python" }
else { Write-Host "Python introuvable. Installez Python 3 depuis python.org puis relancez."; exit 1 }
if (-not (Test-Path ".venv")) { & $py -m venv .venv }
& ".venv\Scripts\python.exe" -m pip install -r requirements.txt
# WhatsApp direct (Baileys): needs Node.js. Optional - wa.me fallback without it.
if ((Get-Command node -ErrorAction SilentlyContinue) -and (Get-Command npm -ErrorAction SilentlyContinue)) {
    Write-Host "Node.js trouve: installation du service WhatsApp direct (Baileys)..."
    Push-Location "whatsapp-service"
    try { & npm install --omit=dev } finally { Pop-Location }
    $waListening = Get-NetTCPConnection -LocalPort 8011 -State Listen -ErrorAction SilentlyContinue
    if (-not $waListening) {
        Start-Process "node" -ArgumentList "server.js" -WorkingDirectory (Join-Path $PSScriptRoot "whatsapp-service") -WindowStyle Hidden -RedirectStandardOutput (Join-Path $PSScriptRoot "whatsapp-service\whatsapp.log") -RedirectStandardError (Join-Path $PSScriptRoot "whatsapp-service\whatsapp.err.log")
        Write-Host "Service WhatsApp demarre (port 8011). Ouvrez Reglages > WhatsApp et scannez le QR code avec le telephone de l'ecole."
    } else {
        Write-Host "Service WhatsApp deja en cours (port 8011)."
    }
} else {
    Write-Host "Node.js introuvable: WhatsApp direct (Baileys) desactive. Installez Node.js LTS depuis nodejs.org puis relancez cette installation pour activer l'envoi direct et scanner le QR code dans Reglages > WhatsApp. En attendant, les boutons WhatsApp ouvrent le lien wa.me."
}
$shortcutPath = Join-Path ([Environment]::GetFolderPath("Desktop")) "Gestion Ecole.lnk"
$shell = New-Object -ComObject WScript.Shell
$shortcut = $shell.CreateShortcut($shortcutPath)
$shortcut.TargetPath = Join-Path $PSScriptRoot ".venv\Scripts\pythonw.exe"
$shortcut.Arguments = "run.py"
$shortcut.WorkingDirectory = $PSScriptRoot
$icon = Join-Path $PSScriptRoot "gestion-ecole.ico"
if (Test-Path $icon) { $shortcut.IconLocation = $icon }
$shortcut.Save()
# Demarrage automatique a l'ouverture de session Windows (watchdog)
$startup = Join-Path ([Environment]::GetFolderPath("Startup")) "Gestion Ecole Watchdog.lnk"
$auto = $shell.CreateShortcut($startup)
$auto.TargetPath = Join-Path $PSScriptRoot ".venv\Scripts\pythonw.exe"
$auto.Arguments = '"' + (Join-Path $PSScriptRoot "GestionEcole-Launcher.pyw") + '" --watchdog'
$auto.WorkingDirectory = $PSScriptRoot
if (Test-Path $icon) { $auto.IconLocation = $icon }
$auto.Save()
$cmd = '"' + (Join-Path $PSScriptRoot ".venv\Scripts\pythonw.exe") + '" "' +
       (Join-Path $PSScriptRoot "GestionEcole-Launcher.pyw") + '" --watchdog'
Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{
    CommandLine = $cmd; CurrentDirectory = $PSScriptRoot } | Out-Null
$ok = $false
foreach ($i in 1..30) {
    Start-Sleep -Seconds 1
    try {
        $h = Invoke-RestMethod "http://127.0.0.1:8010/health" -TimeoutSec 2
        if ($h.ok) { $ok = $true; Write-Host "Serveur pret, version $($h.version)"; break }
    } catch { }
}
if (-not $ok) { Write-Host "Le serveur ne repond pas encore: verifiez Python puis relancez."; exit 1 }
Start-Process "http://127.0.0.1:8010"
Write-Host "Gestion Ecole installee. Au premier lancement, creez le compte administrateur."
