"""Tests for DB-backed revocable sessions, durable rate limiting, brute-force lockout, and TOTP."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import update
from sqlalchemy.orm import Session

from app.auth import create_session, generate_totp, verify_password, verify_session, verify_totp
from app.config import Settings
from app.db.models import UserSession
from app.llm.fake import FakeLLM
from app.main import create_app

HEADERS = {"X-API-Key": "test-api-key"}
TOTP_SECRET = "JBSWY3DPEHPK3PXP"


def _make_auth_client(
    *,
    totp_secret: str = "",
    rate_limit_login_per_minute: int = 10,
    login_lockout_max_failures: int = 4,
    session_ttl_hours: int = 8,
) -> TestClient:
    settings = Settings(
        env="test",
        reference_date=date(2026, 12, 31),
        currency="ILS",
        api_key="test-api-key",  # type: ignore[arg-type]
        access_password="owner-secret-password",  # type: ignore[arg-type]
        totp_secret=totp_secret,  # type: ignore[arg-type]
        rate_limit_login_per_minute=rate_limit_login_per_minute,
        login_lockout_max_failures=login_lockout_max_failures,
        login_lockout_window_minutes=15,
        session_ttl_hours=session_ttl_hours,
    )
    return TestClient(create_app(settings=settings, llm_client=FakeLLM([])))


def test_password_and_totp_helpers() -> None:
    assert verify_password("abc", "abc") is True
    assert verify_password("abc", "xyz") is False
    assert verify_password("", "xyz") is False

    now = 1_700_000_000
    code = generate_totp(TOTP_SECRET, for_time=now)
    assert len(code) == 6
    assert code.isdigit()
    assert verify_totp(code, TOTP_SECRET, for_time=now) is True
    # +/- 1 time step skew allowed.
    assert verify_totp(code, TOTP_SECRET, for_time=now + 30) is True
    assert verify_totp(code, TOTP_SECRET, for_time=now - 30) is True
    # Beyond skew rejected.
    assert verify_totp(code, TOTP_SECRET, for_time=now + 90) is False
    assert verify_totp("12ab", TOTP_SECRET, for_time=now) is False
    assert verify_totp("000000", "!!!bad!!!", for_time=now) is False


def test_session_lifecycle_revoke_single_and_all() -> None:
    client = _make_auth_client()
    ip_hdr = {**HEADERS, "X-Forwarded-For": "198.51.100.1"}

    cfg = client.get("/api/auth/config", headers=HEADERS)
    assert cfg.status_code == 200
    assert cfg.json() == {"mfa_enabled": False}

    r1 = client.post("/api/auth/login", headers=ip_hdr, json={"password": "owner-secret-password"})
    assert r1.status_code == 200
    tok1 = r1.json()["token"]
    assert r1.json()["max_age_seconds"] == 8 * 3600

    r2 = client.post("/api/auth/login", headers=ip_hdr, json={"password": "owner-secret-password"})
    assert r2.status_code == 200
    tok2 = r2.json()["token"]

    assert client.post("/api/auth/verify", headers=HEADERS, json={"token": tok1}).json() == {
        "authenticated": True
    }

    # Revoke only tok1; tok2 stays valid.
    out1 = client.post("/api/auth/logout", headers=HEADERS, json={"token": tok1})
    assert out1.status_code == 200
    assert out1.json() == {"authenticated": False, "revoked": 1}
    assert client.post("/api/auth/verify", headers=HEADERS, json={"token": tok1}).json() == {
        "authenticated": False
    }
    assert client.post("/api/auth/verify", headers=HEADERS, json={"token": tok2}).json() == {
        "authenticated": True
    }

    # Create a third session and revoke ALL sessions across instances.
    client_b = _make_auth_client()
    r3 = client_b.post(
        "/api/auth/login", headers=ip_hdr, json={"password": "owner-secret-password"}
    )
    tok3 = r3.json()["token"]
    out_all = client_b.post("/api/auth/logout", headers=HEADERS, json={"revoke_all": True})
    assert out_all.status_code == 200
    assert out_all.json()["revoked"] >= 2
    assert client.post("/api/auth/verify", headers=HEADERS, json={"token": tok2}).json() == {
        "authenticated": False
    }
    assert client.post("/api/auth/verify", headers=HEADERS, json={"token": tok3}).json() == {
        "authenticated": False
    }


def test_expired_session_is_rejected(session: Session) -> None:
    token, _ = create_session(session, ttl_hours=1)
    assert verify_session(session, token) is True
    session.execute(
        update(UserSession).values(expires_at=datetime.now(tz=UTC) - timedelta(seconds=10))
    )
    session.commit()
    assert verify_session(session, token) is False


def test_durable_login_rate_limit_and_bruteforce_lockout() -> None:
    # Two separate app instances share the exact same Postgres rate_limit_hits table.
    app_a = _make_auth_client(rate_limit_login_per_minute=2, login_lockout_max_failures=10)
    app_b = _make_auth_client(rate_limit_login_per_minute=2, login_lockout_max_failures=10)
    hdr = {**HEADERS, "X-Forwarded-For": "203.0.113.10"}

    assert app_a.post("/api/auth/login", headers=hdr, json={"password": "bad"}).status_code == 401
    assert app_b.post("/api/auth/login", headers=hdr, json={"password": "bad"}).status_code == 401
    limited = app_a.post("/api/auth/login", headers=hdr, json={"password": "bad"})
    assert limited.status_code == 429
    assert "retry-after" in limited.headers

    # Brute-force lockout across login_fail bucket (min allowed threshold is 3).
    lock_app = _make_auth_client(rate_limit_login_per_minute=20, login_lockout_max_failures=3)
    lock_hdr = {**HEADERS, "X-Forwarded-For": "203.0.113.20"}
    assert (
        lock_app.post("/api/auth/login", headers=lock_hdr, json={"password": "x"}).status_code
        == 401
    )
    assert (
        lock_app.post("/api/auth/login", headers=lock_hdr, json={"password": "y"}).status_code
        == 401
    )
    assert (
        lock_app.post("/api/auth/login", headers=lock_hdr, json={"password": "z"}).status_code
        == 401
    )
    locked = lock_app.post(
        "/api/auth/login", headers=lock_hdr, json={"password": "owner-secret-password"}
    )
    assert locked.status_code == 429


def test_totp_enabled_login_flow() -> None:
    client = _make_auth_client(totp_secret=TOTP_SECRET)
    hdr = {**HEADERS, "X-Forwarded-For": "203.0.113.30"}

    assert client.get("/api/auth/config", headers=HEADERS).json() == {"mfa_enabled": True}

    # Missing code rejected.
    r_missing = client.post(
        "/api/auth/login", headers=hdr, json={"password": "owner-secret-password"}
    )
    assert r_missing.status_code == 401

    # Wrong code rejected.
    r_wrong = client.post(
        "/api/auth/login",
        headers=hdr,
        json={"password": "owner-secret-password", "totp_code": "000000"},
    )
    assert r_wrong.status_code == 401

    # Valid code succeeds.
    valid_code = generate_totp(TOTP_SECRET)
    r_ok = client.post(
        "/api/auth/login",
        headers=hdr,
        json={"password": "owner-secret-password", "totp_code": valid_code},
    )
    assert r_ok.status_code == 200
    assert r_ok.json()["token"]
