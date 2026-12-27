"""Security primitives: API-key auth, per-IP sliding-window rate limiter, daily chat cap."""

from __future__ import annotations

import hmac
import math
import threading
import time
from collections import defaultdict, deque
from datetime import UTC, datetime

from fastapi import Depends, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import Settings
from app.db.models import AgentRun
from app.errors import ApiError


def get_app_settings(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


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


class SlidingWindowRateLimiter:
    """Thread-safe per-key sliding-window rate limiter (default 60 seconds)."""

    def __init__(self, window_s: float = 60.0) -> None:
        self._window_s = window_s
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def check(self, key: str, limit: int) -> None:
        now = time.monotonic()
        cutoff = now - self._window_s
        with self._lock:
            bucket = self._hits[key]
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= limit:
                retry_after = max(1, math.ceil(self._window_s - (now - bucket[0])))
                raise ApiError(
                    429,
                    "rate_limited",
                    f"Too many requests. Please try again in {retry_after}s.",
                    headers={"Retry-After": str(retry_after)},
                )
            bucket.append(now)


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
