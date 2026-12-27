"""Authentication helpers: timing-safe password check, RFC 6238 TOTP 2FA, revocable DB sessions."""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import secrets
import struct
import time
from datetime import UTC, datetime, timedelta

from sqlalchemy import CursorResult, delete, select, update
from sqlalchemy.orm import Session

from app.db.models import UserSession
from app.security import hash_value


def verify_password(provided: str, expected: str) -> bool:
    if not provided or not expected:
        return False
    a = hashlib.sha256(provided.encode("utf-8")).digest()
    b = hashlib.sha256(expected.encode("utf-8")).digest()
    return hmac.compare_digest(a, b)


def _decode_base32_secret(secret_b32: str) -> bytes:
    cleaned = secret_b32.strip().replace(" ", "").upper()
    padding = (-len(cleaned)) % 8
    return base64.b32decode(cleaned + ("=" * padding), casefold=True)


def generate_totp(
    secret_b32: str,
    *,
    for_time: int | None = None,
    step_s: int = 30,
    digits: int = 6,
) -> str:
    """Compute an RFC 6238 HMAC-SHA1 TOTP code using pure stdlib."""
    key = _decode_base32_secret(secret_b32)
    counter = int(time.time() if for_time is None else for_time) // step_s
    msg = struct.pack(">Q", counter)
    digest = hmac.new(key, msg, hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    code_int = (struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF) % (10**digits)
    return str(code_int).zfill(digits)


def verify_totp(
    code: str,
    secret_b32: str,
    *,
    for_time: int | None = None,
    step_s: int = 30,
    digits: int = 6,
    window: int = 1,
) -> bool:
    cleaned = code.strip()
    if len(cleaned) != digits or not cleaned.isdigit() or not secret_b32.strip():
        return False
    now_s = int(time.time() if for_time is None else for_time)
    try:
        for delta in range(-window, window + 1):
            expected = generate_totp(
                secret_b32,
                for_time=now_s + delta * step_s,
                step_s=step_s,
                digits=digits,
            )
            if hmac.compare_digest(cleaned, expected):
                return True
    except (ValueError, binascii.Error):
        return False
    return False


def create_session(session: Session, *, ttl_hours: int) -> tuple[str, int]:
    """Create a revocable session in Postgres, storing only the SHA-256 hash of the token."""
    raw_token = secrets.token_urlsafe(32)
    now = datetime.now(tz=UTC)
    expires_at = now + timedelta(hours=ttl_hours)

    # Prune stale expired sessions opportunistically.
    session.execute(delete(UserSession).where(UserSession.expires_at < now - timedelta(days=1)))
    session.add(
        UserSession(
            token_hash=hash_value(raw_token),
            expires_at=expires_at,
        )
    )
    session.commit()
    return raw_token, ttl_hours * 3600


def verify_session(session: Session, raw_token: str) -> bool:
    if not raw_token or len(raw_token) > 256:
        return False
    now = datetime.now(tz=UTC)
    row = session.execute(
        select(UserSession.id).where(
            UserSession.token_hash == hash_value(raw_token),
            UserSession.revoked_at.is_(None),
            UserSession.expires_at > now,
        )
    ).scalar_one_or_none()
    return row is not None


def revoke_session(
    session: Session,
    raw_token: str | None,
    *,
    revoke_all: bool = False,
) -> int:
    now = datetime.now(tz=UTC)
    if revoke_all:
        result = session.execute(
            update(UserSession).where(UserSession.revoked_at.is_(None)).values(revoked_at=now)
        )
        session.commit()
        return int(result.rowcount or 0) if isinstance(result, CursorResult) else 0
    if not raw_token:
        return 0
    result = session.execute(
        update(UserSession)
        .where(
            UserSession.token_hash == hash_value(raw_token),
            UserSession.revoked_at.is_(None),
        )
        .values(revoked_at=now)
    )
    session.commit()
    return int(result.rowcount or 0) if isinstance(result, CursorResult) else 0
