"""Authentication, password hashing, roles and permissions.

Passwords use hashlib.scrypt (memory-hard KDF from the Python standard
library) with a per-password random salt. This avoids a fragile native
dependency on school Windows PCs while remaining a strong, appropriate
alternative to Argon2id for this local edition. Session and CSRF tokens
are random; only their SHA-256 hashes are stored in the database.
"""
import base64
import hashlib
import hmac
import secrets

# scrypt parameters: n=2^14, r=8, p=1 (~16 MiB, interactive-login cost).
_SCRYPT = {"n": 16384, "r": 8, "p": 1, "dklen": 32}

ROLES = {
    "super_admin": "Super administrateur",
    "director": "Directeur",
    "admin": "Administrateur",
    "secretary": "Secrétaire",
    "accountant": "Comptable / Caissier",
    "teacher": "Enseignant",
    "readonly": "Lecture seule",
}

_ALL = {
    "read", "students_write", "students_delete", "classes_write",
    "classes_delete", "payments_write", "payments_cancel", "whatsapp",
    "exports", "settings", "users", "backup", "attendance",
    "capacity_override", "finance_write", "finance_admin", "teachers_write", "timetable_write", "grades_write", "data_import",
}

ROLE_PERMISSIONS = {
    "super_admin": set(_ALL),
    "director": set(_ALL),
    "admin": set(_ALL),
    "secretary": {"read", "students_write", "classes_write", "timetable_write",
                  "payments_write", "whatsapp", "exports", "data_import"},
    "accountant": {"read", "payments_write", "payments_cancel",
                   "whatsapp", "exports", "finance_write"},
    "teacher": {"read", "attendance", "grades_write"},
    "readonly": {"read"},
}


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode("utf-8"), salt=salt, **_SCRYPT)
    return "scrypt$16384$8$1${}${}".format(
        base64.b64encode(salt).decode(), base64.b64encode(digest).decode())


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, n, r, p, salt_b64, digest_b64 = stored.split("$", 5)
        if scheme != "scrypt":
            return False
        salt = base64.b64decode(salt_b64)
        expected = base64.b64decode(digest_b64)
        digest = hashlib.scrypt(password.encode("utf-8"), salt=salt,
                                 n=int(n), r=int(r), p=int(p),
                                 dklen=len(expected))
        return hmac.compare_digest(digest, expected)
    except Exception:
        return False


def new_token() -> str:
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def has_permission(role: str, permission: str) -> bool:
    return permission in ROLE_PERMISSIONS.get(role, set())


def permission_for(method: str, path: str) -> str:
    """Map an API route to the permission it requires (backend-enforced)."""
    method = method.upper()
    if path.startswith("/api/auth/users") or "/reset-password" in path:
        return "users"
    if path.startswith("/api/system/backup") or path.startswith("/api/system/monthly-archive"):
        return "backup"
    if path.startswith("/api/settings"):
        return "read" if method == "GET" else "settings"
    if path.endswith("/archive.csv"):
        return "exports"
    if "/cancel" in path and path.startswith("/api/payments"):
        return "payments_cancel"
    if path.startswith("/api/payments") and method == "DELETE":
        return "payments_cancel"
    if path.startswith("/api/payments") and method == "POST":
        if path.endswith("/whatsapp-sent") or path.endswith("/unpaid/reminder"):
            return "whatsapp"
        return "payments_write"
    if path.startswith("/api/whatsapp"):
        return "whatsapp" if method == "POST" else "read"
    if path.startswith("/api/students"):
        if method == "GET":
            return "read"
        if method == "DELETE":
            return "students_delete"
        return "students_write"
    if path.startswith("/api/classes"):
        if method == "GET":
            return "read"
        if method == "DELETE":
            return "classes_delete"
        return "classes_write"
    if path.startswith("/api/academic-years") or path.startswith("/api/periods"):
        return "read" if method == "GET" else "finance_admin"
    if path.startswith("/api/expenses") or path.startswith("/api/cash"):
        return "read" if method == "GET" else "finance_write"
    if path.startswith("/api/fee-items") or path.startswith("/api/adjustments"):
        return "read" if method == "GET" else "finance_write"
    if "/refund" in path:
        return "payments_cancel"
    if path.startswith("/api/reports"):
        return "exports" if path.endswith(".csv") else "read"
    if path.startswith("/api/teachers") or path.startswith("/api/subjects") or path.startswith("/api/rooms"):
        return "read" if method == "GET" else "teachers_write"
    if path.startswith("/api/timetable"):
        return "read" if method == "GET" else "timetable_write"
    if path.startswith("/api/assessments") or path.startswith("/api/grades"):
        return "read" if method == "GET" else "grades_write"
    if path.startswith("/api/modules"):
        return "read" if method == "GET" else "settings"
    if path.startswith("/api/message-templates"):
        return "read" if method == "GET" else "settings"
    if path.startswith("/api/import"):
        return "read" if path.endswith("/template") else "data_import"
    if path.startswith("/api/export"):
        return "exports"
    if path.startswith("/api/system/health"):
        return "read"
    if path.startswith("/api/attendance"):
        return "read" if method == "GET" else "attendance"
    return "read"
