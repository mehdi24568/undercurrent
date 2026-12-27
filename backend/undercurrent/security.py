"""Password hashing (scrypt) and stateless signed session tokens (HMAC-SHA256). Standard library only."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time

from .config import get_settings

ROLES = ("viewer", "analyst", "credit_officer", "admin")
PERMISSIONS = {
    "read": {"viewer", "analyst", "credit_officer", "admin"},
    "write_case": {"analyst", "credit_officer", "admin"},
    "submit_case": {"analyst", "credit_officer", "admin"},
    "approve_case": {"credit_officer", "admin"},
    "resolve_entities": {"analyst", "credit_officer", "admin"},
    "upload": {"analyst", "credit_officer", "admin"},
    "run_scenarios": {"analyst", "credit_officer", "admin"},
    "investigate": {"analyst", "credit_officer", "admin"},
    "import": {"analyst", "credit_officer", "admin"},
    "observe_chain": {"analyst", "credit_officer", "admin"},
    "manage_value": {"admin"},
    "manage_settings": {"admin"},
    "admin": {"admin"},
}


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def _unb64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def hash_password(password: str, n: int = 2 ** 14, r: int = 8, p: int = 1) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.scrypt(password.encode(), salt=salt, n=n, r=r, p=p, dklen=32)
    return f"scrypt${n}${r}${p}${_b64(salt)}${_b64(dk)}"


def verify_password(password: str, stored: str | None) -> bool:
    if not stored:
        return False
    try:
        algo, n, r, p, salt, dk = stored.split("$")
        if algo != "scrypt":
            return False
        cand = hashlib.scrypt(password.encode(), salt=_unb64(salt), n=int(n), r=int(r), p=int(p), dklen=32)
        return hmac.compare_digest(cand, _unb64(dk))
    except (ValueError, TypeError):
        return False


def create_token(username: str, role: str, ttl_minutes: int | None = None) -> str:
    s = get_settings()
    now = int(time.time())
    payload = dict(sub=username, role=role, iat=now, exp=now + 60 * (ttl_minutes or s.token_ttl_minutes), jti=secrets.token_hex(8))
    body = _b64(json.dumps(payload, separators=(",", ":"), sort_keys=True).encode())
    sig = _b64(hmac.new(s.effective_secret_key.encode(), body.encode(), hashlib.sha256).digest())
    return f"{body}.{sig}"


def decode_token(token: str) -> dict | None:
    s = get_settings()
    try:
        body, sig = token.split(".")
    except ValueError:
        return None
    expected = _b64(hmac.new(s.effective_secret_key.encode(), body.encode(), hashlib.sha256).digest())
    if not hmac.compare_digest(sig, expected):
        return None
    try:
        payload = json.loads(_unb64(body))
    except (ValueError, json.JSONDecodeError):
        return None
    if int(payload.get("exp", 0)) < int(time.time()):
        return None
    return payload


def allowed(role: str, permission: str) -> bool:
    return role in PERMISSIONS.get(permission, set())
