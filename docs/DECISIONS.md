# Architectural & Product Decisions

Every non-obvious choice made while building **FinAgent** is logged here.

## D1. Money representation (integer agorot)
All monetary values in the database, services, tools, API responses, and evals are stored and
returned as integer agorot (`*_cents`, `BIGINT` in PostgreSQL, `int` in Python).
`amount_cents` is always positive; the sign is encoded in `type` (`expense` | `income`).
`cost_usd` in `agent_runs` uses `NUMERIC(12,6)` / `Decimal`. Percentages (`share_pct`,
`diff_pct`) and ratios may be floats because they are not money.

## D2. Fixed reference date (`REFERENCE_DATE`)
Business "today" always comes from `settings.reference_date` (default `2026-12-31`), never from
`date.today()` or the server clock. This keeps relative questions ("this month", "this year",
"last month") deterministic for demos, tests, and evals.

## D3. Security model
- **Backend API**: every `/api/*` route requires `X-API-Key` verified with
  `hmac.compare_digest`. `/health` is public and returns only `{status, database}`.
- **Web app**: single owner password (`ACCESS_PASSWORD`) verified server-side, issuing a signed
  HttpOnly session cookie (`SESSION_SECRET`). All browser calls go through Next.js route handlers
  (`app/api/*`), which attach `X-API-Key`. The browser never sees secrets and never calls the
  backend directly.
- **Database safety**: the LLM never writes SQL. All queries use SQLAlchemy Core with bound
  parameters.

## D4. Local PostgreSQL vs Docker
Docker Desktop and WSL are not installed on the local Windows development host (and the shell is
non-admin). For local development and testing, a portable PostgreSQL 18.7 binary runs on
`localhost:5433` (outside the repository, configured in `.env`). `docker-compose.yml` and both
Dockerfiles are maintained cleanly and will be build/boot verified in GitHub Actions (H6).

## D5. MCP SDK v2 (`mcp>=2.4.1`)
`mcp` v2 removed `mcp.server.fastmcp` in favor of `MCPServer` and low-level `Server`. We use
`mcp.server.lowlevel.server.Server` with `on_list_tools` and `on_call_tool` handlers wired
directly to `app/tools/registry.py`, avoiding any duplication of schemas or validation logic.
Logging in `mcp_server.py` is directed strictly to `stderr` so `stdout` carries only JSON-RPC
messages.

## D6. Tool filter & schema conventions
- All date ranges are inclusive (`start_date <= date <= end_date`); `start_date > end_date` fails
  validation cleanly.
- `category` filters match case-insensitively (exact match). Unknown categories raise
  `ToolInputError` listing the valid categories so the LLM can self-correct.
- `merchant` filters match case-insensitively exact first; if no merchant matches exactly, they
  fall back to case-insensitive substring matching (`ILIKE '%q%'` with escaped `%` and `_`).
- `list_transactions` names its minimum amount parameter `min_amount_cents` (integer agorot) to
  stay consistent with the integer-agorot rule across every tool.

