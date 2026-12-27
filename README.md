# FinAgent

A personal-finance Q&A agent over a PostgreSQL database of **100% synthetic** transactions
(currency **ILS**, stored and computed in integer **agorot**).

The language model **never writes SQL**. It can only call 8 strictly typed, parameterized tools
from a single shared registry exposed via both the FastAPI agent loop and a stdio MCP server.

> **Demo with synthetic data** — No real bank accounts or user financial data are connected.

## Live Deployment

- **URL**: https://fin-agent-kohl.vercel.app *(owner password required)*
- **Stack**: Deployed via **Vercel Services** (*Beta*) — Next.js (`apps/web`) + private FastAPI
  Python runtime (`apps/api`, reached internally via `API_BASE_URL` service binding; only `/health`
  is exposed publicly) + **Neon Serverless Postgres** (`iad1`, auto-migrated & seeded during build).

---

## Problem

General-purpose chatbots frequently hallucinate arithmetic or generate unsafe SQL when asked
questions about personal spending. FinAgent solves this by:

1. Separating **reasoning** (LLM selects tools and explains results) from **computation**
   (PostgreSQL + SQLAlchemy Core parameterized queries with integer agorot arithmetic).
2. Showing the exact **tools, arguments, and latency** behind every answer in a collapsible panel.
3. Protecting every endpoint with authentication, rate limits, daily quota caps, and prompt-injection
   guardrails.
4. Measuring accuracy continuously with a **40-case evaluation suite** backed by independent raw SQL
   ground truth.

---

## Architecture

```mermaid
flowchart LR
    U[User Browser] -->|HttpOnly session cookie| W["Next.js App Router\n(apps/web)"]
    W -->|"Server-side proxy\n+ X-API-Key"| A["FastAPI API\n(apps/api)"]
    A --> AG["Own Tool-Calling Loop\n(max 6 iter, 30s timeout)"]
    AG <-->|"OpenAI-compatible\nChat Completions"| LLM["LLM Provider\n(Gemini default)"]
    AG --> REG["Shared Tool Registry\n(8 Pydantic v2 tools)"]
    MCP["MCP Stdio Server\n(app/mcp_server.py)"] --> REG
    REG --> SVC["Query Services\n(SQLAlchemy Core)"]
    SVC --> PG[("PostgreSQL 18\n(agorot BIGINT)")]
```

### Security Model
- **Owner-only access**: the web app requires `ACCESS_PASSWORD` verified with timing-safe comparison
  and stores an HMAC-SHA256 signed `HttpOnly`, `SameSite=Lax`, `Secure` (in production) session
  cookie. Unauthenticated requests receive no financial data.
- **No secrets in the browser**: Next.js route handlers (`apps/web/app/api/*`) attach `X-API-Key`
  server-side when calling FastAPI. The browser never sees `API_KEY` or `LLM_API_KEY`.
- **Backend protection**: every `/api/*` route checks `X-API-Key` (`hmac.compare_digest`), enforces
  per-IP sliding-window rate limits (10/min chat, 60/min other), and applies a global daily chat cap
  counted from `agent_runs` in PostgreSQL.
- **Prompt-injection resilience**: merchant names and transaction descriptions are treated strictly
  as untrusted data (validated against a planted injection record in the seed and eval suite).

---

## Tools (Single Shared Registry)

Defined once in [`apps/api/app/tools/registry.py`](apps/api/app/tools/registry.py) and shared by the
API agent and MCP server:

| Tool | Purpose |
|---|---|
| `get_spending_total` | Total expenses & count for an inclusive date range, optional category/merchant filter |
| `get_spending_by_category` | Expense breakdown by category with integer totals and percentage shares |
| `compare_periods` | Compare two inclusive periods (optionally by category); `diff_cents` and `diff_pct` |
| `get_top_merchants` | Top `limit <= 20` merchants ranked by total expense spending |
| `list_transactions` | List up to `50` transactions (expense + income) with optional category/merchant/`min_amount_cents` |
| `get_recurring_charges` | Detect Subscriptions charges within ±5% across 3+ consecutive calendar months |
| `detect_anomalies` | Flag expenses `> 3×` the lower median of the merchant (≥ 3 tx) or category |
| `list_categories` | List all 11 valid categories |

### MCP Client Configuration

Run FinAgent's read-only tools from any MCP client (stdio transport):

```json
{
  "mcpServers": {
    "finagent": {
      "command": "uv",
      "args": ["run", "--directory", "/path/to/FinanceAgent/apps/api", "python", "-m", "app.mcp_server"],
      "env": {
        "DATABASE_URL": "postgresql+psycopg://finagent:finagent@localhost:5432/finagent",
        "REFERENCE_DATE": "2026-12-31",
        "CURRENCY": "ILS"
      }
    }
  }
}
```

