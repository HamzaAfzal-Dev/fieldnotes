"""Workspace-scoped note collections and tags; preserves all existing note revisions.

Adding metadata_revision backfills a fresh opaque value per existing note. This initial
small-database migration takes an ALTER TABLE lock; use a staged backfill at larger scale.
"""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"


def upgrade() -> None:
    op.add_column(
        "notes",
        sa.Column(
            "metadata_revision",
            sa.String(),
            nullable=False,
            server_default=sa.text("gen_random_uuid()::text"),
        ),
    )
    for table, singular in [("collections", "collection"), ("tags", "tag")]:
        op.create_table(
            table,
            sa.Column(
                "workspace_id", sa.String(), sa.ForeignKey("workspaces.id"), primary_key=True
            ),
            sa.Column("id", sa.String(), primary_key=True),
            sa.Column("name", sa.String(80), nullable=False),
            sa.Column("normalized_name", sa.String(500), nullable=False),
            sa.Column("revision_id", sa.String(), nullable=False),
            sa.UniqueConstraint("workspace_id", "normalized_name", name=f"uq_{singular}_name"),
        )
        op.create_table(
            f"note_{table}",
            sa.Column("workspace_id", sa.String(), primary_key=True),
            sa.Column("note_id", sa.String(), primary_key=True),
            sa.Column(f"{singular}_id", sa.String(), primary_key=True),
            sa.ForeignKeyConstraint(
                ["workspace_id", "note_id"], ["notes.workspace_id", "notes.id"], ondelete="CASCADE"
            ),
            sa.ForeignKeyConstraint(
                ["workspace_id", f"{singular}_id"],
                [f"{table}.workspace_id", f"{table}.id"],
                ondelete="CASCADE",
            ),
        )
        op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {table}, note_{table} TO fieldnotes")


def downgrade() -> None:
    for table in ["tags", "collections"]:
        op.drop_table(f"note_{table}")
        op.drop_table(table)
    op.drop_column("notes", "metadata_revision")
