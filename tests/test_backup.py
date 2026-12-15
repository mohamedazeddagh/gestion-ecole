import json, os, sqlite3, tempfile, zipfile
from pathlib import Path

# Isolate DB + backups before importing the app (same pattern as test_api).
_tmp = Path(tempfile.mkdtemp())
os.environ.setdefault("ECOLE_DB", str(_tmp / "ecole.db"))
os.environ["ECOLE_BACKUP_DIR"] = str(_tmp / "backups")
os.environ["ECOLE_WHATSAPP_AUTH"] = str(_tmp / "auth")
os.environ.setdefault("ECOLE_SEED", "1")

from fastapi.testclient import TestClient
from app import backup
from app.main import app, db, init

init()
client = TestClient(app)
BASE = Path(__file__).resolve().parents[1]


def test_wal_mode_and_integrity():
    with db() as c:
        assert c.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal"
    ok, detail = backup.integrity_check()
    assert ok and detail == "ok"


def test_manual_backup_zip_contents_and_status():
    auth = Path(os.environ["ECOLE_WHATSAPP_AUTH"]); auth.mkdir(parents=True, exist_ok=True)
    (auth / "creds.json").write_text('{"me": "test"}')
    r = client.post("/api/system/backup")
    assert r.status_code == 200
    d = r.json()
    assert d["count"] >= 1 and d["keep"] == 30 and d["last_backup"].endswith("-manual.zip")
    zpath = Path(d["backup_dir"]) / d["last_backup"]
    with zipfile.ZipFile(zpath) as z:
        names = z.namelist()
        assert "ecole.db" in names and "manifest.json" in names
        assert "whatsapp-service/auth/creds.json" in names
        manifest = json.loads(z.read("manifest.json"))
        assert manifest["reason"] == "manual" and manifest["integrity"] == "ok"
        # The snapshot inside the zip is a valid, readable database.
        snap = _tmp / "snap.db"; snap.write_bytes(z.read("ecole.db"))
    ok, _ = backup.integrity_check(snap); assert ok
    c = sqlite3.connect(snap)
    assert c.execute("SELECT COUNT(*) FROM students").fetchone()[0] >= 8
    c.close()
    s = client.get("/api/system/backup").json()
    assert s["last_backup"] == d["last_backup"] and s["enabled"]


def test_daily_backup_once_per_day_and_prune_keep_30():
    first = backup.maybe_daily_backup()
    # A manual backup today does not count as the daily one; second call no-ops
    # only if the first daily actually ran.
    if first is not None:
        assert backup.maybe_daily_backup() is None
    d = Path(os.environ["ECOLE_BACKUP_DIR"]); d.mkdir(parents=True, exist_ok=True)
    for i in range(35):
        p = d / f"ecole-backup-202001{i:02d}-000000-daily.zip"
        p.write_bytes(b"x"); os.utime(p, (1000000 + i, 1000000 + i))
    backup.create_backup("manual")
    zips = list(d.glob("ecole-backup-*.zip"))
    assert len(zips) == 30  # oldest pruned


def test_frontend_backup_section():
    js = (BASE / "app/static/app.js").read_text(encoding="utf-8")
    assert "Sauvegarde" in js and "Sauvegarder maintenant" in js
    assert "/api/system/backup" in js and "refreshBackupStatus" in js
    assert "clé USB" in js  # honest off-PC copy advice, no 100% claim


def test_watchdog_and_autostart_default():
    launcher = (BASE / "GestionEcole-Launcher.pyw").read_text(encoding="utf-8")
    assert "--watchdog" in launcher and "WATCHDOG_LOCK_PORT" in launcher
    assert "start_backend" in launcher and "start_whatsapp" in launcher
    ps1 = (BASE / "install-desktop-app.ps1").read_bytes().decode("ascii")
    assert "--watchdog" in ps1 and "NoAutoStart" in ps1 and "Startup" in ps1
    readme = (BASE / "README.md").read_text(encoding="utf-8")
    assert "Restauration" in readme and "backups/" in readme
    gitignore = (BASE / ".gitignore").read_text(encoding="utf-8")
    assert "backups/" in gitignore