---

## Quickstart

### Prerequisites
- Python 3.12+ and [`uv`](https://docs.astral.sh/uv/)
- Node.js 22+ and `npm`
- PostgreSQL 18 (or Docker Compose)

### Option A: Docker Compose
```bash
cp .env.example .env   # edit secrets + set LLM_API_KEY
docker compose up --build
```
Web: `http://localhost:3000` · API health: `http://localhost:8000/health`

### Option B: Local Makefile
```bash
make setup    # installs API + Web deps, Playwright Chromium, generates .env with random secrets
# edit .env to set LLM_API_KEY and ensure DATABASE_URL / TEST_DATABASE_URL point to Postgres
make seed     # runs Alembic migrations + idempotent deterministic seed (2,206 rows)
make dev      # starts API (:8000) and Web (:3000)
```

### Common Commands
| Command | Description |
|---|---|
| `make test` | Backend pytest (`--cov-fail-under=80`) + Web Vitest |
| `make lint` | Ruff check/format, mypy `--strict`, ESLint, `tsc --noEmit` |
| `make eval` | Runs the real agent over 40 cases in `apps/api/evals/questions.jsonl` |
| `make e2e` | Playwright E2E test against running API + Web |

To test individual questions from the terminal against a real LLM:
```bash
cd apps/api
uv run python -m scripts.ask "How much did I spend on food this month?" "And the month before?"
```

---

## Synthetic Dataset

See [`docs/DATA.md`](docs/DATA.md) for the full documentation of the deterministic seed
(`SEED=20250101`, `2025-01-01` to `2026-12-31`, `2,206` rows, 6 subscriptions — 5 active + 1 ended,
and **exactly 6 planted anomalies** plus 1 prompt-injection test record).
Business "today" is pinned to `REFERENCE_DATE=2026-12-31`.

---

## Key Decisions

Full decision log: [`docs/DECISIONS.md`](docs/DECISIONS.md).
- **Money as integer agorot (`BIGINT`)** everywhere; never floats for money.
- **No agent frameworks**: custom 6-iteration tool-calling loop with 30s budget and 2 retries with
  backoff on transient LLM errors.
- **OpenAI-compatible `LLMClient`**: defaults to Gemini's OpenAI-compatible endpoint
  (`gemini-2.5-flash`), swappable via `LLM_BASE_URL` / `LLM_API_KEY` / `LLM_MODEL`.
- **Single source of truth**: `app/tools/registry.py` powers both OpenAI tool schemas and MCP v2
  stdio tools.

---

## Evaluation

The offline eval suite lives in [`apps/api/evals/`](apps/api/evals/):
- **40 cases**: 20 simple, 8 comparisons, 5 multi-turn follow-ups, 4 no-data edge cases, and 3
  guardrail/prompt-injection checks.
- **Independent ground truth**: [`evals/expected.py`](apps/api/evals/expected.py) computes expected
  answers with raw SQL queries and never imports `app.services` or `app.tools`.
- **Metrics**: exact integer agorot accuracy, tool selection, p50/p95 latency, token counts, and
  estimated cost in USD. Target: **≥ 90%**.

### Latest Verified Results (`gemini-2.5-flash`, 2026-12-27)

Full report: [`apps/api/evals/report.md`](apps/api/evals/report.md)

| Metric | Value |
|---|---|
| Overall pass rate | **40 / 40 (100.0%)** (target: ≥ 90%) |
| Latency (p50 / p95) | 3,850 ms / 9,247 ms |
| Tokens (input / output) | 191,514 / 6,829 |
| Estimated cost | `$0.074524 USD` |

| Category | Passed | Total | Rate |
|---|---:|---:|---:|
| Simple | 20 | 20 | 100.0% |
| Comparison | 8 | 8 | 100.0% |
| Follow-up | 5 | 5 | 100.0% |
| No data | 4 | 4 | 100.0% |
| Guardrail / injection | 3 | 3 | 100.0% |

Re-run anytime with `make eval` (requires `LLM_API_KEY` in `.env`).

---

## Limitations

- Single-owner demo with synthetic ILS data; no multi-user auth, bank sync, data editing, or
  multi-currency support.
- Per-IP rate limits live in process memory (suitable for a single API instance; the global daily
  chat cap persists in PostgreSQL).
- Anomaly detection and subscription rules are deterministic heuristics documented in
  [`docs/DECISIONS.md`](docs/DECISIONS.md).
