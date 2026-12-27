# FinAgent task runner. Recipes are kept shell-agnostic (work with sh and Windows cmd).
API := apps/api
WEB := apps/web

.PHONY: setup setup-api setup-web dev seed test test-api test-web lint lint-api lint-web format eval e2e up down

setup: setup-api setup-web ## Install everything and create .env

setup-api:
	cd $(API) && uv sync --locked
	cd $(API) && uv run python scripts/init_env.py

setup-web:
	cd $(WEB) && npm ci
	cd $(WEB) && npx playwright install chromium

dev: ## Migrate + seed, then run API (:8000) and web (:3000)
	cd $(API) && uv run python -m scripts.dev

seed: ## Run migrations and the idempotent seed
	cd $(API) && uv run python -m scripts.seed

test: test-api test-web

test-api:
	cd $(API) && uv run pytest --cov --cov-report=term --cov-fail-under=80

test-web:
	cd $(WEB) && npm test

lint: lint-api lint-web

lint-api:
	cd $(API) && uv run ruff check .
	cd $(API) && uv run ruff format --check .
	cd $(API) && uv run mypy

lint-web:
	cd $(WEB) && npm run lint
	cd $(WEB) && npm run typecheck

format:
	cd $(API) && uv run ruff format . && uv run ruff check --fix .

eval: ## Run the real agent over the eval set and write evals/report.md
	cd $(API) && uv run python -m evals.run_eval

e2e: ## Playwright E2E (starts API + web itself)
	cd $(WEB) && npm run e2e

up:
	docker compose up --build -d

down:
	docker compose down
