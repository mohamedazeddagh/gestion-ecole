"""Stage 5: Arabic RTL, installer/updater, manuals."""
from pathlib import Path

from fastapi.testclient import TestClient

from app.main import app, init

init()
client = TestClient(app)
ROOT = Path(__file__).resolve().parent.parent


def test_arabic_rtl_toggle():
    html = client.get("/").text
    assert "langToggle" in html and "toggleLang" in html
    js = client.get("/static/app.js").text
    assert "I18N_AR" in js and "التلاميذ" in js and "rtl" in js
    css = client.get("/static/style.css").text
    assert 'html[dir="rtl"]' in css
    assert client.get("/health").json()["version"].startswith("2.")


def test_installer_updater_manuals():
    installer = (ROOT / "install-ecole-gestion.ps1").read_text(encoding="utf-8")
    assert "Startup" in installer and "/health" in installer
    updater = (ROOT / "update-ecole-gestion.ps1").read_text(encoding="utf-8")
    assert "backup-pre-update" in updater
    assert "Retour arriere" in updater
    # Updater must never delete data directories.
    assert "Remove-Item" not in updater
    for doc in ("MANUEL-UTILISATEUR.md", "MANUEL-ADMIN.md", "GUIDE-DEPLOIEMENT.md"):
        text = (ROOT / "docs" / doc).read_text(encoding="utf-8")
        assert len(text) > 500, doc
