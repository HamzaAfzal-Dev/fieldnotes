from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import (
    Column,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    UniqueConstraint,
    text,
)

metadata = MetaData()


def now() -> datetime:
    return datetime.now(UTC)


def uid() -> str:
    return str(uuid4())


users = Table(
    "users",
    metadata,
    Column("id", String, primary_key=True),
    Column("issuer", String, nullable=False),
    Column("subject", String, nullable=False),
    Column("display_name", String, nullable=False),
    UniqueConstraint("issuer", "subject"),
)
workspaces = Table(
    "workspaces",
    metadata,
    Column("id", String, primary_key=True),
    Column("owner_user_id", ForeignKey("users.id"), nullable=False),
    Column("name", String, nullable=False),
)
memberships = Table(
    "memberships",
    metadata,
    Column("workspace_id", ForeignKey("workspaces.id"), primary_key=True),
    Column("user_id", ForeignKey("users.id"), primary_key=True),
    Column("status", String, nullable=False, server_default="active"),
)
sessions = Table(
    "sessions",
    metadata,
    Column("id", String, primary_key=True),
    Column("user_id", ForeignKey("users.id"), nullable=False),
    Column("expires_at", DateTime(timezone=True), nullable=False),
)
notes = Table(
    "notes",
    metadata,
    Column("workspace_id", ForeignKey("workspaces.id"), primary_key=True),
    Column("id", String, primary_key=True),
    Column("title", String(300), nullable=False),
    Column("current_revision_id", String, nullable=False),
    Column(
        "metadata_revision", String, nullable=False, server_default=text("gen_random_uuid()::text")
    ),
    Column("revision_number", Integer, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    # The deferred cycle constrains the pointer to this note, not an arbitrary revision.
    ForeignKeyConstraint(
        ["workspace_id", "id", "current_revision_id"],
        ["note_revisions.workspace_id", "note_revisions.note_id", "note_revisions.id"],
        name="fk_note_current_revision",
        deferrable=True,
        initially="DEFERRED",
        use_alter=True,
    ),
)
revisions = Table(
    "note_revisions",
    metadata,
    Column("workspace_id", String, primary_key=True),
    Column("note_id", String, primary_key=True),
    Column("id", String, primary_key=True),
    Column("revision_number", Integer, nullable=False),
    Column("title", String(300), nullable=False),
    Column("markdown_body", Text, nullable=False),
    Column("body_sha256", String(64), nullable=False),
    Column("created_by", ForeignKey("users.id"), nullable=False),
    Column("origin", String, nullable=False, server_default="authored"),
    Column("created_at", DateTime(timezone=True), nullable=False),
    ForeignKeyConstraint(["workspace_id", "note_id"], ["notes.workspace_id", "notes.id"]),
    UniqueConstraint("workspace_id", "note_id", "revision_number"),
)
creates = Table(
    "note_creates",
    metadata,
    Column("workspace_id", ForeignKey("workspaces.id"), primary_key=True),
    Column("actor_id", ForeignKey("users.id"), primary_key=True),
    Column("key", String(100), primary_key=True),
    Column("payload_hash", String(64), nullable=False),
    Column("note_id", String, nullable=False),
    ForeignKeyConstraint(["workspace_id", "note_id"], ["notes.workspace_id", "notes.id"]),
)

Index("notes_workspace_updated", notes.c.workspace_id, notes.c.updated_at.desc(), notes.c.id)


collections = Table(
    "collections",
    metadata,
    Column("workspace_id", ForeignKey("workspaces.id"), primary_key=True),
    Column("id", String, primary_key=True),
    Column("name", String(80), nullable=False),
    Column("normalized_name", String(500), nullable=False),
    Column("revision_id", String, nullable=False),
    UniqueConstraint("workspace_id", "normalized_name", name="uq_collection_name"),
)
tags = Table(
    "tags",
    metadata,
    Column("workspace_id", ForeignKey("workspaces.id"), primary_key=True),
    Column("id", String, primary_key=True),
    Column("name", String(80), nullable=False),
    Column("normalized_name", String(500), nullable=False),
    Column("revision_id", String, nullable=False),
    UniqueConstraint("workspace_id", "normalized_name", name="uq_tag_name"),
)
note_collections = Table(
    "note_collections",
    metadata,
    Column("workspace_id", String, primary_key=True),
    Column("note_id", String, primary_key=True),
    Column("collection_id", String, primary_key=True),
    ForeignKeyConstraint(
        ["workspace_id", "note_id"], ["notes.workspace_id", "notes.id"], ondelete="CASCADE"
    ),
    ForeignKeyConstraint(
        ["workspace_id", "collection_id"],
        ["collections.workspace_id", "collections.id"],
        ondelete="CASCADE",
    ),
)
note_tags = Table(
    "note_tags",
    metadata,
    Column("workspace_id", String, primary_key=True),
    Column("note_id", String, primary_key=True),
    Column("tag_id", String, primary_key=True),
    ForeignKeyConstraint(
        ["workspace_id", "note_id"], ["notes.workspace_id", "notes.id"], ondelete="CASCADE"
    ),
    ForeignKeyConstraint(
        ["workspace_id", "tag_id"], ["tags.workspace_id", "tags.id"], ondelete="CASCADE"
    ),
)
