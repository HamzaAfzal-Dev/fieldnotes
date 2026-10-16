from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import (
    CheckConstraint,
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
from sqlalchemy.dialects.postgresql import JSONB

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
    Column("current_revision_id", String),
    Column(
        "metadata_revision", String, nullable=False, server_default=text("gen_random_uuid()::text")
    ),
    Column("revision_number", Integer, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    Column("deleted_at", DateTime(timezone=True)),
    CheckConstraint(
        "(deleted_at IS NULL AND current_revision_id IS NOT NULL) OR "
        "(deleted_at IS NOT NULL AND current_revision_id IS NULL AND title = '')",
        name="ck_note_lifecycle",
    ),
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


note_links = Table(
    "note_links",
    metadata,
    Column("workspace_id", ForeignKey("workspaces.id"), primary_key=True),
    Column("id", String, primary_key=True),
    Column("from_note_id", String, nullable=False),
    Column("to_note_id", String, nullable=False),
    Column("relation_type", String, nullable=False),
    Column("explanation", String(2000), nullable=False),
    Column("origin", String, nullable=False, server_default="authored"),
    Column("created_by", ForeignKey("users.id"), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("deleted_at", DateTime(timezone=True)),
    ForeignKeyConstraint(
        ["workspace_id", "from_note_id"], ["notes.workspace_id", "notes.id"], ondelete="CASCADE"
    ),
    ForeignKeyConstraint(
        ["workspace_id", "to_note_id"], ["notes.workspace_id", "notes.id"], ondelete="CASCADE"
    ),
    CheckConstraint("from_note_id <> to_note_id", name="ck_note_link_distinct"),
    CheckConstraint(
        "relation_type IN ('supports', 'contrasts', 'extends', 'related')",
        name="ck_note_link_relation",
    ),
    CheckConstraint("origin = 'authored'", name="ck_note_link_origin"),
)
Index(
    "uq_note_link_active",
    note_links.c.workspace_id,
    note_links.c.from_note_id,
    note_links.c.to_note_id,
    note_links.c.relation_type,
    unique=True,
    postgresql_where=note_links.c.deleted_at.is_(None),
)
Index("ix_note_link_incoming", note_links.c.workspace_id, note_links.c.to_note_id, note_links.c.id)
note_link_creates = Table(
    "note_link_creates",
    metadata,
    Column("workspace_id", String, primary_key=True),
    Column("actor_id", ForeignKey("users.id"), primary_key=True),
    Column("key", String(100), primary_key=True),
    Column("payload_hash", String(64), nullable=False),
    Column("link_id", String, nullable=False),
    ForeignKeyConstraint(
        ["workspace_id", "link_id"],
        ["note_links.workspace_id", "note_links.id"],
        ondelete="CASCADE",
    ),
)


note_deletions = Table(
    "note_deletions",
    metadata,
    Column("workspace_id", String, primary_key=True),
    Column("id", String, primary_key=True),
    Column("note_id", String, nullable=False),
    Column("cutoff_revision_id", String, nullable=False),
    Column("requested_at", DateTime(timezone=True), nullable=False),
    Column("completed_at", DateTime(timezone=True)),
    ForeignKeyConstraint(["workspace_id", "note_id"], ["notes.workspace_id", "notes.id"]),
    UniqueConstraint("workspace_id", "note_id", name="uq_note_deletion"),
)

# OIDC's nonce and PKCE verifier remain server-side and are consumed atomically.
auth_states = Table(
    "auth_states",
    metadata,
    Column("key", String, primary_key=True),
    Column("data", Text, nullable=False),
    Column("expires_at", DateTime(timezone=True), nullable=False),
)
auth_throttles = Table(
    "auth_throttles",
    metadata,
    Column("key", String(64), primary_key=True),
    Column("attempts", Integer, nullable=False),
    Column("expires_at", DateTime(timezone=True), nullable=False),
)

sources = Table(
    "sources",
    metadata,
    Column("workspace_id", ForeignKey("workspaces.id"), primary_key=True),
    Column("id", String, primary_key=True),
    Column("title", String(300), nullable=False),
    Column("kind", String, nullable=False),
    Column("metadata_revision", String, nullable=False),
    Column("current_revision_id", String),
    Column("active_generation_id", String),
    Column("processing_state", String, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    Column("deleted_at", DateTime(timezone=True)),
    CheckConstraint("kind IN ('text', 'markdown', 'pdf')", name="ck_source_kind"),
    CheckConstraint(
        "processing_state IN ('queued', 'extracting', "
        "'readable_pending_index', 'failed', 'retry_wait', 'cancelled', "
        "'deleted')",
        name="ck_source_state",
    ),
    CheckConstraint(
        "(deleted_at IS NULL AND current_revision_id IS NOT NULL) OR "
        "(deleted_at IS NOT NULL AND current_revision_id IS NULL AND "
        "active_generation_id IS NULL AND title = '' AND processing_state "
        "= 'deleted')",
        name="ck_source_lifecycle",
    ),
    ForeignKeyConstraint(
        ["workspace_id", "id", "current_revision_id"],
        ["source_revisions.workspace_id", "source_revisions.source_id", "source_revisions.id"],
        name="fk_source_revision",
        deferrable=True,
        initially="DEFERRED",
        use_alter=True,
    ),
    ForeignKeyConstraint(
        ["workspace_id", "id", "active_generation_id"],
        [
            "source_generations.workspace_id",
            "source_generations.source_id",
            "source_generations.id",
        ],
        name="fk_source_generation",
        deferrable=True,
        initially="DEFERRED",
        use_alter=True,
    ),
)
source_revisions = Table(
    "source_revisions",
    metadata,
    Column("workspace_id", String, primary_key=True),
    Column("source_id", String, primary_key=True),
    Column("id", String, primary_key=True),
    Column("original_blob_id", String, nullable=False),
    Column("original_sha256", String(64), nullable=False),
    Column("byte_count", Integer, nullable=False),
    Column("filename", String(255), nullable=False),
    Column("media_type", String, nullable=False),
    Column("created_by", ForeignKey("users.id"), nullable=False),
    Column("captured_at", DateTime(timezone=True), nullable=False),
    ForeignKeyConstraint(["workspace_id", "source_id"], ["sources.workspace_id", "sources.id"]),
    UniqueConstraint("workspace_id", "original_blob_id", name="uq_source_original"),
    CheckConstraint("byte_count > 0 AND byte_count <= 26214400", name="ck_source_bytes"),
)
source_generations = Table(
    "source_generations",
    metadata,
    Column("workspace_id", String, primary_key=True),
    Column("source_id", String, primary_key=True),
    Column("id", String, primary_key=True),
    Column("revision_id", String, nullable=False),
    Column("pipeline_version", String, nullable=False),
    Column("normalization_version", String, nullable=False),
    Column("canonical_text", Text, nullable=False),
    Column("canonical_sha256", String(64), nullable=False),
    Column("canonical_length", Integer, nullable=False),
    Column("page_map", JSONB, nullable=False, server_default=text("'[]'::jsonb")),
    Column("extraction_warnings", JSONB, nullable=False, server_default=text("'[]'::jsonb")),
    CheckConstraint(
        "jsonb_typeof(page_map) = 'array' AND jsonb_array_length(page_map) <= 200",
        name="ck_source_page_map",
    ),
    CheckConstraint(
        "jsonb_typeof(extraction_warnings) = 'array'", name="ck_source_extraction_warnings"
    ),
    Column("published_at", DateTime(timezone=True), nullable=False),
    ForeignKeyConstraint(
        ["workspace_id", "source_id", "revision_id"],
        ["source_revisions.workspace_id", "source_revisions.source_id", "source_revisions.id"],
    ),
    UniqueConstraint(
        "workspace_id", "source_id", "revision_id", "pipeline_version", name="uq_source_generation"
    ),
    CheckConstraint(
        "canonical_length = char_length(canonical_text) AND canonical_length <= 2000000",
        name="ck_canonical_length",
    ),
)
source_jobs = Table(
    "source_jobs",
    metadata,
    Column("workspace_id", String, primary_key=True),
    Column("id", String, primary_key=True),
    Column("source_id", String, nullable=False),
    Column("revision_id", String),
    Column("cutoff_revision_id", String, nullable=False),
    Column("actor_id", ForeignKey("users.id"), nullable=False),
    Column("kind", String, nullable=False),
    Column("status", String, nullable=False),
    Column("attempt_count", Integer, nullable=False, server_default="0"),
    Column("lease_token", String),
    Column("lease_expires_at", DateTime(timezone=True)),
    Column("next_attempt_at", DateTime(timezone=True), nullable=False),
    Column("error_code", String),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("completed_at", DateTime(timezone=True)),
    ForeignKeyConstraint(["workspace_id", "source_id"], ["sources.workspace_id", "sources.id"]),
    ForeignKeyConstraint(
        ["workspace_id", "source_id", "revision_id"],
        ["source_revisions.workspace_id", "source_revisions.source_id", "source_revisions.id"],
    ),
    UniqueConstraint("workspace_id", "source_id", "kind", name="uq_source_job"),
    CheckConstraint("kind IN ('ingest', 'cleanup')", name="ck_source_job_kind"),
    CheckConstraint(
        "status IN ('queued', 'running', 'retry_wait', 'succeeded', 'failed', 'cancelled')",
        name="ck_source_job_status",
    ),
    CheckConstraint(
        "(status = 'running' AND lease_token IS NOT NULL AND "
        "lease_expires_at IS NOT NULL) OR (status <> 'running' AND "
        "lease_token IS NULL AND lease_expires_at IS NULL)",
        name="ck_source_job_lease",
    ),
)
Index(
    "ix_source_job_pending",
    source_jobs.c.next_attempt_at,
    source_jobs.c.id,
    postgresql_where=source_jobs.c.status.in_(["queued", "running", "retry_wait"]),
)
source_imports = Table(
    "source_imports",
    metadata,
    Column("workspace_id", String, primary_key=True),
    Column("actor_id", ForeignKey("users.id"), primary_key=True),
    Column("key", String(100), primary_key=True),
    Column("payload_hash", String(64), nullable=False),
    Column("source_id", String, nullable=False),
    ForeignKeyConstraint(["workspace_id", "source_id"], ["sources.workspace_id", "sources.id"]),
)
