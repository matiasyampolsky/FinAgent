# Progress

Status legend: `[x]` done and verified, `[ ]` pending, `[~]` partially done (see note).

## Plan (brief)

| Milestone | Scope | Acceptance check |
|---|---|---|
| H1 Base | Repo skeleton, config, SQLAlchemy models, Alembic migration, deterministic seed, `/health`, Dockerfiles, `docker-compose.yml`, Makefile | `docker compose up` → migrations + seed run, `curl /health` returns `ok` |
| H2 Tools | 8 Pydantic tools in one registry, services layer, unit + integration tests, MCP stdio server + test | `make test` green, MCP test lists 8 tools and calls one |
| H3 Agent & API | `LLMClient` (OpenAI-compatible + FakeLLM), own tool loop, memory, `agent_runs`, `/api/chat`, `/api/conversations/{id}`, `/api/summary`, errors, rate limits, CORS, JSON logs, auth | 6 spec questions answered correctly with a real LLM (script output saved) |
| H4 Web | Next.js single screen: login, chat, suggestions, tool panel, summary sidebar, states, a11y | Manual browser run with screenshots + Playwright E2E |
| H5 Evals | 40 cases, independent expected values, `make eval`, `evals/report.md` | Report generated from a real run, ≥ 90 % target |
| H6 Quality | Coverage ≥ 80 %, GitHub Actions (lint, types, tests, build, Docker boot), README | CI green on GitHub |
| H7 Deploy | Neon + Render + Vercel | Public URL tested end to end |

## H1 Base
- [x] Monorepo skeleton, `AGENTS.md`, `docs/SPEC.md`, `docs/DECISIONS.md`, `.env.example`, `.gitignore`
- [x] Config (pydantic-settings), DB engine/session
- [x] Models + Alembic initial migration (indexes, CHECK constraints)
- [x] Deterministic idempotent seed (2000–3000 tx, 6 documented anomalies; 2,206 rows, fingerprint `7543d134...`)
- [x] `/health` with DB check
- [x] Dockerfiles + `docker-compose.yml` (db, migrate+seed, api, web) — note: `apps/web/Dockerfile` added in H4
- [x] Makefile targets
- [x] Verified locally against PostgreSQL 18.7 (`localhost:5433`): ruff, mypy, pytest (9 passed, 93% cov), seed idempotency x2, `/health` 200 OK
- [x] Verified with `docker compose up` (passed in GitHub Actions CI job `Docker Compose boot check` on run `52128831141`)

## H2 Tools
- [x] Services + 8 tools with Pydantic I/O and limits (`app/services/finance.py`, `app/tools/schemas.py`)
- [x] Tool registry shared by agent and MCP (`app/tools/registry.py`)
- [x] Unit tests incl. edge cases (empty range, month end, leap year, invalid category, limits, ±5% & gap)
- [x] Integration tests against seeded Postgres (exact 6 anomalies, 5 active + 1 ended subs, raw SQL match)
- [x] MCP stdio server + test (list 8 tools, call `list_categories`, `get_spending_total`, and error path)
- Verified: ruff, mypy, pytest --cov (24 passed, 90.44% coverage)

## H3 Agent & API
- [x] `LLMClient` OpenAI-compatible + `FakeLLM` (`app/llm/`) — incl. `extra_content` (`thought_signature`) round-trip & 429 `Retry-After` handling
- [x] Agent loop (6 iterations, 30 s timeout, 2 retries w/ backoff), memory (10 msgs), `agent_runs` (`app/agent/`)
- [x] Routes: chat, conversations, summary, health; error envelope (`app/routes/`)
- [x] Rate limit per IP, global daily cap, CORS, JSON logs + request id, API key auth (`app/security.py`)
- [x] Loop tests with FakeLLM, API tests (`tests/test_agent.py`, `tests/test_api.py`)
- [x] 6 spec questions verified with real LLM (`gemini-2.5-flash` via Gemini OpenAI-compat endpoint; exact match on all 6 incl. follow-up, comparison, top 5, active/ended subs, 2026 anomalies)

## H4 Web
- [x] Next.js app (login, chat, suggestions, New chat, tool panel, summary + chart, `apps/web/`)
- [x] Loading / empty / error / retry states, a11y, `"Demo with synthetic data"` banner, server-side proxy
- [x] Vitest unit tests (11 passed), ESLint, `tsc --noEmit`, standalone build, Playwright E2E (1 passed vs live API + Postgres)
- [x] Manual browser verification with screenshots (desktop `1280x800` + mobile `390x844`; 0 console errors, 0 failed requests, no horizontal overflow; verified live Dec 2026 `16,384.10 ILS` and Nov 2026 `19,041.70 ILS` summaries)

## H5 Evals
- [x] 40 cases (20/8/5/4/3) in `apps/api/evals/questions.jsonl`
- [x] Independent expected values (`apps/api/evals/expected.py`, raw SQL only) + scorer/runner (`apps/api/evals/run_eval.py`) + unit tests (44 total API tests, 92.98% cov)
- [x] `make eval` + `evals/report.md` from real run (`gemini-2.5-flash`, 2026-12-27: **40/40 (100.0%)**, p50=3850 ms, p95=9247 ms, 191,514 in / 6,829 out tokens, `$0.074524 USD`)

## H6 Quality
- [x] Backend coverage ≥ 80 % (92.98%)
- [x] GitHub Actions workflow created (`.github/workflows/ci.yml`: api, web, e2e, docker)
- [x] GitHub Actions green on remote (`https://github.com/matiasyampolsky/FinAgent/actions/runs/52128831141`: `api`, `web`, `e2e`, `docker` all `success`)
- [x] README (EN) with problem, Mermaid architecture, security, MCP setup, quickstart, decisions, evals, limitations

## H7 Deploy
- [x] Neon Postgres provisioned in Vercel Marketplace (`iad1`), migrated (`0001`) + seeded (`2,206` rows, fingerprint `7543d134...`) automatically via `apps/api/scripts/vercel_build.py`
- [x] API (private FastAPI service via `API_BASE_URL` binding) + Web (Next.js) deployed together via Vercel Services (`dpl_HnwehUGEtUEh5XMXGmZQEayhtkHd`, `READY`)
- [x] Public URL `https://fin-agent-kohl.vercel.app` tested end to end (10/10 checks passed: `/health` 200 ok, unauth protection, cookie flags `HttpOnly`/`Secure`/`SameSite=Lax`, Dec 2026 summary, real Gemini chat + follow-up memory, conversation persistence, logout)
- [x] Security hardening pass (migration `0002`: durable Postgres rate limits + brute-force lockout, revocable DB sessions + "Sign out all", optional RFC 6238 TOTP 2FA, strict CSP/HSTS/Permissions-Policy headers, safe GFM Markdown rendering) & portfolio-grade `README.md`
