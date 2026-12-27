"""Security primitives: API-key auth, durable Postgres rate limiter, daily chat cap."""

from __future__ import annotations

import hashlib
import hmac
import math
from datetime import UTC, datetime, timedelta

from fastapi import Depends, Request
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.config import Settings
from app.db.models import AgentRun, RateLimitHit
from app.errors import ApiError


def get_app_settings(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


def hash_value(raw: str) -> str:
    """Return a SHA-256 hex digest so raw IPs and session tokens are never stored in Postgres."""
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def require_api_key(
    request: Request,
    settings: Settings = Depends(get_app_settings),  # noqa: B008
) -> None:
    expected = settings.api_key.get_secret_value()
    if not expected:
        raise ApiError(503, "server_misconfigured", "API key is not configured on the server.")
    provided = request.headers.get("X-API-Key", "")
    if not provided or not hmac.compare_digest(provided.encode("utf-8"), expected.encode("utf-8")):
        raise ApiError(401, "unauthorized", "Invalid or missing API key.")


def client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        first = forwarded.split(",", 1)[0].strip()
        if first:
            return first
    return request.client.host if request.client else "unknown"


def check_db_rate_limit(
    session: Session,
    *,
    bucket: str,
    key: str,
    limit: int,
    window_s: int = 60,
    record: bool = True,
) -> None:
    """Durable PostgreSQL sliding-window rate limiter shared across all serverless instances."""
    now = datetime.now(tz=UTC)
    cutoff = now - timedelta(seconds=window_s)
    key_hash = hash_value(key)

    count_val, oldest = session.execute(
        select(func.count(RateLimitHit.id), func.min(RateLimitHit.created_at)).where(
            RateLimitHit.bucket == bucket,
            RateLimitHit.key_hash == key_hash,
            RateLimitHit.created_at >= cutoff,
        )
    ).one()
    if int(count_val) >= limit:
        if isinstance(oldest, datetime):
            elapsed = (now - oldest).total_seconds()
            retry_after = max(1, math.ceil(window_s - elapsed))
        else:
            retry_after = window_s
        raise ApiError(
            429,
            "rate_limited",
            f"Too many requests. Please try again in {retry_after}s.",
            headers={"Retry-After": str(retry_after)},
        )

    if record:
        prune_cutoff = now - timedelta(seconds=max(window_s, 900))
        session.execute(
            delete(RateLimitHit).where(
                RateLimitHit.bucket == bucket,
                RateLimitHit.created_at < prune_cutoff,
            )
        )
        session.add(RateLimitHit(bucket=bucket, key_hash=key_hash, created_at=now))
        session.commit()


def record_rate_limit_hit(session: Session, *, bucket: str, key: str) -> None:
    session.add(
        RateLimitHit(
            bucket=bucket,
            key_hash=hash_value(key),
            created_at=datetime.now(tz=UTC),
        )
    )
    session.commit()


def clear_rate_limit_hits(session: Session, *, bucket: str, key: str) -> None:
    session.execute(
        delete(RateLimitHit).where(
            RateLimitHit.bucket == bucket,
            RateLimitHit.key_hash == hash_value(key),
        )
    )
    session.commit()


def check_daily_chat_cap(session: Session, settings: Settings) -> None:
    utc_midnight = datetime.now(tz=UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    count = int(
        session.execute(
            select(func.count(AgentRun.id)).where(AgentRun.created_at >= utc_midnight)
        ).scalar_one()
    )
    if count >= settings.daily_chat_cap:
        raise ApiError(
            429,
            "daily_cap_reached",
            "Daily chat quota has been reached. Please try again tomorrow.",
        )
