import threading
import time
from collections import defaultdict, deque
from datetime import datetime, timezone
from functools import wraps

import jwt
from flask import current_app, g, jsonify, request

from .extensions import db
from .models import User

COOKIE_NAME = "access_token"
_hits = defaultdict(deque)
_hits_lock = threading.Lock()


def make_token(user):
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user.id),
        "role": user.role,
        "iat": now,
        "exp": now + current_app.config["JWT_EXPIRES"],
    }
    return jwt.encode(payload, current_app.config["JWT_SECRET"], algorithm="HS256")


def _read_token():
    auth = request.headers.get("Authorization", "")
    if auth.startswith("Bearer "):
        return auth[7:]
    return request.cookies.get(COOKIE_NAME)


def current_user():
    if "user" not in g:
        user = None
        token = _read_token()
        if token:
            try:
                payload = jwt.decode(token, current_app.config["JWT_SECRET"], algorithms=["HS256"])
                user = db.session.get(User, int(payload["sub"]))
            except (jwt.PyJWTError, ValueError, KeyError):
                user = None
        g.user = user
    return g.user


def user_key():
    u = current_user()
    return f"user:{u.id}" if u else f"ip:{request.remote_addr}"


def ip_key():
    return f"ip:{request.remote_addr}"


def rate_limited(rate, key_fn):
    """rate = (max_requests, window_seconds). In-memory sliding window."""
    limit, window = rate

    def deco(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            key = f"{fn.__name__}:{key_fn()}"
            now = time.time()
            with _hits_lock:
                q = _hits[key]
                while q and now - q[0] > window:
                    q.popleft()
                if len(q) >= limit:
                    return jsonify(error="Bahut zyada requests. Thodi dair baad dobara try karein."), 429
                q.append(now)
            return fn(*args, **kwargs)

        return wrapper

    return deco


def api_login_required(*roles):
    def deco(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            user = current_user()
            if not user:
                return jsonify(error="Pehle login karein."), 401
            if roles and user.role not in roles:
                return jsonify(error="Aap ko is action ki ijazat nahi hai."), 403
            return fn(*args, **kwargs)

        return wrapper

    return deco
