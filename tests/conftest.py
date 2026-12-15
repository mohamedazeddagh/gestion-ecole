import os, tempfile
from pathlib import Path

# Existing regression tests run in explicit test mode. Production default
# remains authentication ON; security tests re-enable it with monkeypatch.
os.environ.setdefault("ECOLE_AUTH", "0")
_tmp = Path(tempfile.mkdtemp(prefix="ecole-tests-"))
os.environ.setdefault("ECOLE_DB", str(_tmp / "ecole.db"))
os.environ.setdefault("ECOLE_BACKUP_DIR", str(_tmp / "backups"))
os.environ.setdefault("ECOLE_WHATSAPP_AUTH", str(_tmp / "auth"))
os.environ.setdefault("ECOLE_SEED", "1")
