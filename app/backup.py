"""Automatic local backups for Gestion Ecole.

Daily zip archives (keep the last 30) containing a consistent SQLite
snapshot of ecole.db (via the sqlite3 backup API, safe while the app is
running in WAL mode), the WhatsApp linked-device session
(whatsapp-service/auth/, so a restore does not need a new QR scan) and a
manifest.json. A backup is taken on startup if none exists for today,
then checked hourly; a manual backup is available from Reglages.

These backups live on the same PC: they protect against accidental
deletion/corruption, not against disk failure, theft or ransomware.
Copy the backups/ folder to a USB key or external disk regularly for
real protection. The zip contains the WhatsApp session: treat it like
a password and never share/commit it.
"""
import base64, hashlib, json, os, shutil, sqlite3, threading, zipfile
from datetime import datetime
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
KEEP = 30
_lock = threading.Lock()
_last_integrity = {"ok": None, "detail": "", "checked_at": None}
_last_failure = {"error": None, "at": None}
_last_offsite = {"ok": None, "detail": "", "at": None}

def keep():
    try: return max(1, min(int(os.environ.get("ECOLE_BACKUP_KEEP", KEEP)), 365))
    except ValueError: return KEEP

def interval_hours():
    try: return max(1, min(int(os.environ.get("ECOLE_BACKUP_INTERVAL_HOURS", "24")), 24*30))
    except ValueError: return 24

def second_backup_dir():
    raw = os.environ.get("ECOLE_BACKUP_DIR2", "").strip()
    return Path(raw).expanduser() if raw else None

def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024*1024), b""):
            h.update(chunk)
    return h.hexdigest()

def _fernet(password, salt):
    from cryptography.fernet import Fernet
    key = hashlib.scrypt(password.encode(), salt=salt, n=16384, r=8, p=1, dklen=32)
    return Fernet(base64.urlsafe_b64encode(key))

def encrypt_backup_file(path):
    """Encrypt a finished zip in place -> .zip.enc (Fernet/AES, scrypt KDF).
    Only when ECOLE_BACKUP_PASSWORD is set; the plain zip is removed."""
    password = os.environ.get("ECOLE_BACKUP_PASSWORD", "")
    if not password:
        return path
    salt = os.urandom(16)
    token = _fernet(password, salt).encrypt(Path(path).read_bytes())
    out = Path(str(path) + ".enc")
    out.write_bytes(b"ECOLEENC1" + salt + token)
    Path(path).unlink()
    return out

def decrypt_backup_bytes(path):
    password = os.environ.get("ECOLE_BACKUP_PASSWORD", "")
    if not password:
        raise ValueError("Sauvegarde chiffrée : définir ECOLE_BACKUP_PASSWORD")
    raw = Path(path).read_bytes()
    if not raw.startswith(b"ECOLEENC1"):
        raise ValueError("Format de sauvegarde chiffrée invalide")
    salt, token = raw[9:25], raw[25:]
    return _fernet(password, salt).decrypt(token)



def db_path():
    return Path(os.environ.get("ECOLE_DB", BASE / "ecole.db"))


def default_backup_dir():
    """Fallback when no folder is configured in Réglages."""
    return Path(os.environ.get("ECOLE_BACKUP_DIR", BASE / "backups"))


def configured_backup_dir():
    """Folder saved in Réglages (settings.backup_dir), or '' if unset.

    Read straight from SQLite so backup/monthly-archive code (which runs
    outside FastAPI, e.g. hourly thread) honours it without importing
    app.main. Any problem (no DB/table yet) means 'not configured'.
    """
    try:
        path = db_path()
        if not path.exists():
            return ""
        c = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        try:
            row = c.execute(
                "SELECT value FROM settings WHERE key='backup_dir'").fetchone()
        finally:
            c.close()
        return (row[0] or "").strip() if row else ""
    except sqlite3.Error:
        return ""


def backup_dir():
    """Effective backup folder: Réglages setting > ECOLE_BACKUP_DIR > backups/."""
    configured = configured_backup_dir()
    if configured:
        p = Path(configured).expanduser()
        return p if p.is_absolute() else BASE / p
    return default_backup_dir()


