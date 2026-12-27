"""Shared pytest fixtures.

The suite runs against a real PostgreSQL database (TEST_DATABASE_URL). At session start the
schema is dropped, migrated with Alembic and seeded with the deterministic data set.
"""

from __future__ import annotations

import os
from collections.abc import Iterator

# Point the application at the test database *before* any app module reads settings.
from app.config import Settings, get_settings

_base = Settings()
os.environ["DATABASE_URL"] = _base.test_database_url
os.environ["ENV"] = "test"
os.environ["API_KEY"] = "test-api-key"
os.environ["ACCESS_PASSWORD"] = "test-password"
os.environ["LLM_API_KEY"] = ""
os.environ["CORS_ORIGINS"] = "http://localhost:3000"
get_settings.cache_clear()

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import Connection, text  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.db.seed import seed  # noqa: E402
from app.db.session import get_engine  # noqa: E402
from scripts.seed import migrate  # noqa: E402

API_HEADERS = {"X-API-Key": "test-api-key"}


@pytest.fixture(scope="session", autouse=True)
def _database() -> Iterator[None]:
    engine = get_engine()
    with engine.begin() as conn:
        conn.execute(text("DROP SCHEMA IF EXISTS public CASCADE"))
        conn.execute(text("CREATE SCHEMA public"))
    migrate()
    with engine.begin() as conn:
        seed(conn)
    yield
    engine.dispose()


@pytest.fixture
def conn() -> Iterator[Connection]:
    """A connection inside a transaction that is always rolled back."""
    with get_engine().connect() as connection:
        trans = connection.begin()
        try:
            yield connection
        finally:
            trans.rollback()


@pytest.fixture
def session(conn: Connection) -> Iterator[Session]:
    """ORM session bound to the rolled-back connection (seeded data visible, changes discarded)."""
    with Session(bind=conn, join_transaction_mode="create_savepoint") as s:
        yield s


@pytest.fixture
def client() -> Iterator[TestClient]:
    from app.main import create_app

    with TestClient(create_app()) as test_client:
        yield test_client
