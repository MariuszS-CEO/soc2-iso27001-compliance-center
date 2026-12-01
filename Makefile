# Developer shortcuts. Run `make help` for the list.
PY ?= python3
VENV := api/.venv
BIN := $(VENV)/bin

.PHONY: help install lint test test-pg web dev-api dev-web demo up down sample openapi tf-check

help:  ## Show targets
	@grep -E '^[a-z-]+:.*##' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  %-10s %s\n", $$1, $$2}'

install:  ## Create the API virtualenv and install web dependencies
	$(PY) -m venv $(VENV) && $(BIN)/pip install -e "./api[dev]"
	cd web && npm ci

lint:  ## Ruff + mypy + TypeScript
	cd api && .venv/bin/ruff check . && .venv/bin/ruff format --check . && .venv/bin/mypy
	cd web && npm run typecheck

test:  ## API tests on SQLite
	cd api && .venv/bin/pytest

test-pg:  ## API tests on PostgreSQL (CC_TEST_DATABASE_URL must point at a throwaway database)
	cd api && CC_TEST_DATABASE_URL=$${CC_TEST_DATABASE_URL:?set CC_TEST_DATABASE_URL} .venv/bin/pytest

demo:  ## Local SQLite database with the fictional sample tenant
	cd api && CC_DATABASE_URL=sqlite:///./compliance_center.db .venv/bin/compliance-center migrate
	cd api && CC_DATABASE_URL=sqlite:///./compliance_center.db .venv/bin/compliance-center load-sample

dev-api:  ## API with auto-reload on :8000 (SQLite)
	cd api && CC_DATABASE_URL=sqlite:///./compliance_center.db .venv/bin/uvicorn app.main:app --reload

dev-web:  ## Vite dev server on :5173 (proxies /api to :8000)
	cd web && npm run dev

up:  ## Full stack in Docker (needs .env)
	docker compose up --build -d

down:  ## Stop the Docker stack
	docker compose down

sample:  ## Load the sample tenant into the Docker stack
	docker compose run --rm api compliance-center load-sample

openapi:  ## Refresh docs/openapi.json
	cd api && .venv/bin/compliance-center openapi --output ../docs/openapi.json

tf-check:  ## Terraform fmt + validate (no backend)
	cd infra/terraform && terraform fmt -check -recursive && terraform init -backend=false -input=false && terraform validate
