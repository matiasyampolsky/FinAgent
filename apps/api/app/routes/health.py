"""Health check (public, no data exposed)."""

from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from app.db.session import check_database

router = APIRouter()


@router.get("/health")
def health() -> JSONResponse:
    db_ok = check_database()
    return JSONResponse(
        status_code=200 if db_ok else 503,
        content={"status": "ok" if db_ok else "degraded", "database": "ok" if db_ok else "down"},
    )