def test_monthly_excel_archive_sheets_and_endpoint():
    from datetime import date
    from app import monthly_archive
    month = date.today().isoformat()[:7]
    r = client.post("/api/system/monthly-archive")
    assert r.status_code == 200
    d = r.json()
    assert d["file"] == f"archives-{month}.xlsx" and d["size"] > 0
    assert set(d["sheets"]) == {"Élèves", "Classes", "Paiements du mois",
                                "Archives activité", "Impayés"}
    assert d["sheets"]["Élèves"] >= 8 and d["sheets"]["Classes"] >= 4
    assert d["last_monthly_archive"] == d["file"]
    xlsx = Path(d["path"])
    assert xlsx.parent == Path(os.environ["ECOLE_BACKUP_DIR"])
    with zipfile.ZipFile(xlsx) as z:
        names = z.namelist()
        assert "xl/workbook.xml" in names and "xl/styles.xml" in names
        assert [n for n in names if n.startswith("xl/worksheets/")] == [
            f"xl/worksheets/sheet{i}.xml" for i in range(1, 6)]
        wb = z.read("xl/workbook.xml").decode()
        for sheet in ("Élèves", "Classes", "Paiements du mois",
                      "Archives activité", "Impayés"):
            assert sheet in wb
        eleves = z.read("xl/worksheets/sheet1.xml").decode()
        assert "Prénom" in eleves and "El Amrani" in eleves
        paiements = z.read("xl/worksheets/sheet3.xml").decode()
        assert "TOTAL" in paiements
    assert client.post("/api/system/monthly-archive?month=2026-13").status_code == 422
    # Startup/hourly ensure: previous + current month both present.
    made = monthly_archive.ensure_monthly_archives()
    assert made and made[-1]["month"] == month
    files = [p.name for p in monthly_archive.list_monthly_archives()]
    assert f"archives-{month}.xlsx" in files and len(files) >= 2
    s = client.get("/api/system/backup").json()
    assert s["last_monthly_archive"].endswith(".xlsx")
    assert s["monthly_archive_count"] >= 2


def test_monthly_excel_included_in_backup_zip_and_frontend():
    from datetime import date
    month = date.today().isoformat()[:7]
    d = client.post("/api/system/backup").json()
    with zipfile.ZipFile(Path(d["backup_dir"]) / d["last_backup"]) as z:
        names = z.namelist()
        assert f"archives/archives-{month}.xlsx" in names
        manifest = json.loads(z.read("manifest.json"))
        assert f"archives-{month}.xlsx" in manifest["monthly_excel_archives"]
    js = (BASE / "app/static/app.js").read_text(encoding="utf-8")
    assert "Générer l'archive Excel du mois" in js
    assert "/api/system/monthly-archive" in js and "manualMonthlyArchive" in js


def test_backup_folder_setting_custom_default_and_validation():
    from datetime import date
    custom = _tmp / "usb-sauvegardes" / "ecole"  # does not exist yet
    try:
        # Default: env folder (backups/ in production), nothing configured.
        s = client.get("/api/settings").json()
        assert s["backup_dir"] == os.environ["ECOLE_BACKUP_DIR"]
        assert s["backup_dir_default"] == os.environ["ECOLE_BACKUP_DIR"]
        assert s["backup_dir_configured"] == ""
        # Save a custom path: validated, created, persisted in settings DB.
        r = client.put("/api/settings", json={
            "app_name": "Gestion École", "school_name": "", "school_info": "",
            "backup_dir": str(custom)})
        assert r.status_code == 200
        d = r.json()
        assert d["backup_dir"] == str(custom.resolve())
        assert d["backup_dir_configured"] == str(custom.resolve())
        assert custom.is_dir()
        with db() as c:
            assert c.execute("SELECT value FROM settings WHERE key='backup_dir'"
                             ).fetchone()[0] == str(custom.resolve())
        # Zip backup + monthly Excel now land in the custom folder.
        b = client.post("/api/system/backup").json()
        assert b["backup_dir"] == str(custom.resolve())
        assert (custom / b["last_backup"]).exists()
        month = date.today().isoformat()[:7]
        m = client.post("/api/system/monthly-archive").json()
        assert Path(m["path"]).parent == custom.resolve()
        assert (custom / f"archives-{month}.xlsx").exists()
        st = client.get("/api/system/backup").json()
        assert st["backup_dir"] == str(custom.resolve())
        # Invalid path (existing file) -> 422, previous setting kept.
        a_file = _tmp / "not-a-folder.txt"; a_file.write_text("x")
        r = client.put("/api/settings", json={
            "app_name": "Gestion École", "backup_dir": str(a_file / "sub")})
        assert r.status_code == 422
        assert client.get("/api/settings").json()["backup_dir"] == str(custom.resolve())
        # Omitting backup_dir leaves it unchanged.
        client.put("/api/settings", json={"app_name": "Gestion École"})
        assert client.get("/api/settings").json()["backup_dir"] == str(custom.resolve())
    finally:
        # Empty value resets to the default folder for other tests.
        r = client.put("/api/settings", json={
            "app_name": "Gestion École", "backup_dir": ""})
        assert r.json()["backup_dir"] == os.environ["ECOLE_BACKUP_DIR"]
        assert r.json()["backup_dir_configured"] == ""
    js = (BASE / "app/static/app.js").read_text(encoding="utf-8")
    assert "Dossier de sauvegarde" in js and 'name="backup_dir"' in js
    assert "backup_dir:(d.backup_dir" in js
