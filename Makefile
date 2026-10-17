.PHONY: setup infra migrate seed dev api web check format format-check lint typecheck test test-db e2e build worker worker-once worker-check sweep-blobs parser-build docs-check migration-check eval-retrieval
setup:
	bun install --frozen-lockfile
	uv sync --project services/api --locked
	$(MAKE) infra parser-build migrate seed
infra:
	docker compose -f infra/compose.yml up -d --wait
parser-build:
	uv run --project services/api python -m fieldnotes.ingestion.build_parser
migrate:
	cd services/api && uv run alembic upgrade head
seed:
	uv run --project services/api python -m fieldnotes.seed
dev:
	bun scripts/dev.mjs
api:
	uv run --project services/api uvicorn fieldnotes.api.main:app --host 127.0.0.1 --port 8000 --no-access-log --no-proxy-headers
web:
	bun run dev
format:
	bun run format
	cd services/api && uv run ruff format fieldnotes migrations tests
format-check:
	bun run format:check
	cd services/api && uv run ruff format --check fieldnotes migrations tests
lint:
	cd services/api && uv run ruff check fieldnotes migrations tests
typecheck:
	bun run check
	cd services/api && uv run mypy fieldnotes
check: format-check lint typecheck test eval-retrieval docs-check migration-check build
test-db:
	sh scripts/test-database.sh
test: test-db
	uv run --project services/api pytest services/api/tests

e2e:
	sh scripts/e2e.sh
build:
	bun run build
worker:
	uv run --project services/api python -m fieldnotes.worker.main
worker-once:
	uv run --project services/api python -m fieldnotes.worker.main --once
worker-check:
	uv run --project services/api python -m fieldnotes.worker.main --check
sweep-blobs:
	uv run --project services/api python -m fieldnotes.worker.main --sweep
docs-check:
	python3 scripts/validate_docs.py

migration-check:
	cd services/api && uv run alembic check

eval-retrieval:
	uv run --project services/api python -m fieldnotes.retrieval.evaluation_runner
