"""Passwords, login tokens, and encryption of stored test-account passwords."""

from __future__ import annotations

import hashlib
import hmac
import os
import uuid
from datetime import UTC, datetime, timedelta

import jwt
from cryptography.fernet import Fernet

from ghostqa_api.config import get_settings

ALGORITHM = "HS256"


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1, dklen=32)
    return f"scrypt${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        _, salt, digest = stored.split("$")
    except ValueError:
        return False
    candidate = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=2**14, r=8, p=1, dklen=32)
    return hmac.compare_digest(candidate.hex(), digest)


DEMO_SCOPE = "demo"  # the public demo's visitors: read-only


def create_token(user_id: uuid.UUID, scope: str | None = None, ttl_hours: int | None = None) -> str:
    s = get_settings()
    payload = {"sub": str(user_id), "exp": datetime.now(UTC) + timedelta(hours=ttl_hours or s.token_ttl_hours)}
    if scope:
        payload["scope"] = scope
    return jwt.encode(payload, s.jwt_secret, algorithm=ALGORITHM)


def read_token_claims(token: str) -> tuple[uuid.UUID, str | None] | None:
    try:
        payload = jwt.decode(token, get_settings().jwt_secret, algorithms=[ALGORITHM])
        return uuid.UUID(payload["sub"]), payload.get("scope")
    except (jwt.PyJWTError, KeyError, ValueError):
        return None


def read_token(token: str) -> uuid.UUID | None:
    claims = read_token_claims(token)
    return claims[0] if claims else None


def encrypt_secret(value: str) -> str:
    return Fernet(get_settings().credentials_key).encrypt(value.encode()).decode()


def decrypt_secret(value: str) -> str:
    return Fernet(get_settings().credentials_key).decrypt(value.encode()).decode()
