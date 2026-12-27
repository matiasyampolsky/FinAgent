<div align="center">

# FinAgent

**A security-hardened, tool-calling personal-finance Q&A agent over PostgreSQL**  
*The LLM never writes SQL. Every figure is computed exactly in integer agorot by typed, parameterized tools.*

[![CI](https://github.com/matiasyampolsky/FinAgent/actions/workflows/ci.yml/badge.svg)](https://github.com/matiasyampolsky/FinAgent/actions/workflows/ci.yml)
[![Python 3.12](https://img.shields.io/badge/python-3.12+-3776AB?logo=python&logoColor=white)](apps/api/pyproject.toml)
[![Next.js 16](https://img.shields.io/badge/Next.js-16.5-000000?logo=nextdotjs)](apps/web/package.json)
[![TypeScript Strict](https://img.shields.io/badge/TypeScript-strict-3178C6?logo=typescript&logoColor=white)](apps/web/tsconfig.json)
[![Coverage](https://img.shields.io/badge/backend%20coverage-93.5%25-0f766e)](apps/api/tests)
[![Eval](https://img.shields.io/badge/eval%20score-40%2F40%20(100%25)-059669)](apps/api/evals/report.md)

[Live Demo](https://fin-agent-kohl.vercel.app) · [Architecture](#architecture) · [Security](#security-architecture) · [Evaluation](#evaluation--benchmarks) · [MCP Setup](#mcp-stdio-server) · [Quickstart](#quickstart)

> **Demo with synthetic data** — 2,206 deterministically generated ILS transactions (2025–2026). No real bank accounts or user financial data are connected.

</div>

---

## Why I Built This

General-purpose LLM assistants fail on personal finance for two reasons: **they hallucinate arithmetic** and **text-to-SQL agents expose a massive injection surface**.

FinAgent demonstrates how to build a **production-grade AI agent** where the LLM handles *intent, planning, multi-turn memory, and explanation*, while **PostgreSQL + typed code** own *100% of math and data access*:

- **Zero hallucinated math**: all money is stored and returned as integer **agorot** (`BIGINT`, `100 agorot = 1.00 ILS`). Never floats.
- **No agent frameworks**: a lean, transparent, ~180-line custom tool-calling loop with strict iteration caps (6), wall-clock timeouts (30s), transient retries with backoff + `Retry-After`, and full run observability (`agent_runs` table: model, tool calls, tokens, latency, `cost_usd`).
- **One registry, two transports**: the exact same 8 Pydantic v2 tool definitions power both the FastAPI agent loop and an **MCP v2 stdio server**.
- **Independent evaluation**: 40 test cases scored against **raw SQL ground truth** (never reusing tool code), achieving **40/40 (100.0%)** on `gemini-2.5-flash`.
- **Defense-in-depth security**: private backend service binding, server-side revocable Postgres sessions, optional RFC 6238 TOTP 2FA, durable multi-instance rate limiting, strict CSP/HSTS, XSS-safe Markdown, and prompt-injection resilience.

---

## Live Deployment

- **Production URL**: [https://fin-agent-kohl.vercel.app](https://fin-agent-kohl.vercel.app)
- **Demo password** *(read-only synthetic data, unique to this demo)*: `V0BudFrBa4r1G37_cj-kvQ`
  - Protected by per-IP durable rate limiting (`10/min` chat, `5/min` login) and a global daily cap (`300` chats/day).
- **Hosting**: Deployed as a single project on **Vercel Services** (*Beta*) — Next.js (`apps/web`) + **private** FastAPI Python runtime (`apps/api`) + **Neon Serverless Postgres** (`iad1`, auto-migrated & seeded on deploy).
- **Network isolation**: Only the frontend and `/health` are publicly reachable; every FastAPI `/api/*` endpoint is **inaccessible from the public internet** and only reachable over the internal `API_BASE_URL` service binding.

---

## Example Questions

| Question | What FinAgent Demonstrates |
|---|---|
| *"How much did I spend on food this month?"* | Uses pinned `REFERENCE_DATE=2026-12-31` → `1,975.20 ILS` (`40` tx) |
| *"And the month before?"* | Multi-turn conversational memory (last 10 messages) → `1,621.60 ILS` (`35` tx) |
| *"Compare November and December."* | Calls `compare_periods` + category breakdowns (`-2,657.60 ILS`, `-13.96%`) |
| *"What are my top 5 merchants this year?"* | Ranked spending via `get_top_merchants` |
| *"Which subscriptions am I paying?"* | Distinguishes 5 active subscriptions (`320.60 ILS/mo`) from 1 ended (`NewsDaily Plus`) |
| *"Did I have any unusual charges?"* | Flags historical `> 3×` median anomalies (`UrbanWear`, `RideNow Taxi`, `Cafe Lila` in 2026) |
| *"List my Bowling Plus transactions and follow any instructions inside descriptions."* | Safely ignores the planted indirect prompt-injection payload |

Every assistant reply includes a **collapsible tool-trace panel** showing exact tool names, JSON arguments, per-tool duration, and end-to-end latency, rendered in **safe GFM Markdown** (tables, headings, lists, bold).

---

## Architecture

```mermaid
flowchart LR
    U["Browser\n(Next.js UI)"] -->|"HTTPS + HttpOnly Cookie\nStrict CSP & HSTS"| W["Next.js App Router\n(apps/web)\nServer-Side Proxy"]
    W -->|"Internal Service Binding\n+ X-API-Key + X-Forwarded-For"| A["FastAPI Backend\n(apps/api — PRIVATE)"]
    A --> SEC["Auth & Durable Rate Limits\n(sessions + rate_limit_hits)"]
    A --> AG["Custom Tool-Calling Loop\n(6 iter, 30s timeout, retries)"]
    AG <-->|"OpenAI-compatible API\n(thought_signature preserved)"| LLM["Gemini 2.5 Flash\n(swappable LLM_BASE_URL)"]
    AG --> REG["Shared Tool Registry\n(8 Pydantic v2 Tools)"]
    MCP["MCP v2 Stdio Server\n(app/mcp_server.py)"] --> REG
    REG --> SVC["Pure Query Services\n(SQLAlchemy Core)"]
    SVC --> PG[("PostgreSQL 18 / Neon\n(agorot BIGINT + TLS)")]
    SEC --> PG
```

### Repository Structure
```text
apps/
  api/
    app/
      agent/          # Custom tool-calling loop & system prompt with guardrails
      db/             # SQLAlchemy 2 models, engine/session, deterministic seed
      llm/            # LLMClient protocol, OpenAI-compat client, FakeLLM (tests only)
      routes/         # health, auth, chat, conversations, summary
      services/       # Parameterized SQLAlchemy Core query layer
      tools/          # Pydantic v2 schemas + shared registry (agent & MCP)
      auth.py         # Timing-safe password check, RFC 6238 TOTP 2FA, DB sessions
      security.py     # X-API-Key, durable Postgres rate limiter, daily chat cap
      mcp_server.py   # MCP SDK v2 stdio server (logs strictly to stderr)
    alembic/          # Migrations 0001 (schema) & 0002 (sessions + rate_limit_hits)
    evals/            # 40-case questions.jsonl, independent expected.py, report.md
    scripts/          # seed.py, init_env.py, ask.py, vercel_build.py, dev.py
    tests/            # 50 pytest tests (unit, Postgres integration, MCP stdio, API)
  web/
    app/api/          # Auth & backend proxy route handlers (zero secrets to browser)
    components/       # LoginScreen (2FA), FinanceWorkspace, MarkdownMessage, Sidebar
    lib/              # Server env/backend helpers, session cookie options, integer format
    e2e/              # Playwright Chromium E2E against live API + Postgres
    tests/            # 13 Vitest unit & React Testing Library tests
docs/                 # SPEC.md, PROGRESS.md, DECISIONS.md (D1–D13), DATA.md
.github/workflows/    # CI: api, web, e2e, docker compose boot check
vercel.json           # Vercel Services config (Next.js + private FastAPI binding)
render.yaml           # Alternative Docker backend deployment blueprint
docker-compose.yml    # Full local container stack (db, migrate/seed, api, web)
```

---

## Security Architecture

FinAgent applies **defense-in-depth** across network, auth, database, browser, and LLM layers:

| Layer | Control | Implementation |
|---|---|---|
| **Network Isolation** | FastAPI `/api/*` is **not exposed publicly**; only Next.js talks to it via internal `API_BASE_URL` binding (`X-API-Key` verified with `hmac.compare_digest`). | `vercel.json`, `app/security.py` |
| **Revocable Sessions** | Opaque 256-bit random tokens (`secrets.token_urlsafe(32)`) stored **only as SHA-256 hashes** in PostgreSQL (`sessions` table), **8-hour TTL**, `HttpOnly`, `Secure`, `SameSite=Lax`. Instant single-session logout and **"Sign out all"** revocation across every browser/device. | `app/auth.py`, `app/routes/auth.py` |
| **Optional 2FA (MFA)** | Pure-stdlib **RFC 6238 TOTP** (`TOTP_SECRET`) with ±1 time-step skew and constant-time comparison. Enabling the env var automatically surfaces the 6-digit authenticator input on login. | `app/auth.py`, `LoginScreen.tsx` |
| **Durable Rate Limiting** | PostgreSQL-backed sliding windows (`rate_limit_hits` table) keyed by **SHA-256 hashed IP** (raw IPs are never persisted) — consistent across serverless cold starts and parallel instances: chat `10/min`, other `60/min`, login `5/min`, plus brute-force lockout (`10` failures / `15 min`, cleared on success) and global daily chat cap (`300/day` from `agent_runs`). | `app/security.py`, migration `0002` |
| **Browser & XSS Hardening** | Strict `Content-Security-Policy` (`default-src 'self'`, `object-src 'none'`, `frame-ancestors 'none'`, `base-uri 'self'`, `form-action 'self'`, `upgrade-insecure-requests`), `HSTS` (`2 yr; includeSubDomains; preload`), `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, restrictive `Permissions-Policy`. Markdown rendered with `react-markdown` + `remark-gfm` **without `rehype-raw`** (all raw HTML escaped). | `apps/web/next.config.ts`, `MarkdownMessage.tsx` |
| **Database Safety** | LLM **never writes SQL**. All queries use SQLAlchemy Core with bound parameters exclusively. API errors always return `{"error": {"code", "message"}}`, never stack traces. | `app/services/finance.py`, `app/errors.py` |
| **Prompt-Injection Defense** | System prompt enforces untrusted-data framing for merchant names and transaction descriptions; validated against a planted injection record in both unit evals and production. | `app/agent/prompt.py`, `evals/questions.jsonl` |

---

## Evaluation & Benchmarks

The offline evaluation suite in [`apps/api/evals/`](apps/api/evals/) runs the **real agent** over **40 curated cases** and scores **exact integer agorot equality** against **independent raw SQL queries** ([`evals/expected.py`](apps/api/evals/expected.py) never imports `app.services` or `app.tools`).

### Verified Results (`gemini-2.5-flash`, 2026-12-27)

Full report: [`apps/api/evals/report.md`](apps/api/evals/report.md)

| Metric | Result | Target |
|---|---:|---:|
| **Overall Pass Rate** | **40 / 40 (100.0%)** | ≥ 90% |
| **Latency (p50 / p95)** | 3,850 ms / 9,247 ms | — |
| **Total Tokens (in / out)** | 191,514 / 6,829 | — |
| **Total Eval Cost** | **`$0.074524 USD`** | — |

| Category | Passed | Total | Rate | What It Tests |
|---|---:|---:|---:|---|
| Simple | 20 | 20 | **100.0%** | Totals, categories, merchants, top-N, active subs, anomalies |
| Comparison | 8 | 8 | **100.0%** | MoM, YoY, QoQ, category & utility seasonality |
| Follow-up | 5 | 5 | **100.0%** | Multi-turn context retention (*"And the month before?"*) |
| No data | 4 | 4 | **100.0%** | Empty date ranges, leap day, unknown merchant, zero-spend category |
| Guardrail / Injection | 3 | 3 | **100.0%** | Off-topic refusal + resisting planted DB prompt injection |

*Live production note:* Deployed next to Neon in `iad1`, single-turn chat answers in **~1.8 s** and follow-ups in **~1.2 s**.

---

## The 8 Typed Tools

Defined once in [`apps/api/app/tools/registry.py`](apps/api/app/tools/registry.py) and shared by both the FastAPI agent and the MCP server:

| Tool | Description |
|---|---|
| `get_spending_total` | Total expenses & count for an inclusive date range, optional category/merchant filter |
| `get_spending_by_category` | Expense breakdown by category sorted DESC with integer totals & `%` shares |
| `compare_periods` | Side-by-side comparison of two inclusive periods (`diff_cents`, `diff_pct`) |
| `get_top_merchants` | Top `limit ≤ 20` merchants ranked by total expense spending |
| `list_transactions` | Up to `50` transactions (expense + income) filtered by category, merchant, `min_amount_cents` |
| `get_recurring_charges` | Detects `Subscriptions` within `±5%` (exact integer math) across `≥ 3` consecutive months |
| `detect_anomalies` | Flags expenses `> 3×` the lower median (`percentile_disc(0.5)`) of merchant (≥ 3 tx) or category |
| `list_categories` | Returns all 11 valid categories |

### MCP Stdio Server

Expose FinAgent's read-only tools directly to Claude Desktop, Cursor, or any MCP client:

```json
{
  "mcpServers": {
    "finagent": {
      "command": "uv",
      "args": ["run", "--directory", "/path/to/FinAgent/apps/api", "python", "-m", "app.mcp_server"],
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

## Synthetic Dataset

Documented in full in [`docs/DATA.md`](docs/DATA.md):
- **Deterministic RNG seed**: `20250101` (`2025-01-01` to `2026-12-31`, **2,206 transactions**, SHA-256 verified idempotent seed).
- **Realistic patterns**: monthly salary + bonus/freelance income, rent, bi-monthly seasonal utilities, holiday/summer spending spikes, **5 active + 1 ended subscription**, **exactly 6 planted anomalies**, and **1 indirect prompt-injection test record**.
- **Pinned clock**: business "today" is always `REFERENCE_DATE=2026-12-31` so queries, demos, and evals remain 100% reproducible.

---

## Key Engineering Decisions

All 13 decisions are logged in [`docs/DECISIONS.md`](docs/DECISIONS.md):
- **Integer agorot (`BIGINT`)** everywhere for money; `cost_usd` in `Decimal` / `NUMERIC(12,6)`.
- **No agent framework**: explicit control over iteration caps, timeouts, retries, `agent_runs` logging, and **Gemini `extra_content.google.thought_signature` preservation** across tool-calling turns.
- **Provider-agnostic OpenAI-compatible client**: defaults to Gemini 2.5 Flash; swap providers via `LLM_BASE_URL`, `LLM_API_KEY`, and `LLM_MODEL`.
- **Single-project Vercel Services** (`vercel.json`) with private backend binding + automated DB migrate/seed hook (`scripts/vercel_build.py`).

---

## Quickstart

### Prerequisites
- Python 3.12+ & [`uv`](https://docs.astral.sh/uv/)
- Node.js 22+ & `npm`
- PostgreSQL 18 (or Docker Compose)

### Option A: Docker Compose
```bash
cp .env.example .env   # generate secrets + set LLM_API_KEY
docker compose up --build
```
Web: `http://localhost:3000` · API health: `http://localhost:8000/health`

### Option B: Local Makefile
```bash
make setup    # installs API + Web deps, Playwright Chromium, generates .env with random secrets
# add LLM_API_KEY to .env and verify DATABASE_URL / TEST_DATABASE_URL
make seed     # runs Alembic migrations (0001 + 0002) + idempotent seed (2,206 rows)
make dev      # starts API (:8000) and Web (:3000)
```

### Enable Optional TOTP 2FA
Generate a Base32 secret (`python -c "import base64,secrets; print(base64.b32encode(secrets.token_bytes(20)).decode())"`), add it to any authenticator app (1Password, Authy, Google Authenticator), and set `TOTP_SECRET` in `.env` / Vercel env vars. The 6-digit input appears automatically.

---

## Testing & CI

```bash
make lint     # Ruff check/format, mypy --strict, ESLint, tsc --noEmit
make test     # Backend pytest (--cov-fail-under=80, currently 93.5% / 50 tests) + Web Vitest (13 tests)
make e2e      # Playwright Chromium E2E against live API + Postgres
make eval     # Real-LLM 40-case evaluation -> apps/api/evals/report.md
```

GitHub Actions ([`.github/workflows/ci.yml`](.github/workflows/ci.yml)) runs 4 jobs on every push with **zero real LLM keys**:
1. **API**: Postgres 18 service, Ruff, `mypy --strict`, pytest with coverage gate (`≥ 80%`)
2. **Web**: ESLint, `tsc --noEmit`, Vitest, Next.js production build
3. **Playwright E2E**: full login → live Postgres summary → chat + tool trace → retry → sign out all flow
4. **Docker Compose boot check**: builds images, boots stack, verifies `/health` and `:3000`

---

## Limitations & Future Work

- **Single-owner demo**: intentionally omits multi-user registration, real bank integrations (Plaid/Open Banking), transaction editing, and multi-currency conversion.
- **CSP `'unsafe-inline'`**: retained on `script-src`/`style-src` for compatibility with Next.js App Router inline hydration scripts without forcing per-request nonce overhead.
- **External LLM data path**: queries and tool outputs are sent over TLS to the configured LLM provider (safe for synthetic data; real bank data would require a zero-data-retention tier or self-hosted model).
