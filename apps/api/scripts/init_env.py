"""Create `.env` from `.env.example` with fresh random secrets (idempotent: never overwrites)."""

from __future__ import annotations

import secrets
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
GENERATED = ("API_KEY", "SESSION_SECRET", "ACCESS_PASSWORD")


def main() -> int:
    example = ROOT / ".env.example"
    target = ROOT / ".env"
    if target.exists():
        print(".env already exists; leaving it untouched.")
        return 0
    lines = []
    password = ""
    for line in example.read_text(encoding="utf-8").splitlines():
        key = line.split("=", 1)[0]
        if key in GENERATED and line.strip().endswith("=change-me"):
            value = secrets.token_urlsafe(16 if key == "ACCESS_PASSWORD" else 32)
            if key == "ACCESS_PASSWORD":
                password = value
            line = f"{key}={value}"
        lines.append(line)
    target.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Created {target} with random secrets.")
    print(f"Web login password (ACCESS_PASSWORD): {password}")
    print("Set LLM_API_KEY in .env to use the real agent.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
