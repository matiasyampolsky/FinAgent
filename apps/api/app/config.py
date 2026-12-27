"""Application settings, loaded from environment variables (and `.env` in development)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

GEMINI_OPENAI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai/"


def normalize_database_url(url: str) -> str:
    """Force the psycopg 3 driver for plain `postgres://` / `postgresql://` URLs (Neon, Render)."""
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix) :]
    return url


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        # Commands run from apps/api (dev) or /app (Docker, env injected); missing files ignored.
        env_file=(".env", "../../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    env: Literal["development", "test", "production"] = "development"
    log_level: str = "INFO"

    database_url: str = "postgresql+psycopg://finagent:finagent@localhost:5432/finagent"
    # Only used by the pytest suite.
    test_database_url: str = "postgresql+psycopg://finagent:finagent@localhost:5432/finagent_test"

    # Business "today". Never use the server clock for data questions.
    reference_date: date = date(2026, 12, 31)
    currency: str = "ILS"

    # LLM (any OpenAI-compatible chat completions API; Gemini by default).
    llm_base_url: str = GEMINI_OPENAI_BASE_URL
    llm_api_key: SecretStr = SecretStr("")
    llm_model: str = "gemini-2.5-flash"
    llm_timeout_s: float = 30.0
    llm_max_retries: int = 2
    llm_price_input_per_mtok: Decimal = Decimal("0")
    llm_price_output_per_mtok: Decimal = Decimal("0")
    agent_max_iterations: int = 6
    agent_timeout_s: float = 30.0
    agent_memory_messages: int = 10

    # Security.
    api_key: SecretStr = SecretStr("")
    access_password: SecretStr = SecretStr("")
    # Optional Base32 secret for RFC 6238 TOTP 2FA. When empty, password-only login is used.
    totp_secret: SecretStr = SecretStr("")
    session_ttl_hours: int = Field(default=8, ge=1, le=168)
    login_lockout_max_failures: int = Field(default=10, ge=3)
    login_lockout_window_minutes: int = Field(default=15, ge=1)
    cors_origins: str = "http://localhost:3000"

    # Abuse / quota protection.
    rate_limit_chat_per_minute: int = 10
    rate_limit_other_per_minute: int = 60
    rate_limit_login_per_minute: int = 5
    daily_chat_cap: int = Field(default=300, ge=1)

    @field_validator("database_url", "test_database_url")
    @classmethod
    def _normalize_db_url(cls, value: str) -> str:
        return normalize_database_url(value)

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip().rstrip("/") for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
