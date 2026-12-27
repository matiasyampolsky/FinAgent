"""Local development runner: migrate + seed, then start the API and the web app together.

Usage (from apps/api):  uv run python -m scripts.dev
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

from scripts.seed import main as seed_main

API_DIR = Path(__file__).resolve().parents[1]
WEB_DIR = API_DIR.parent / "web"


def main() -> int:
    seed_main()
    npm = shutil.which("npm")
    if npm is None:
        print("npm not found on PATH; install Node.js 20+.", file=sys.stderr)
        return 1
    api = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:app", "--reload", "--port", "8000"],
        cwd=API_DIR,
    )
    web = subprocess.Popen([npm, "run", "dev"], cwd=WEB_DIR)  # noqa: S603 - fixed argv
    print("API: http://localhost:8000  Web: http://localhost:3000  (Ctrl+C to stop)")
    try:
        return api.wait() or web.wait()
    except KeyboardInterrupt:
        return 0
    finally:
        for proc in (api, web):
            if proc.poll() is None:
                proc.terminate()


if __name__ == "__main__":
    sys.exit(main())
