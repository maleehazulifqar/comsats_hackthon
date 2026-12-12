"""Password hashing, JWT, challan signatures and a small in-memory rate limiter."""
import hashlib
import hmac
import secrets
import threading
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone

import jwt

from . import config

ITERATIONS = 120_000


def hash_password(raw: str) -> str:
    salt = secrets.token_hex(8)
    digest = hashlib.pbkdf2_hmac("sha256", raw.encode(), salt.encode(), ITERATIONS).hex()
    return f"pbkdf2_sha256${ITERATIONS}${salt}${digest}"


def check_password(raw: str, stored: str) -> bool:
    try:
        _, iters, salt, digest = stored.split("$")
        test = hashlib.pbkdf2_hmac("sha256", raw.encode(), salt.encode(), int(iters)).hex()
        return hmac.compare_digest(test, digest)
    except Exception:
        return False


def make_token(user_id: int, role: str):
    jti = secrets.token_hex(12)
    exp = datetime.now(timezone.utc) + timedelta(hours=config.JWT_HOURS)
    token = jwt.encode({"sub": str(user_id), "role": role, "jti": jti, "exp": exp},
                       config.JWT_SECRET, algorithm="HS256")
    return token, jti, exp


def decode_token(token: str):
    try:
        return jwt.decode(token, config.JWT_SECRET, algorithms=["HS256"])
    except jwt.PyJWTError:
        return None


def challan_signature(number: str, student_id: int, amount: int, paid_at: str) -> str:
    """Verification code = short HMAC of the challan facts. If someone edits the amount or
    student in the database later, the code no longer matches and the challan shows as tampered."""
    msg = f"{number}|{student_id}|{amount}|{paid_at}".encode()
    return hmac.new(config.SIGN_SECRET.encode(), msg, hashlib.sha256).hexdigest()[:10].upper()


class RateLimiter:
    def __init__(self):
        self._hits = defaultdict(deque)
        self._lock = threading.Lock()

    def allow(self, key: str, limit: int, window: int) -> bool:
        now = time.monotonic()
        with self._lock:
            q = self._hits[key]
            while q and now - q[0] > window:
                q.popleft()
            if len(q) >= limit:
                return False
            q.append(now)
            return True

    def reset(self):
        with self._lock:
            self._hits.clear()


LIMITER = RateLimiter()
