"""CLI: run migrations to head, then load the deterministic seed (idempotent).

Usage (from apps/api):  uv run python -m scripts.seed
"""

from __future__ import annotations

import sys
from pathlib import Path

from alembic.config import Config

from alembic import command
from app.db.seed import fingerprint, generate, seed
from app.db.session import get_engine

API_DIR = Path(__file__).resolve().parents[1]


def migrate() -> None:
    cfg = Config(str(API_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(API_DIR / "alembic"))
    command.upgrade(cfg, "head")


def main() -> int:
    migrate()
    with get_engine().begin() as conn:
        result = seed(conn)
    if result.skipped:
        print(f"Seed already present ({result.total} transactions); nothing to do.")
    else:
        print(f"Seeded {result.inserted} transactions.")
    print(f"Fingerprint: {fingerprint(generate())}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
