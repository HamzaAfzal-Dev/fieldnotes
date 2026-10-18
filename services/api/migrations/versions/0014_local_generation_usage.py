"""Separate real local token accounting from deterministic test bytes."""

from alembic import op

revision = "0014"
down_revision = "0013"


def upgrade() -> None:
    op.execute("""
      ALTER TABLE answer_runs ADD COLUMN model_name varchar;
      ALTER TABLE answer_runs ADD COLUMN model_digest varchar(64);
      ALTER TABLE answer_runs ADD COLUMN usage_unit varchar NOT NULL DEFAULT 'test_bytes';
      ALTER TABLE answer_runs ADD COLUMN input_tokens integer;
      ALTER TABLE answer_runs ADD COLUMN output_tokens integer;
    """)


def downgrade() -> None:
    raise RuntimeError("Use a forward migration to preserve recorded accounting units.")
