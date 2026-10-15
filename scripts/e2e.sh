#!/bin/sh
set -eu
sh scripts/test-database.sh
FIELDNOTES_DATABASE_URL=postgresql+psycopg://fieldnotes:local-app-only@127.0.0.1:55432/fieldnotes_test uv run --project services/api python -m fieldnotes.seed
bunx playwright test