def validate_backup_dir(value):
    """Validate/create a user-entered backup folder. Returns resolved Path.

    Empty value means the default folder. Raises ValueError (French,
    shown to the user) if the path is unusable: existing file, cannot
    be created, or not writable.
    """
    raw = (value or "").strip().strip('"')
    p = Path(raw).expanduser() if raw else default_backup_dir()
    if not p.is_absolute():
        p = BASE / p
    try:
        p.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        raise ValueError(f"Dossier de sauvegarde inutilisable : {p} ({e})")
    if not p.is_dir():
        raise ValueError(f"Dossier de sauvegarde inutilisable : {p} n'est pas un dossier")
    probe = p / ".ecole-backup-write-test"
    try:
        probe.write_bytes(b"ok")
        probe.unlink()
    except OSError as e:
        raise ValueError(f"Dossier de sauvegarde non inscriptible : {p} ({e})")
    return p.resolve()


def whatsapp_auth_dir():
    return Path(os.environ.get("ECOLE_WHATSAPP_AUTH", BASE / "whatsapp-service" / "auth"))


def enabled():
    return os.environ.get("ECOLE_BACKUP", "1") != "0"


def integrity_check(path=None):
    """PRAGMA integrity_check + foreign_key_check. Returns (ok, detail)."""
    path = Path(path or db_path())
    if not path.exists():
        return False, "base introuvable"
    try:
        c = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        try:
            rows = [r[0] for r in c.execute("PRAGMA integrity_check")]
            fk = c.execute("PRAGMA foreign_key_check").fetchall()
        finally:
            c.close()
    except sqlite3.Error as e:
        return False, str(e)
    if rows != ["ok"]:
        return False, "; ".join(rows[:5])
    if fk:
        return False, f"{len(fk)} violation(s) de cle etrangere"
    return True, "ok"


def _backups():
    d = backup_dir()
    if not d.exists():
        return []
    files = list(d.glob("ecole-backup-*.zip")) + list(d.glob("ecole-backup-*.zip.enc"))
    return sorted(files, key=lambda p: p.stat().st_mtime)


def _prune():
    for old in _backups()[:-keep()]:
        try:
            old.unlink()
        except OSError:
            pass


def create_backup(reason="manual", include_monthly=True):
    """Create one zip backup now. Returns status dict. Raises on failure."""
    with _lock:
        src = db_path()
        if not src.exists():
            raise FileNotFoundError(f"Base introuvable: {src}")
        d = backup_dir(); d.mkdir(parents=True, exist_ok=True)
        now = datetime.now()
        name = f"ecole-backup-{now:%Y%m%d-%H%M%S}-{reason}.zip"
        final = d / name
        tmp_zip = d / (name + ".tmp")
        snap = d / (name + ".db.tmp")
        ok, detail = integrity_check(src)
        _last_integrity.update(ok=ok, detail=detail,
                               checked_at=now.isoformat(timespec="seconds"))
        try:
            # Consistent snapshot even while the app writes (WAL + backup API).
            con = sqlite3.connect(src)
            try:
                dst = sqlite3.connect(snap)
                try:
                    con.backup(dst)
                finally:
                    dst.close()
            finally:
                con.close()
            snap_ok, snap_detail = integrity_check(snap)
            if not snap_ok:
                raise RuntimeError(f"Copie de sauvegarde corrompue: {snap_detail}")
            # Monthly Excel archives from the same snapshot, embedded below.
            from app import monthly_archive
            if include_monthly:
                monthly = monthly_archive.ensure_monthly_archives(
                    source_db=snap, out_dir=d)
                monthly_files = monthly_archive.list_monthly_archives(d)
            else:
                monthly_files = []
            auth = whatsapp_auth_dir()
            auth_files = sorted(p for p in auth.rglob("*") if p.is_file()) if auth.exists() else []
            file_meta = {"ecole.db": {"sha256": _sha256(snap), "size": snap.stat().st_size}}
            for pth in monthly_files:
                file_meta["archives/" + pth.name] = {"sha256": _sha256(pth), "size": pth.stat().st_size}
            for pth in auth_files:
                file_meta["whatsapp-service/auth/" + str(pth.relative_to(auth))] = {
                    "sha256": _sha256(pth), "size": pth.stat().st_size}
            manifest = {
                "files": file_meta,
                "created_at": now.isoformat(timespec="seconds"),
                "reason": reason,
                "database": "ecole.db",
                "integrity": detail if ok else f"ECHEC avant sauvegarde: {detail}",
                "whatsapp_auth_files": len(auth_files),
                "monthly_excel_archives": [p.name for p in monthly_files],
                "restore": ("Fermer l'application, extraire ecole.db a la place de "
                            "l'ancien fichier et whatsapp-service/auth/ dans "
                            "whatsapp-service/, puis relancer."),
            }
            with zipfile.ZipFile(tmp_zip, "w", zipfile.ZIP_DEFLATED) as z:
                z.write(snap, "ecole.db")
                for p in monthly_files:
                    z.write(p, "archives/" + p.name)
                for p in auth_files:
                    z.write(p, "whatsapp-service/auth/" + str(p.relative_to(auth)))
                z.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
            os.replace(tmp_zip, final)  # atomic: never a half-written backup
            final = encrypt_backup_file(final)
            # Optional second destination (external disk / off-site folder).
            second = second_backup_dir()
            if second:
                try:
                    second.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(final, second / final.name)
                    for pth in monthly_files:
                        shutil.copy2(pth, second / pth.name)
                    _last_offsite.update(ok=True, detail=str(second),
                                         at=now.isoformat(timespec="seconds"))
                except Exception as e:
                    _last_offsite.update(ok=False, detail=str(e),
                                         at=now.isoformat(timespec="seconds"))
        finally:
            for p in (tmp_zip, snap):
                try:
                    p.unlink()
                except OSError:
                    pass
        _prune()
        return status()


