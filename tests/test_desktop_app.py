from pathlib import Path

BASE = Path(__file__).resolve().parents[1]


def test_launcher_starts_services_and_opens_app_window():
    src = (BASE / "GestionEcole-Launcher.pyw").read_text(encoding="utf-8")
    assert "http://127.0.0.1:8010" in src
    assert "/health" in src
    assert "8011" in src and "whatsapp-service" in src
    assert "--app=" in src and "msedge.exe" in src and "chrome.exe" in src
    assert "CREATE_NO_WINDOW" in src  # no terminal
    assert "--background" in src  # auto-start without a window


def test_desktop_installer_ascii_and_shortcut():
    raw = (BASE / "install-desktop-app.ps1").read_bytes()
    raw.decode("ascii")  # ASCII-only PowerShell
    src = raw.decode("ascii")
    assert "Gestion Ecole.lnk" in src
    assert "GestionEcole-Launcher.pyw" in src
    assert "pythonw.exe" in src
    assert "IconLocation" in src and "gestion-ecole.ico" in src
    assert "logo.ico" in src  # custom logo icon wins when present
    assert "AutoStart" in src and "Startup" in src


def test_icon_is_valid_ico():
    data = (BASE / "gestion-ecole.ico").read_bytes()
    assert data[:4] == b"\x00\x00\x01\x00"  # ICO header
    assert len(data) > 1000


def test_one_click_installer_creates_desktop_app():
    bat = (BASE / "Installer-Ecole-Gestion.bat").read_text(encoding="ascii")
    assert "install-desktop-app.ps1" in bat
