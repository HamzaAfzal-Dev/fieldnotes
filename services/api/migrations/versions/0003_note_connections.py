"""Authored note connections with scoped references and retry-safe removal.

Additive tables only; accepted note content and organization remain unchanged.
"""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"


def upgrade() -> None:
    op.create_table(
        "note_links",
        sa.Column("workspace_id", sa.String(), sa.ForeignKey("workspaces.id"), primary_key=True),
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("from_note_id", sa.String(), nullable=False),
        sa.Column("to_note_id", sa.String(), nullable=False),
        sa.Column("relation_type", sa.String(), nullable=False),
        sa.Column("explanation", sa.String(2000), nullable=False),
        sa.Column("origin", sa.String(), nullable=False, server_default="authored"),
        sa.Column("created_by", sa.String(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True)),
        sa.ForeignKeyConstraint(
            ["workspace_id", "from_note_id"], ["notes.workspace_id", "notes.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id", "to_note_id"], ["notes.workspace_id", "notes.id"], ondelete="CASCADE"
        ),
        sa.CheckConstraint("from_note_id <> to_note_id", name="ck_note_link_distinct"),
        sa.CheckConstraint(
            "relation_type IN ('supports', 'contrasts', 'extends', 'related')",
            name="ck_note_link_relation",
        ),
        sa.CheckConstraint("origin = 'authored'", name="ck_note_link_origin"),
    )
    op.create_index(
        "uq_note_link_active",
        "note_links",
        ["workspace_id", "from_note_id", "to_note_id", "relation_type"],
        unique=True,
        postgresql_where=sa.text("deleted_at IS NULL"),
    )
    op.create_index("ix_note_link_incoming", "note_links", ["workspace_id", "to_note_id", "id"])
    op.create_table(
        "note_link_creates",
        sa.Column("workspace_id", sa.String(), primary_key=True),
        sa.Column("actor_id", sa.String(), sa.ForeignKey("users.id"), primary_key=True),
        sa.Column("key", sa.String(100), primary_key=True),
        sa.Column("payload_hash", sa.String(64), nullable=False),
        sa.Column("link_id", sa.String(), nullable=False),
        sa.ForeignKeyConstraint(
            ["workspace_id", "link_id"],
            ["note_links.workspace_id", "note_links.id"],
            ondelete="CASCADE",
        ),
    )
    op.execute(
        "GRANT SELECT, INSERT, UPDATE, DELETE ON note_links, note_link_creates TO fieldnotes"
    )


def downgrade() -> None:
    op.drop_table("note_link_creates")
    op.drop_table("note_links")
