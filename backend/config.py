"""Settings. Read from environment first, then Streamlit secrets, then defaults."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _load_dotenv():
    env = ROOT / ".env"
    if env.exists():
        for line in env.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip())


_load_dotenv()


def _get(name, default=""):
    value = os.environ.get(name)
    if value:
        return value
    try:
        import streamlit as st
        if name in st.secrets:
            return str(st.secrets[name])
    except Exception:
        pass
    return default


DB_PATH = _get("DB_PATH", str(ROOT / "data" / "university.db"))
JWT_SECRET = _get("JWT_SECRET", "dev-jwt-secret-change-me")
SIGN_SECRET = _get("SIGN_SECRET", "dev-sign-secret-change-me")
APP_URL = _get("APP_URL", "").rstrip("/")
TZ = _get("APP_TZ", "Asia/Karachi")
DEMO_MODE = _get("DEMO_MODE", "1") not in ("0", "false", "False")

SEMESTER = 3
MAX_CREDIT_HOURS = 18
SLOT_SIZE = 4            # students per registration slot
SLOT_GAP_MINUTES = 2     # each next slot opens this many minutes later
COURSE_CACHE_SECONDS = 5
JWT_HOURS = 8
