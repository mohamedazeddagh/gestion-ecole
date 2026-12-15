"""Backup verification and safe restoration (Stage 1).

Rules: verify before touching anything, safety-backup current state,
extract to a temporary location, integrity + schema checks, replace the
active database only after validation, preserve the previous database
on failure. WhatsApp auth is restored only when explicitly requested.
"""
import hashlib
import io
import json
import os
import shutil
import sqlite3
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path

from app import backup as backup_mod

REQUIRED_TABLES = {"classes", "students", "payments", "settings"}


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def list_backups():
    d = backup_mod.backup_dir()
    out = []
    if d.exists():
        for p in sorted(list(d.glob("ecole-backup-*.zip")) + list(d.glob("ecole-backup-*.zip.enc")),
                        key=lambda x: x.stat().st_mtime, reverse=True):
            st = p.stat()
            out.append({"name": p.name, "size": st.st_size,
                        "created_at": datetime.fromtimestamp(st.st_mtime)
                        .isoformat(timespec="seconds")})
    return out


def _resolve(name: str) -> Path:
    # Basename only: no path traversal outside the backup folder.
    safe = Path(name or "").name
    if not safe.startswith("ecole-backup-") or not (safe.endswith(".zip") or safe.endswith(".zip.enc")):
        raise ValueError("Nom de sauvegarde invalide")
    path = backup_mod.backup_dir() / safe
    if not path.exists():
        raise FileNotFoundError("Sauvegarde introuvable")
    return path


def verify_backup(name: str) -> dict:
    path = _resolve(name)
    errors, manifest = [], None
    try:
        raw = backup_mod.decrypt_backup_bytes(path) if path.name.endswith('.enc') else None
        with zipfile.ZipFile(io.BytesIO(raw) if raw is not None else path) as z:
            bad = z.testzip()
            if bad:
                errors.append(f"Archive corrompue : {bad}")
            names = z.namelist()
            if "ecole.db" not in names:
                errors.append("ecole.db absent de l'archive")
            if "manifest.json" in names:
                manifest = json.loads(z.read("manifest.json").decode("utf-8"))
                for arc, meta in (manifest.get("files") or {}).items():
                    if arc not in names:
                        errors.append(f"Fichier absent : {arc}")
                        continue
                    data = z.read(arc)
                    if meta.get("sha256") and _sha256_bytes(data) != meta["sha256"]:
                        errors.append(f"Checksum invalide : {arc}")
                    if meta.get("size") is not None and len(data) != meta["size"]:
                        errors.append(f"Taille invalide : {arc}")
            else:
                errors.append("manifest.json absent (ancienne sauvegarde sans checksums)")
            if "ecole.db" in names and not errors:
                with tempfile.TemporaryDirectory() as td:
                    tmp = Path(td) / "ecole.db"
                    tmp.write_bytes(z.read("ecole.db"))
                    ok, detail = backup_mod.integrity_check(tmp)
                    if not ok:
                        errors.append(f"Intégrité base : {detail}")
                    else:
                        c = sqlite3.connect(f"file:{tmp}?mode=ro", uri=True)
                        try:
                            tables = {r[0] for r in c.execute(
                                "SELECT name FROM sqlite_master WHERE type='table'")}
                            missing = REQUIRED_TABLES - tables
                            if missing:
                                errors.append(f"Tables manquantes : {sorted(missing)}")
                            counts = {}
                            for t in ("students", "classes", "payments"):
                                if t in tables:
                                    counts[t] = c.execute(
                                        f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                        finally:
                            c.close()
                        if manifest is not None:
                            manifest = {**manifest, "counts": counts}
    except zipfile.BadZipFile:
        errors.append("Fichier zip illisible")
    except Exception as e:
        errors.append(str(e))
    return {"name": path.name, "size": path.stat().st_size,
            "ok": not errors, "errors": errors, "manifest": manifest}


def restore_backup(name: str, restore_whatsapp: bool = False) -> dict:
    path = _resolve(name)
    check = verify_backup(path.name)
    if not check["ok"]:
        raise ValueError("Sauvegarde invalide, restauration annulée : "
                         + "; ".join(check["errors"]))
    # 1) Safety backup of the current state.
    safety = None
    if backup_mod.db_path().exists():
        safety = backup_mod.create_backup("pre-restore")
    db_target = backup_mod.db_path()
    db_target.parent.mkdir(parents=True, exist_ok=True)
    previous = None
    with tempfile.TemporaryDirectory(dir=str(db_target.parent)) as td:
        td = Path(td)
        raw = backup_mod.decrypt_backup_bytes(path) if path.name.endswith('.enc') else None
        with zipfile.ZipFile(io.BytesIO(raw) if raw is not None else path) as z:
            (td / "ecole.db").write_bytes(z.read("ecole.db"))
            auth_files = [n for n in z.namelist()
                          if n.startswith("whatsapp-service/auth/") and not n.endswith("/")]
            if restore_whatsapp and auth_files:
                for arc in auth_files:
                    dest = td / arc
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    dest.write_bytes(z.read(arc))
        ok, detail = backup_mod.integrity_check(td / "ecole.db")
        if not ok:
            raise ValueError(f"Base restaurée corrompue, annulation : {detail}")
        # 2) Preserve current DB, then atomically replace.
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        if db_target.exists():
            previous = db_target.with_name(f"ecole-before-restore-{stamp}.db")
            shutil.copy2(db_target, previous)
        # Checkpoint then remove WAL sidecars; on Windows a still-open
        # connection can lock them, so retry briefly before giving up.
        try:
            _c = sqlite3.connect(db_target)
            _c.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            _c.close()
        except Exception:
            pass
        import time as _time
        for suffix in ("-wal", "-shm"):
            side = Path(str(db_target) + suffix)
            for _attempt in range(10):
                if not side.exists():
                    break
                try:
                    side.unlink(); break
                except PermissionError:
                    _time.sleep(0.3)
            if side.exists():
                raise ValueError("Base en cours d'utilisation : fermez l'application puis réessayez la restauration")
        os.replace(td / "ecole.db", db_target)
        # 3) WhatsApp auth only on explicit request; keep the old session.
        whatsapp_restored = False
        if restore_whatsapp and auth_files:
            auth_dir = backup_mod.whatsapp_auth_dir()
            if auth_dir.exists():
                shutil.move(str(auth_dir),
                            str(auth_dir.with_name(f"auth-before-restore-{stamp}")))
            shutil.copytree(td / "whatsapp-service" / "auth", auth_dir)
            whatsapp_restored = True
    ok, detail = backup_mod.integrity_check(db_target)
    if not ok:  # roll back to the preserved database
        if previous and previous.exists():
            os.replace(previous, db_target)
        raise ValueError(f"Vérification après restauration échouée, retour arrière : {detail}")
    return {"restored": path.name, "ok": True,
            "safety_backup": (safety or {}).get("last_backup"),
            "previous_database": previous.name if previous else None,
            "whatsapp_restored": whatsapp_restored,
            "restart_required": True}
