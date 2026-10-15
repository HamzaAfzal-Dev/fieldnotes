#!/bin/sh
set -eu
# Dedicated local/CI test database; never reset the development database.
if ! docker compose -f infra/compose.yml exec -T db psql -U postgres -tAc "SELECT 1 FROM pg_database WHERE datname='fieldnotes_test'" | rg -q 1; then
  docker compose -f infra/compose.yml exec -T db createdb -U postgres fieldnotes_test
fi
docker compose -f infra/compose.yml exec -T db psql -U postgres -d fieldnotes_test -c 'CREATE EXTENSION IF NOT EXISTS vector;'
cd services/api
FIELDNOTES_MIGRATION_URL=postgresql+psycopg://postgres:local-migration-only@127.0.0.1:55432/fieldnotes_test uv run alembic upgrade head
