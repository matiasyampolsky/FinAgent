"""Vercel build hook: run Alembic migrations + idempotent seed when a remote DB is configured."""

from __future__ import annotations

import os
import sys

from scripts.seed import main as seed_main


def main() -> int:
    url = os.environ.get("DATABASE_URL", "").strip()
    if not url or "localhost" in url or "127.0.0.1" in url:
        print("Skipping DB migration/seed during build (no remote DATABASE_URL configured).")
        return 0
    return seed_main()


if __name__ == "__main__":
    sys.exit(main())
