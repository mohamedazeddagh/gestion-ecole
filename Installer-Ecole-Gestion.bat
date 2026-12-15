@echo off
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install-ecole-gestion.ps1"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install-desktop-app.ps1"
pause
