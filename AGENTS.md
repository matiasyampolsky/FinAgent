# AGENTS.md

Guidance for humans and coding agents working on **FinAgent**.
The source of truth is [`docs/SPEC.md`](docs/SPEC.md). Progress lives in
[`docs/PROGRESS.md`](docs/PROGRESS.md); every non-obvious choice is recorded in
[`docs/DECISIONS.md`](docs/DECISIONS.md).

## What this is
A personal-finance Q&A agent over a PostgreSQL database of **synthetic** transactions
(currency ILS, amounts in agorot). The LLM never writes SQL: it can only call 8 typed tools.
The same tool registry is exposed through the API agent and an MCP stdio server.

## Layout
```
apps/api/            FastAPI backend (uv project)
  app/config.py      Settings (pydantic-settings, reads ../../.env)
  app/db/            SQLAlchemy models, engine/session
  app/services/      Pure query functions (SQLAlchemy Core, parameterized)
  app/tools/         Pydantic tool I/O + registry (single source for agent + MCP)
  app/llm/           LLMClient protocol, OpenAI-compatible client, FakeLLM (tests only)
  app/agent/         Tool-calling loop, system prompt, memory, run logging
  app/routes/        HTTP routes
  app/mcp_server.py  MCP stdio server
  alembic/           Migrations
  scripts/           seed.py, init_env.py, ask.py
  evals/             questions.jsonl, expected.py (independent), run_eval.py, report.md
  tests/             pytest (unit + integration against real Postgres)
apps/web/            Next.js App Router frontend (npm)
docs/                SPEC, PROGRESS, DECISIONS, DATA (seed + anomaly docs)
```

## Commands (run from repo root)
| Command | What it does |
|---|---|
| `make setup` | Creates `.env` from `.env.example` (random secrets), installs API (uv) and web (npm) deps, Playwright browser |
| `make dev` | Runs migrations + seed, then API (:8000) and web (:3000) |
| `make seed` | `alembic upgrade head` + idempotent seed |
| `make test` | Backend pytest with coverage (needs Postgres) + web Vitest |
| `make lint` | Ruff, mypy, ESLint, `tsc --noEmit` |
| `make eval` | Runs the real agent over `evals/questions.jsonl`, writes `evals/report.md` |
| `make e2e` | Playwright E2E (needs API + web running) |
| `docker compose up --build` | db + migrate/seed + api + web |

Backend only: `cd apps/api && uv run pytest`, `uv run ruff check .`, `uv run mypy app`.
Web only: `cd apps/web && npm run lint && npm run typecheck && npm test`.

## Conventions
- Python 3.12+, type hints everywhere, `mypy --strict` on `app/`. Ruff for lint + format.
- Money is **always integer agorot** (`*_cents`, `int`). Never use floats for money.
  `cost_usd` is `Decimal`/`NUMERIC`. Percentages may be floats (not money).
- `amount_cents` is always positive; sign comes from `type` (`expense` | `income`).
- "Today" is `settings.reference_date` (`REFERENCE_DATE`, default 2026-12-31). Never call
  `date.today()` for business logic.
- All date ranges are inclusive (`start_date <= date <= end_date`).
- Services use SQLAlchemy Core with bound parameters only. No string-built SQL.
- Tools: one Pydantic input model + one output model each, registered in
  `app/tools/registry.py`. Adding a tool = service function + models + registry entry + tests.
- Errors to clients: `{"error": {"code", "message"}}`, never stack traces.
- Frontend: TypeScript strict, server-side proxy (`app/api/*` route handlers) holds the API key;
  the browser never sees secrets nor calls the backend directly.
- UI copy, code, comments and README in English.

## Rules
- No TODOs, empty functions, disabled tests, or mock data in the real path. `FakeLLM` is
  test-only.
- Never commit secrets. Keep `.env.example` in sync with `app/config.py` and web env usage.
- Do not claim something works without running it. Record verification in `PROGRESS.md`.
- Work milestone by milestone (H1..H7); commit when a milestone's checks pass.
- Ambiguity → choose the simplest option and log it in `docs/DECISIONS.md`.
- Security: every `/api/*` backend route requires `X-API-Key`; the web requires a login
  (single owner password) before showing any data.

## Testing notes
- Tests need PostgreSQL at `TEST_DATABASE_URL` (default
  `postgresql+psycopg://finagent:finagent@localhost:5432/finagent_test`).
  The test session migrates and seeds that DB; unit tests use rollback transactions.
- LLM tests use `FakeLLM` only; CI never uses real keys. Real-LLM checks: `make eval`
  and `uv run python scripts/ask.py "question"`.
