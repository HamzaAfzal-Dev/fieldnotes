"""PDF source kind and immutable page/provenance metadata on reader generations."""

from alembic import op

revision = "0007"
down_revision = "0006"


def upgrade() -> None:
    op.execute("""
      ALTER TABLE sources DROP CONSTRAINT ck_source_kind;
      ALTER TABLE sources ADD CONSTRAINT ck_source_kind CHECK (kind IN ('text', 'markdown', 'pdf'));
      ALTER TABLE source_generations ADD COLUMN page_map jsonb NOT NULL DEFAULT '[]'::jsonb;
      ALTER TABLE source_generations ADD COLUMN extraction_warnings
        jsonb NOT NULL DEFAULT '[]'::jsonb;
      ALTER TABLE source_generations ADD CONSTRAINT ck_source_page_map CHECK
        (jsonb_typeof(page_map) = 'array' AND jsonb_array_length(page_map) <= 200);
      ALTER TABLE source_generations ADD CONSTRAINT ck_source_extraction_warnings CHECK
        (jsonb_typeof(extraction_warnings) = 'array');
    """)


def downgrade() -> None:
    raise RuntimeError("PDF evidence metadata must be preserved; use a forward migration.")
