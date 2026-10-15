import os

from alembic import context
from sqlalchemy import create_engine

from fieldnotes.persistence.schema import metadata

url = os.environ.get(
    "FIELDNOTES_MIGRATION_URL",
    "postgresql+psycopg://postgres:local-migration-only@127.0.0.1:55432/fieldnotes",
)
engine = create_engine(url)
with engine.connect() as connection:
    context.configure(connection=connection, target_metadata=metadata)
    with context.begin_transaction():
        context.run_migrations()
