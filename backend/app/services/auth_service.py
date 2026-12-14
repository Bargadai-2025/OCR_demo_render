"""Login accounts, password hashing, and signed session tokens."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import secrets
import threading
import time
from dataclasses import dataclass

from app.config import settings
from app.db import connect

logger = logging.getLogger(__name__)

ROLES = ("admin", "user")
ADMIN_EMAIL = "manish@gmail.com"
ADMIN_PASSWORD = "bargad"
_PBKDF2_ITERATIONS = 600_000
_MIN_PASSWORD_LENGTH = 8

_secret_lock = threading.Lock()
_ephemeral_secret: bytes | None = None


@dataclass(frozen=True)
class AuthUser:
    id: int
    username: str
    role: str

    @property
    def is_admin(self) -> bool:
        return self.role == "admin"

    def public(self) -> dict:
        return {"id": self.id, "username": self.username, "role": self.role}


class AuthError(Exception):
    pass


# ---------- passwords ----------


def hash_password(password: str) -> str:
    if len(password or "") < _MIN_PASSWORD_LENGTH:
        raise ValueError(f"Password must be at least {_MIN_PASSWORD_LENGTH} characters.")
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, _PBKDF2_ITERATIONS)
    return f"pbkdf2_sha256${_PBKDF2_ITERATIONS}${_b64(salt)}${_b64(digest)}"


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, iterations, salt, expected = stored.split("$")
        if scheme != "pbkdf2_sha256":
            return False
        digest = hashlib.pbkdf2_hmac("sha256", (password or "").encode("utf-8"), _unb64(salt), int(iterations))
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(digest, _unb64(expected))


# Spends the same hashing time when the account does not exist, so timing does not reveal usernames.
_DUMMY_HASH = None


def _dummy_hash() -> str:
    global _DUMMY_HASH
    if _DUMMY_HASH is None:
        _DUMMY_HASH = hash_password(secrets.token_urlsafe(16))
    return _DUMMY_HASH


# ---------- tokens ----------


def _secret() -> bytes:
    global _ephemeral_secret
    if settings.auth_secret_key:
        return settings.auth_secret_key.encode("utf-8")
    with _secret_lock:
        if _ephemeral_secret is None:
            logger.warning("AUTH_SECRET_KEY is not set; using a random key. Logins end when the server restarts.")
            _ephemeral_secret = secrets.token_bytes(32)
        return _ephemeral_secret


def issue_token(user: AuthUser) -> str:
    payload = {
        "sub": user.id,
        "role": user.role,
        "username": user.username,
        "exp": int(time.time()) + settings.auth_token_ttl_minutes * 60,
        "nonce": secrets.token_urlsafe(8),
    }
    body = _b64(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    signature = _b64(hmac.new(_secret(), body.encode("ascii"), hashlib.sha256).digest())
    return f"{body}.{signature}"


def read_token(token: str | None) -> dict | None:
    if not token or token.count(".") != 1:
        return None
    body, signature = token.split(".")
    expected = _b64(hmac.new(_secret(), body.encode("ascii"), hashlib.sha256).digest())
    if not hmac.compare_digest(signature, expected):
        return None
    try:
        payload = json.loads(_unb64(body))
    except (ValueError, TypeError):
        return None
    if not isinstance(payload, dict) or int(payload.get("exp") or 0) < time.time():
        return None
    return payload


# ---------- accounts ----------


def sign_in(email: str, password: str) -> AuthUser:
    """Admin is one fixed email and password. Every other sign-in is a User."""
    name = (email or "").strip()
    if not name:
        raise ValueError("Enter an email id.")
    if _is_admin_login(name, password or ""):
        return _ensure_admin()
    return AuthUser(id=0, username=name, role="user")


def _is_admin_login(email: str, password: str) -> bool:
    if email.lower() != ADMIN_EMAIL:
        return False
    given = hashlib.sha256(password.encode("utf-8")).digest()
    expected = hashlib.sha256(ADMIN_PASSWORD.encode("utf-8")).digest()
    return hmac.compare_digest(given, expected)


def _ensure_admin() -> AuthUser:
    """The Admin account has to exist so an approval can record who approved it."""
    password_hash = _hash_any(ADMIN_PASSWORD)
    with connect() as conn:
        # There is exactly one admin. Any other account that still holds the admin role is demoted and
        # deactivated (kept, not deleted, so records that point at it stay valid).
        demoted = conn.execute(
            "UPDATE app_users SET role = 'user', is_active = FALSE, updated_at = now()"
            " WHERE role = 'admin' AND lower(username) <> lower(%s)",
            (ADMIN_EMAIL,),
        )
        if demoted.rowcount:
            logger.warning("demoted %s extra admin account(s); only %s is an admin", demoted.rowcount, ADMIN_EMAIL)
        row = conn.execute(
            "SELECT id, username FROM app_users WHERE lower(username) = lower(%s)",
            (ADMIN_EMAIL,),
        ).fetchone()
        if row:
            conn.execute(
                "UPDATE app_users SET role = 'admin', password_hash = %s, is_active = TRUE, updated_at = now() WHERE id = %s",
                (password_hash, row["id"]),
            )
            return AuthUser(id=row["id"], username=row["username"], role="admin")
        row = conn.execute(
            "INSERT INTO app_users (username, password_hash, role) VALUES (%s, %s, 'admin') RETURNING id, username",
            (ADMIN_EMAIL, password_hash),
        ).fetchone()
    return AuthUser(id=row["id"], username=row["username"], role="admin")


def _hash_any(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, _PBKDF2_ITERATIONS)
    return f"pbkdf2_sha256${_PBKDF2_ITERATIONS}${_b64(salt)}${_b64(digest)}"


def authenticate(username: str, password: str) -> AuthUser | None:
    name = (username or "").strip()
    if not name or not password:
        return None
    with connect() as conn:
        row = conn.execute(
            "SELECT id, username, role, password_hash, is_active FROM app_users WHERE lower(username) = lower(%s)",
            (name,),
        ).fetchone()
    if row is None:
        verify_password(password, _dummy_hash())
        return None
    if not verify_password(password, row["password_hash"]) or not row["is_active"]:
        return None
    return AuthUser(id=row["id"], username=row["username"], role=row["role"])


def load_active_user(user_id: int) -> AuthUser | None:
    with connect() as conn:
        row = conn.execute(
            "SELECT id, username, role FROM app_users WHERE id = %s AND is_active",
            (user_id,),
        ).fetchone()
    if row is None:
        return None
    return AuthUser(id=row["id"], username=row["username"], role=row["role"])


def create_user(username: str, password: str, role: str) -> AuthUser:
    name = (username or "").strip()
    if not name:
        raise ValueError("Username is required.")
    if role not in ROLES:
        raise ValueError(f"Role must be one of: {', '.join(ROLES)}.")
    password_hash = hash_password(password)
    with connect() as conn:
        exists = conn.execute("SELECT 1 FROM app_users WHERE lower(username) = lower(%s)", (name,)).fetchone()
        if exists:
            raise ValueError(f"User {name!r} already exists.")
        if role == "admin" and conn.execute("SELECT 1 FROM app_users WHERE role = 'admin' LIMIT 1").fetchone():
            raise ValueError("Only one admin account is allowed.")
        row = conn.execute(
            "INSERT INTO app_users (username, password_hash, role) VALUES (%s, %s, %s) RETURNING id, username, role",
            (name, password_hash, role),
        ).fetchone()
    return AuthUser(id=row["id"], username=row["username"], role=row["role"])


def set_password(username: str, password: str) -> None:
    password_hash = hash_password(password)
    with connect() as conn:
        updated = conn.execute(
            "UPDATE app_users SET password_hash = %s, updated_at = now() WHERE lower(username) = lower(%s)",
            (password_hash, (username or "").strip()),
        )
        if updated.rowcount != 1:
            raise ValueError(f"User {username!r} does not exist.")


def bootstrap_admin() -> None:
    """Create the first admin from BOOTSTRAP_ADMIN_* only when no admin exists yet."""
    username = settings.bootstrap_admin_username
    password = settings.bootstrap_admin_password
    if not username or not password:
        return
    with connect() as conn:
        has_admin = conn.execute("SELECT 1 FROM app_users WHERE role = 'admin' LIMIT 1").fetchone()
    if has_admin:
        return
    create_user(username, password, "admin")
    logger.info("created bootstrap admin account %r", username)


# ---------- login throttling ----------

_failed_lock = threading.Lock()
_failed: dict[str, list[float]] = {}
_MAX_FAILURES = 5
_WINDOW_SECONDS = 15 * 60


def login_blocked(key: str) -> bool:
    now = time.time()
    with _failed_lock:
        recent = [moment for moment in _failed.get(key, []) if now - moment < _WINDOW_SECONDS]
        _failed[key] = recent
        return len(recent) >= _MAX_FAILURES


def record_login_failure(key: str) -> None:
    with _failed_lock:
        _failed.setdefault(key, []).append(time.time())


def clear_login_failures(key: str) -> None:
    with _failed_lock:
        _failed.pop(key, None)


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))
