from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    Computed,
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
    func,
    literal_column,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR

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
    Column("ai_enabled", Boolean, nullable=False, server_default="true"),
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
    Column("authenticated_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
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
    Column("current_job_id", String),
    Column("processing_state", String, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    Column("deleted_at", DateTime(timezone=True)),
    CheckConstraint("kind IN ('text', 'markdown', 'pdf')", name="ck_source_kind"),
    CheckConstraint(
        "processing_state IN ('queued', 'extracting', "
        "'readable_pending_index', 'ready', 'failed', 'retry_wait', 'cancelled', "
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
    UniqueConstraint("workspace_id", "source_id", "id", name="uq_source_job_identity"),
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
Index(
    "uq_source_cleanup_job",
    source_jobs.c.workspace_id,
    source_jobs.c.source_id,
    unique=True,
    postgresql_where=source_jobs.c.kind == "cleanup",
)
sources.append_constraint(
    ForeignKeyConstraint(
        ["workspace_id", "id", "current_job_id"],
        ["source_jobs.workspace_id", "source_jobs.source_id", "source_jobs.id"],
        name="fk_source_current_job",
        deferrable=True,
        initially="DEFERRED",
        use_alter=True,
    )
)
source_changes = Table(
    "source_changes",
    metadata,
    Column("workspace_id", String, primary_key=True),
    Column("actor_id", ForeignKey("users.id"), primary_key=True),
    Column("key", String(100), primary_key=True),
    Column("payload_hash", String(64), nullable=False),
    Column("source_id", String, nullable=False),
    ForeignKeyConstraint(["workspace_id", "source_id"], ["sources.workspace_id", "sources.id"]),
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


# Readiness manifests and exact ranges are immutable; revision/generation erasure
# cascades through this derived content under the existing narrow cleanup authority.
source_indexes = Table(
    "source_lexical_indexes",
    metadata,
    Column("workspace_id", String, primary_key=True),
    Column("source_id", String, primary_key=True),
    Column("generation_id", String, primary_key=True),
    Column("chunker_version", String, primary_key=True),
    Column("chunk_count", Integer, nullable=False),
    Column("published_at", DateTime(timezone=True), nullable=False),
    ForeignKeyConstraint(
        ["workspace_id", "source_id", "generation_id"],
        [
            "source_generations.workspace_id",
            "source_generations.source_id",
            "source_generations.id",
        ],
        ondelete="CASCADE",
    ),
    CheckConstraint("chunk_count >= 0", name="ck_source_index_count"),
)
note_indexes = Table(
    "note_lexical_indexes",
    metadata,
    Column("workspace_id", String, primary_key=True),
    Column("note_id", String, primary_key=True),
    Column("revision_id", String, primary_key=True),
    Column("chunker_version", String, primary_key=True),
    Column("chunk_count", Integer, nullable=False),
    Column("published_at", DateTime(timezone=True), nullable=False),
    ForeignKeyConstraint(
        ["workspace_id", "note_id", "revision_id"],
        ["note_revisions.workspace_id", "note_revisions.note_id", "note_revisions.id"],
        ondelete="CASCADE",
    ),
    CheckConstraint("chunk_count >= 0", name="ck_note_index_count"),
)


def lexical_chunks(kind: str) -> Table:
    parent_key = "source_id" if kind == "source" else "note_id"
    version_key = "generation_id" if kind == "source" else "revision_id"
    manifest = "source_lexical_indexes" if kind == "source" else "note_lexical_indexes"
    table = Table(
        kind + "_chunks",
        metadata,
        Column("workspace_id", String, primary_key=True),
        Column("id", String, primary_key=True),
        Column(parent_key, String, nullable=False),
        Column(version_key, String, nullable=False),
        Column("chunker_version", String, nullable=False),
        Column("ordinal", Integer, nullable=False),
        Column("start_char", Integer, nullable=False),
        Column("end_char", Integer, nullable=False),
        Column("text", Text, nullable=False),
        Column("text_sha256", String(64), nullable=False),
        Column("page_number", Integer),
        Column("heading", String(200)),
        Column("token_count_estimate", Integer, nullable=False),
        Column(
            "lexical_vector",
            TSVECTOR,
            Computed("to_tsvector('simple'::regconfig, text)", persisted=True),
        ),
        ForeignKeyConstraint(
            ["workspace_id", parent_key, version_key, "chunker_version"],
            [
                manifest + "." + col
                for col in ["workspace_id", parent_key, version_key, "chunker_version"]
            ],
            ondelete="CASCADE",
        ),
        UniqueConstraint(
            "workspace_id",
            parent_key,
            version_key,
            "chunker_version",
            "ordinal",
            name="uq_" + kind + "_chunk_ordinal",
        ),
        CheckConstraint(
            "start_char >= 0 AND end_char >= start_char AND "
            "end_char - start_char = char_length(text) AND char_length(text) <= 4000",
            name="ck_" + kind + "_chunk_range",
        ),
        CheckConstraint(
            "page_number IS NULL OR page_number BETWEEN 1 AND 200",
            name="ck_" + kind + "_chunk_page",
        ),
    )
    Index("ix_" + kind + "_chunk_lexical", table.c.lexical_vector, postgresql_using="gin")
    return table


source_chunks = lexical_chunks("source")
note_chunks = lexical_chunks("note")
search_snapshots = Table(
    "search_snapshots",
    metadata,
    Column("workspace_id", ForeignKey("workspaces.id"), primary_key=True),
    Column("id", String, primary_key=True),
    Column("actor_id", ForeignKey("users.id"), nullable=False),
    Column("fingerprint", String(64), nullable=False),
    Column("entries", JSONB, nullable=False),
    Column("truncated", Boolean, nullable=False),
    Column("effective_mode", String, nullable=False, server_default="keyword"),
    Column("degraded_reason", String),
    Column("embedding_profile_id", String(64)),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("expires_at", DateTime(timezone=True), nullable=False),
    CheckConstraint(
        "jsonb_typeof(entries) = 'array' AND jsonb_array_length(entries) <= 200",
        name="ck_search_snapshot_entries",
    ),
)
Index("ix_search_snapshot_expiry", search_snapshots.c.expires_at)

Index(
    "ix_source_title_lexical",
    func.to_tsvector(literal_column("'simple'::regconfig"), sources.c.title),
    _table=sources,
    postgresql_using="gin",
)
Index(
    "ix_note_title_lexical",
    func.to_tsvector(literal_column("'simple'::regconfig"), notes.c.title),
    _table=notes,
    postgresql_using="gin",
)

annotations = Table(
    "annotations",
    metadata,
    Column("workspace_id", String, primary_key=True),
    Column("id", String, primary_key=True),
    Column("source_id", String, nullable=False),
    Column("generation_id", String),
    Column("start_char", Integer),
    Column("end_char", Integer),
    Column("page_number", Integer),
    Column("exact_quote", Text, nullable=False),
    Column("prefix", Text, nullable=False),
    Column("suffix", Text, nullable=False),
    Column("commentary", Text, nullable=False),
    Column("note_id", String),
    Column("revision_id", String, nullable=False),
    Column("state", String, nullable=False),
    Column("created_by", ForeignKey("users.id"), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    ForeignKeyConstraint(["workspace_id", "source_id"], ["sources.workspace_id", "sources.id"]),
    ForeignKeyConstraint(
        ["workspace_id", "source_id", "generation_id"],
        [
            "source_generations.workspace_id",
            "source_generations.source_id",
            "source_generations.id",
        ],
    ),
    ForeignKeyConstraint(["workspace_id", "note_id"], ["notes.workspace_id", "notes.id"]),
    CheckConstraint("state IN ('active', 'removed', 'source_deleted')", name="ck_annotation_state"),
    CheckConstraint(
        "char_length(commentary) <= 5000 AND char_length(prefix) <= 80 "
        "AND char_length(suffix) <= 80",
        name="ck_annotation_bounds",
    ),
    CheckConstraint(
        "(state = 'active' AND generation_id IS NOT NULL AND start_char IS NOT NULL AND "
        "end_char IS NOT NULL AND start_char >= 0 AND end_char > start_char AND end_char - "
        "start_char = char_length(exact_quote) AND char_length(exact_quote) <= 4000) OR "
        "(state <> 'active' AND generation_id IS NULL AND start_char IS NULL AND end_char "
        "IS NULL AND page_number IS NULL AND exact_quote = '' AND prefix = '' AND suffix = "
        "'' AND commentary = '')",
        name="ck_annotation_content",
    ),
)
Index("ix_annotation_source", annotations.c.workspace_id, annotations.c.source_id, annotations.c.id)
Index("ix_annotation_note", annotations.c.workspace_id, annotations.c.note_id, annotations.c.id)
annotation_creates = Table(
    "annotation_creates",
    metadata,
    Column("workspace_id", String, primary_key=True),
    Column("actor_id", ForeignKey("users.id"), primary_key=True),
    Column("key", String(100), primary_key=True),
    Column("payload_hash", String(64), nullable=False),
    Column("annotation_id", String, nullable=False),
    ForeignKeyConstraint(
        ["workspace_id", "annotation_id"], ["annotations.workspace_id", "annotations.id"]
    ),
)

source_collections = Table(
    "source_collections",
    metadata,
    Column("workspace_id", String, primary_key=True),
    Column("source_id", String, primary_key=True),
    Column("collection_id", String, primary_key=True),
    ForeignKeyConstraint(
        ["workspace_id", "source_id"], ["sources.workspace_id", "sources.id"], ondelete="CASCADE"
    ),
    ForeignKeyConstraint(
        ["workspace_id", "collection_id"],
        ["collections.workspace_id", "collections.id"],
        ondelete="CASCADE",
    ),
)
source_tags = Table(
    "source_tags",
    metadata,
    Column("workspace_id", String, primary_key=True),
    Column("source_id", String, primary_key=True),
    Column("tag_id", String, primary_key=True),
    ForeignKeyConstraint(
        ["workspace_id", "source_id"], ["sources.workspace_id", "sources.id"], ondelete="CASCADE"
    ),
    ForeignKeyConstraint(
        ["workspace_id", "tag_id"], ["tags.workspace_id", "tags.id"], ondelete="CASCADE"
    ),
)
source_links = Table(
    "source_links",
    metadata,
    Column("workspace_id", ForeignKey("workspaces.id"), primary_key=True),
    Column("id", String, primary_key=True),
    Column("from_source_id", String),
    Column("from_note_id", String),
    Column("to_source_id", String),
    Column("to_note_id", String),
    Column("relation_type", String, nullable=False),
    Column("explanation", String(2000), nullable=False),
    Column("origin", String, nullable=False, server_default="authored"),
    Column("created_by", ForeignKey("users.id"), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("deleted_at", DateTime(timezone=True)),
    *[
        ForeignKeyConstraint(
            ["workspace_id", f"{side}_{kind}_id"], [f"{parent}.workspace_id", f"{parent}.id"]
        )
        for side in ["from", "to"]
        for kind, parent in [("source", "sources"), ("note", "notes")]
    ],
    CheckConstraint(
        "num_nonnulls(from_source_id, from_note_id) = 1 "
        "AND num_nonnulls(to_source_id, to_note_id) = 1 "
        "AND (from_source_id IS NOT NULL OR to_source_id IS NOT NULL)",
        name="ck_source_link_endpoints",
    ),
    CheckConstraint(
        "from_source_id IS NULL OR to_source_id IS NULL OR from_source_id <> to_source_id",
        name="ck_source_link_distinct",
    ),
    CheckConstraint(
        "relation_type IN ('supports', 'contrasts', 'extends', 'related')",
        name="ck_source_link_relation",
    ),
    CheckConstraint("origin = 'authored'", name="ck_source_link_origin"),
    CheckConstraint("deleted_at IS NULL OR explanation = ''", name="ck_source_link_removed"),
)
for combination in [("source", "source"), ("source", "note"), ("note", "source")]:
    left, right = combination
    Index(
        f"uq_source_link_{left}_{right}",
        source_links.c.workspace_id,
        source_links.c[f"from_{left}_id"],
        source_links.c[f"to_{right}_id"],
        source_links.c.relation_type,
        unique=True,
        postgresql_where=source_links.c.deleted_at.is_(None),
    )
source_link_creates = Table(
    "source_link_creates",
    metadata,
    Column("workspace_id", String, primary_key=True),
    Column("actor_id", ForeignKey("users.id"), primary_key=True),
    Column("key", String(100), primary_key=True),
    Column("payload_hash", String(64), nullable=False),
    Column("link_id", String, nullable=False),
    ForeignKeyConstraint(
        ["workspace_id", "link_id"], ["source_links.workspace_id", "source_links.id"]
    ),
)

# One fixed-dimensional local profile family; identity includes model asset hashes.
embedding_profiles = Table(
    "embedding_profiles",
    metadata,
    Column("id", String(64), primary_key=True),
    Column("descriptor", JSONB, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
)


def semantic_chunks(kind: str) -> Table:
    from pgvector.sqlalchemy import VECTOR

    return Table(
        kind + "_embeddings",
        metadata,
        Column("workspace_id", String, primary_key=True),
        Column("chunk_id", String, primary_key=True),
        Column("profile_id", ForeignKey("embedding_profiles.id"), primary_key=True),
        Column("input_sha256", String(64), nullable=False),
        Column("vector", VECTOR(384)),
        Column("attempts", Integer, nullable=False, server_default="0"),
        Column("lease_token", String),
        Column("lease_until", DateTime(timezone=True)),
        Column("next_attempt_at", DateTime(timezone=True), nullable=False),
        ForeignKeyConstraint(
            ["workspace_id", "chunk_id"],
            [kind + "_chunks.workspace_id", kind + "_chunks.id"],
            ondelete="CASCADE",
        ),
        CheckConstraint("attempts BETWEEN 0 AND 3", name="ck_" + kind + "_embedding_attempts"),
    )


source_embeddings = semantic_chunks("source")
note_embeddings = semantic_chunks("note")

# Private answer runs pin server-resolved evidence handles, never browser snippets.
answer_runs = Table(
    "answer_runs",
    metadata,
    Column("workspace_id", ForeignKey("workspaces.id"), primary_key=True),
    Column("id", String, primary_key=True),
    Column("actor_id", ForeignKey("users.id"), nullable=False),
    Column("key", String(100), nullable=False),
    Column("payload_hash", String(64), nullable=False),
    Column("question", Text, nullable=False),
    Column("evidence_refs", JSONB, nullable=False),
    Column("retrieval", JSONB),
    Column("allow_repair", Boolean, nullable=False, server_default="false"),
    Column("attempts", Integer, nullable=False, server_default="0"),
    Column("repair_code", String),
    Column("repair_reserve", Integer, nullable=False, server_default="0"),
    CheckConstraint(
        "repair_reserve >= 0 AND repair_reserve <= reserved_units", name="ck_repair_reserve"
    ),
    Column("retry_of", String),
    ForeignKeyConstraint(
        ["workspace_id", "retry_of"], ["answer_runs.workspace_id", "answer_runs.id"]
    ),
    UniqueConstraint("workspace_id", "actor_id", "retry_of", name="uq_answer_recovery"),
    CheckConstraint(
        "attempts >= 0 AND attempts <= 2 AND (allow_repair OR attempts <= 1)",
        name="ck_answer_attempts",
    ),
    Column("status", String, nullable=False),
    Column("provider", String, nullable=False),
    Column("prompt_version", String, nullable=False),
    Column("output", JSONB),
    Column("error_code", String),
    Column("model_name", String),
    Column("model_digest", String(64)),
    Column("usage_unit", String, nullable=False, server_default="test_bytes"),
    Column("input_tokens", Integer),
    Column("output_tokens", Integer),
    Column("reserved_units", Integer, nullable=False),
    Column("used_units", Integer, nullable=False, server_default="0"),
    Column("lease_token", String),
    Column("lease_until", DateTime(timezone=True)),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("completed_at", DateTime(timezone=True)),
    UniqueConstraint("workspace_id", "actor_id", "key", name="uq_answer_create"),
    CheckConstraint(
        "status IN ('queued','running','complete','insufficient_evidence',"
        "'cancelled','failed','stale')",
        name="ck_answer_status",
    ),
    CheckConstraint("reserved_units >= 0 AND used_units >= 0", name="ck_answer_units"),
    CheckConstraint(
        "(status='running' AND lease_token IS NOT NULL AND lease_until IS NOT NULL) OR "
        "(status<>'running' AND lease_token IS NULL AND lease_until IS NULL)",
        name="ck_answer_lease",
    ),
)
Index(
    "ix_answer_pending",
    answer_runs.c.created_at,
    postgresql_where=answer_runs.c.status.in_(["queued", "running"]),
)

Index(
    "uq_answer_active",
    answer_runs.c.workspace_id,
    unique=True,
    postgresql_where=answer_runs.c.status.in_(["queued", "running"]),
)

# Portable archives and durable, content-free lifecycle requests.
exports = Table(
    "exports",
    metadata,
    Column("workspace_id", ForeignKey("workspaces.id", ondelete="CASCADE"), primary_key=True),
    Column("id", String, primary_key=True),
    Column("actor_id", ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
    Column("key", String(100), nullable=False),
    Column("status", String, nullable=False),
    Column("blob_id", String),
    Column("sha256", String(64)),
    Column("byte_count", Integer),
    Column("error_code", String),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("expires_at", DateTime(timezone=True), nullable=False),
    UniqueConstraint("workspace_id", "actor_id", "key", name="uq_export_key"),
)
workspace_erasures = Table(
    "workspace_erasures",
    metadata,
    Column("workspace_id", ForeignKey("workspaces.id", ondelete="CASCADE"), primary_key=True),
    Column("actor_id", ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
    Column("requested_at", DateTime(timezone=True), nullable=False),
    Column("completed_at", DateTime(timezone=True)),
)
account_erasures = Table(
    "account_erasures",
    metadata,
    Column("user_id", ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
    Column("requested_at", DateTime(timezone=True), nullable=False),
    Column("completed_at", DateTime(timezone=True)),
)

# Password identities and provider secrets are separate from portable workspace content.
password_accounts = Table(
    "password_accounts",
    metadata,
    Column("user_id", ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
    Column("email", String(254), nullable=False, unique=True),
    Column("password_hash", Text, nullable=False),
    Column("is_admin", Boolean, nullable=False, server_default="false"),
    Column("status", String, nullable=False, server_default="active"),
)
access_invitations = Table(
    "access_invitations",
    metadata,
    Column("id", String, primary_key=True),
    Column("email", String(254), nullable=False),
    Column("token_hash", String(64), nullable=False, unique=True),
    Column("issued_by", ForeignKey("users.id", ondelete="CASCADE")),
    Column("target_user_id", ForeignKey("users.id", ondelete="CASCADE")),
    Column("is_bootstrap", Boolean, nullable=False, server_default="false"),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("expires_at", DateTime(timezone=True), nullable=False),
    Column("consumed_at", DateTime(timezone=True)),
    Column("revoked_at", DateTime(timezone=True)),
)
user_provider_keys = Table(
    "user_provider_keys",
    metadata,
    Column("user_id", ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
    Column("provider", String, primary_key=True),
    Column("encrypted_key", Text, nullable=False),
    Column("revision_id", String, nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
)
guest_access = Table(
    "guest_access",
    metadata,
    Column("user_id", ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
    Column("expires_at", DateTime(timezone=True), nullable=False),
    Column("cleanup_requested_at", DateTime(timezone=True)),
)
