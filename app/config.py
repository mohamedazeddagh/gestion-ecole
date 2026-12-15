"""Central configuration for Gestion École (local edition)."""
import os

VERSION = "2.6.0-prestige"
SCHEMA_VERSION = 4


def auth_enabled() -> bool:
    """Authentication is ON by default.

    ECOLE_AUTH=0 exists only for automated tests / isolated development.
    Never disable it on a school computer.
    """
    return os.environ.get("ECOLE_AUTH", "1") != "0"


def host() -> str:
    """Local edition binds to localhost unless explicitly opted into LAN."""
    return os.environ.get("ECOLE_HOST", "127.0.0.1")


def port() -> int:
    return int(os.environ.get("ECOLE_PORT", "8010"))


def session_hours() -> int:
    try:
        return max(1, min(int(os.environ.get("ECOLE_SESSION_HOURS", "12")), 24 * 7))
    except ValueError:
        return 12
