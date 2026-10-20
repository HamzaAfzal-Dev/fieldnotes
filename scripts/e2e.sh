#!/bin/sh
set -eu
sh scripts/test-database.sh
uv run --project services/api python services/api/tests/reset_e2e.py
FIELDNOTES_DATABASE_URL=postgresql+psycopg://fieldnotes:local-app-only@127.0.0.1:55432/fieldnotes_test uv run --project services/api python -m fieldnotes.seed
uv run --project services/api python services/api/tests/seed_identity.py
uv run --project services/api python services/api/tests/seed_password.py
bunx playwright test "$@"
