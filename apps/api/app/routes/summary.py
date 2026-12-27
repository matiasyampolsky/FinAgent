"""GET /api/summary?month=YYYY-MM route."""

from __future__ import annotations

import re

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from app.config import Settings
from app.db.session import get_session
from app.errors import ApiError
from app.security import check_db_rate_limit, client_ip, get_app_settings, require_api_key
from app.services.finance import get_monthly_summary

router = APIRouter(prefix="/api", dependencies=[Depends(require_api_key)])
_MONTH_RE = re.compile(r"^(\d{4})-(\d{2})$")


def _parse_month(value: str) -> tuple[int, int]:
    match = _MONTH_RE.match(value)
    if not match:
        raise ApiError(422, "validation_error", "month must be in YYYY-MM format.")
    year, month = int(match.group(1)), int(match.group(2))
    if not 1 <= month <= 12:
        raise ApiError(422, "validation_error", "month must be between 01 and 12.")
    return year, month


@router.get("/summary")
def summary(
    request: Request,
    month: str | None = Query(default=None, description="Calendar month in YYYY-MM format."),
    session: Session = Depends(get_session),  # noqa: B008
    settings: Settings = Depends(get_app_settings),  # noqa: B008
) -> dict[str, object]:
    check_db_rate_limit(
        session,
        bucket="other",
        key=client_ip(request),
        limit=settings.rate_limit_other_per_minute,
        window_s=60,
    )
    target = month if month is not None else settings.reference_date.strftime("%Y-%m")
    year, month_num = _parse_month(target)
    return get_monthly_summary(session, year, month_num, currency=settings.currency)
