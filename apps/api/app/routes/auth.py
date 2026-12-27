"""Server-to-server authentication routes backed by PostgreSQL sessions and rate limits."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.auth import (
    create_session,
    revoke_session,
    verify_password,
    verify_session,
    verify_totp,
)
from app.config import Settings
from app.db.session import get_session
from app.errors import ApiError
from app.security import (
    check_db_rate_limit,
    clear_rate_limit_hits,
    client_ip,
    get_app_settings,
    record_rate_limit_hit,
    require_api_key,
)

router = APIRouter(prefix="/api/auth", dependencies=[Depends(require_api_key)])


class AuthConfigOut(BaseModel):
    mfa_enabled: bool


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    password: str = Field(min_length=1, max_length=256)
    totp_code: str | None = Field(default=None, max_length=16)


class LoginOut(BaseModel):
    token: str
    max_age_seconds: int


class VerifyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    token: str = Field(min_length=1, max_length=256)


class VerifyOut(BaseModel):
    authenticated: bool


class LogoutRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    token: str | None = Field(default=None, max_length=256)
    revoke_all: bool = False


class LogoutOut(BaseModel):
    authenticated: bool
    revoked: int


@router.get("/config", response_model=AuthConfigOut)
def auth_config(
    settings: Settings = Depends(get_app_settings),  # noqa: B008
) -> AuthConfigOut:
    return AuthConfigOut(mfa_enabled=bool(settings.totp_secret.get_secret_value().strip()))


@router.post("/login", response_model=LoginOut)
def login(
    body: LoginRequest,
    request: Request,
    session: Session = Depends(get_session),  # noqa: B008
    settings: Settings = Depends(get_app_settings),  # noqa: B008
) -> LoginOut:
    expected_pw = settings.access_password.get_secret_value()
    if not expected_pw:
        raise ApiError(503, "server_misconfigured", "Authentication is not configured.")

    ip = client_ip(request)
    check_db_rate_limit(
        session,
        bucket="login",
        key=ip,
        limit=settings.rate_limit_login_per_minute,
        window_s=60,
    )
    check_db_rate_limit(
        session,
        bucket="login_fail",
        key=ip,
        limit=settings.login_lockout_max_failures,
        window_s=settings.login_lockout_window_minutes * 60,
        record=False,
    )

    pw_ok = verify_password(body.password, expected_pw)
    totp_secret = settings.totp_secret.get_secret_value().strip()
    mfa_ok = True
    if totp_secret:
        mfa_ok = verify_totp(body.totp_code or "", totp_secret)

    if not pw_ok or not mfa_ok:
        record_rate_limit_hit(session, bucket="login_fail", key=ip)
        message = (
            "Invalid password or authenticator code."
            if totp_secret
            else "Incorrect password. Please try again."
        )
        raise ApiError(401, "unauthorized", message)

    clear_rate_limit_hits(session, bucket="login_fail", key=ip)
    token, max_age = create_session(session, ttl_hours=settings.session_ttl_hours)
    return LoginOut(token=token, max_age_seconds=max_age)


@router.post("/verify", response_model=VerifyOut)
def verify(
    body: VerifyRequest,
    session: Session = Depends(get_session),  # noqa: B008
) -> VerifyOut:
    return VerifyOut(authenticated=verify_session(session, body.token))


@router.post("/logout", response_model=LogoutOut)
def logout(
    body: LogoutRequest,
    session: Session = Depends(get_session),  # noqa: B008
) -> LogoutOut:
    revoked = revoke_session(session, body.token, revoke_all=body.revoke_all)
    return LogoutOut(authenticated=False, revoked=revoked)