## D7. Anomaly detection rule
Over **all** historical `expense` transactions in the database:
- If the transaction's merchant has at least 3 expense transactions, `baseline_cents` is the
  lower median (`percentile_disc(0.5)`) of that merchant's expense amounts (`baseline_source =
  "merchant"`).
- Otherwise, `baseline_cents` is the lower median (`percentile_disc(0.5)`) of the transaction's
  category expense amounts (`baseline_source = "category"`).
- A transaction within `[start_date, end_date]` is flagged iff `amount_cents > 3 * baseline_cents`.

## D8. Recurring charges rule
Considers `expense` transactions in category `Subscriptions`, grouped by merchant and calendar
month. Finds consecutive calendar-month runs (handling Dec → Jan rollover) where every charge in
the run is within ±5% of the run's anchor amount using exact integer math:
`abs(amount_cents - anchor_cents) * 20 <= anchor_cents`.
Merchants with a run of at least 3 consecutive months are returned (preferring the most recent
run of length ≥ 3). `is_active` is `true` when `last_charged` falls in the same `(year, month)`
as `reference_date`. `active_monthly_total_cents` sums `typical_amount_cents` across active
subscriptions only.

## D9. Eval & rate limits
Per-IP rate limits (chat: 10/min, other `/api/*`: 60/min, login: 5/min) use a thread-safe
in-memory sliding 60-second window stored on `app.state`. The global daily chat cap counts rows in
`agent_runs` since UTC midnight, surviving restarts.

## D10. Default LLM endpoint
The OpenAI-compatible client defaults to Gemini's compatibility endpoint
(`https://generativelanguage.googleapis.com/v1beta/openai/`) with `LLM_MODEL=gemini-2.5-flash`,
but works with any OpenAI-compatible Chat Completions provider via `LLM_BASE_URL`, `LLM_API_KEY`,
and `LLM_MODEL`.

## D11. Deploy free-tier limits (verified Dec 2026)
- **Neon Free (PostgreSQL)**: 100 CU-hours/month, 1 GB storage per project (20 GB account-wide),
  5 GB egress/month, scales to zero after 5 minutes of inactivity.
- **Render Free Web Service (API)**: 512 MB RAM, 0.1 CPU, 750 free instance hours/month per
  workspace, ephemeral disk, spins down after 15 minutes idle (~60 s cold start). Note: Render's
  free Postgres expires after 30 days, which is why Neon is used for the database.
- **Vercel Hobby (Web)**: 100 GB Fast Data Transfer, 10 GB Fast Origin Transfer, 1M invocations,
  Fluid Compute max duration up to 300 s. Proxy API routes set `export const maxDuration = 60;`
  to tolerate Render free-tier cold starts cleanly.

## D12. Vercel Services single-project deploy with private backend binding
Both services deploy together on Vercel project `fin-agent` via [`vercel.json`](../vercel.json)
using **Vercel Services** (*Beta on all plans*):
- `frontend` (`apps/web`, Next.js) owns the public catch-all `/(.*)` and reaches `backend`
  privately via the `API_BASE_URL` service binding (injected automatically by Vercel).
- `backend` (`apps/api`, FastAPI Python runtime) exposes only `/health` publicly; all `/api/*`
  FastAPI endpoints are **unreachable from the public internet** and only accessible through
  Next.js's authenticated proxy routes (owner session cookie + `X-API-Key` header).
- `apps/api/scripts/vercel_build.py` runs Alembic migrations + idempotent seed during build when a
  non-local `DATABASE_URL` (e.g. Neon Postgres via Vercel Marketplace) is present.
- `render.yaml` remains in the repository as an alternative Docker backend deployment target.

## D13. Hardened security (durable rate limits, revocable DB sessions, optional TOTP 2FA, strict CSP)
- **Durable multi-instance rate limiting (`rate_limit_hits` table, migration `0002`)**: replaced
  in-memory per-process limiters with PostgreSQL-backed sliding windows keyed by SHA-256 hash of
  the client IP (raw IPs are never stored). Enforced consistently across serverless instances for
  chat (`10/min`), general endpoints (`60/min`), login (`5/min`), and brute-force login lockout
  (`10` failed attempts per `15 min`, cleared on successful login).
- **Revocable server-side sessions (`sessions` table, migration `0002`)**: replaced stateless HMAC
  cookies with opaque 256-bit random tokens (`secrets.token_urlsafe(32)`) stored exclusively as
  SHA-256 digests in PostgreSQL with an **8-hour TTL** (`SESSION_TTL_HOURS=8`). Single-session
  logout revokes immediately server-side; **"Sign out all"** revokes every active session across
  all browsers/devices.
- **Optional RFC 6238 TOTP 2FA (`TOTP_SECRET`)**: pure-stdlib HMAC-SHA1 TOTP verification with ±1
  step clock-skew tolerance and constant-time comparison. When `TOTP_SECRET` is configured, the
  login screen automatically displays the 6-digit authenticator code field.
- **Strict CSP & browser security headers (`apps/web/next.config.ts`)**: `Content-Security-Policy`
  (`default-src 'self'`, `object-src 'none'`, `frame-ancestors 'none'`, `base-uri 'self'`,
  `form-action 'self'`, `upgrade-insecure-requests` in production), `Strict-Transport-Security`
  (2 years, `includeSubDomains; preload`), `X-Frame-Options: DENY`, `X-Content-Type-Options:
  nosniff`, `Referrer-Policy: no-referrer`, and restrictive `Permissions-Policy`.