def maybe_daily_backup():
    """Backup once per calendar day (startup + hourly check)."""
    if not enabled():
        return None
    files = _backups()
    if files:
        age_h = (datetime.now().timestamp() - files[-1].stat().st_mtime) / 3600
        if age_h < interval_hours():
            return None
    return create_backup("daily")


def status():
    from app import monthly_archive
    files = _backups()
    last = files[-1] if files else None
    return {
        "enabled": enabled(),
        "backup_dir": str(backup_dir()),
        "backup_dir_configured": configured_backup_dir(),
        "backup_dir_default": str(default_backup_dir()),
        "count": len(files),
        "keep": keep(),
        "interval_hours": interval_hours(),
        "encrypted": bool(os.environ.get("ECOLE_BACKUP_PASSWORD")),
        "second_backup_dir": str(second_backup_dir()) if second_backup_dir() else None,
        "offsite": dict(_last_offsite),
        "last_failure": dict(_last_failure),
        "disk_free_bytes": shutil.disk_usage(backup_dir()).free if backup_dir().exists() else None,
        "age_hours": round((datetime.now().timestamp() - last.stat().st_mtime) / 3600, 2) if last else None,
        "last_backup": last.name if last else None,
        "last_backup_at": (datetime.fromtimestamp(last.stat().st_mtime)
                           .isoformat(timespec="seconds") if last else None),
        "last_backup_size": last.stat().st_size if last else None,
        "integrity": dict(_last_integrity),
        **monthly_archive.status(),
    }


def _hourly_loop():
    import time
    while True:
        try:
            from app import monthly_archive
            monthly_archive.ensure_monthly_archives()
            maybe_daily_backup()
        except Exception as e:  # never kill the app because a backup failed
            _last_failure.update(error=str(e), at=datetime.now().isoformat(timespec="seconds"))
            print(f"[backup] echec sauvegarde automatique: {e}")
        time.sleep(3600)


def start_background():
    """Integrity check + daily backup now, then hourly. Daemon thread."""
    if not enabled():
        return None
    def run():
        ok, detail = integrity_check()
        _last_integrity.update(ok=ok, detail=detail,
                               checked_at=datetime.now().isoformat(timespec="seconds"))
        if not ok:
            print(f"[backup] ATTENTION integrite base: {detail}")
        _hourly_loop()
    t = threading.Thread(target=run, daemon=True, name="ecole-backup")
    t.start()
    return t
