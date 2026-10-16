"""Database-only publication/reconciliation of immutable lexical indexes."""

from typing import Any, Literal

from sqlalchemy import Connection, Engine, delete, exists, insert, select, update

from fieldnotes.domain.access import DomainError, authorize
from fieldnotes.persistence.schema import (
    memberships,
    note_chunks,
    note_indexes,
    notes,
    now,
    revisions,
    search_snapshots,
    source_chunks,
    source_generations,
    source_indexes,
    source_revisions,
    sources,
    workspaces,
)
from fieldnotes.retrieval.chunks import VERSION, chunk_id, split_chunks

Kind = Literal["source", "note"]


def indexed(workspace: Any, parent: Any, version: Any, kind: Kind) -> Any:
    table = source_indexes if kind == "source" else note_indexes
    parent_column = table.c.source_id if kind == "source" else table.c.note_id
    version_column = table.c.generation_id if kind == "source" else table.c.revision_id
    return exists(
        select(1).where(
            table.c.workspace_id == workspace,
            parent_column == parent,
            version_column == version,
            table.c.chunker_version == VERSION,
        )
    )


def publish_index(
    conn: Connection,
    kind: Kind,
    workspace: str,
    parent: str,
    version: str,
    body: str,
    pages: list[dict[str, Any]] | None = None,
) -> None:
    pieces = split_chunks(body, pages)
    manifest, chunks = (
        (source_indexes, source_chunks) if kind == "source" else (note_indexes, note_chunks)
    )
    keys: dict[str, Any] = {
        "workspace_id": workspace,
        "source_id" if kind == "source" else "note_id": parent,
        "generation_id" if kind == "source" else "revision_id": version,
        "chunker_version": VERSION,
    }
    conn.execute(insert(manifest).values(**keys, chunk_count=len(pieces), published_at=now()))
    if pieces:
        conn.execute(
            insert(chunks),
            [
                keys
                | {
                    "id": chunk_id(kind, parent, version, item.ordinal, item.text_sha256),
                    "ordinal": item.ordinal,
                    "start_char": item.start_char,
                    "end_char": item.end_char,
                    "text": item.text,
                    "text_sha256": item.text_sha256,
                    "page_number": item.page_number,
                    "heading": item.heading,
                    "token_count_estimate": (len(item.text.encode()) + 3) // 4,
                }
                for item in pieces
            ],
        )


def index_one(engine: Engine, kind: Kind, workspace: str | None = None) -> bool:
    parent = sources if kind == "source" else notes
    pointer = parent.c.active_generation_id if kind == "source" else parent.c.current_revision_id
    if kind == "source":
        joined = parent.join(
            source_generations,
            (source_generations.c.workspace_id == parent.c.workspace_id)
            & (source_generations.c.source_id == parent.c.id)
            & (source_generations.c.id == pointer),
        ).join(
            source_revisions,
            (source_revisions.c.workspace_id == parent.c.workspace_id)
            & (source_revisions.c.source_id == parent.c.id)
            & (source_revisions.c.id == source_generations.c.revision_id),
        )
        author = source_revisions.c.created_by
    else:
        joined = parent.join(
            revisions,
            (revisions.c.workspace_id == parent.c.workspace_id)
            & (revisions.c.note_id == parent.c.id)
            & (revisions.c.id == pointer),
        )
        author = revisions.c.created_by
    joined = joined.join(
        memberships,
        (memberships.c.workspace_id == parent.c.workspace_id)
        & (memberships.c.user_id == author)
        & (memberships.c.status == "active"),
    )
    query = (
        select(parent.c.workspace_id, parent.c.id, author.label("actor"), pointer.label("version"))
        .select_from(joined)
        .where(
            parent.c.deleted_at.is_(None),
            pointer.is_not(None),
            ~indexed(parent.c.workspace_id, parent.c.id, pointer, kind),
        )
    )
    if workspace:
        query = query.where(parent.c.workspace_id == workspace)
    with engine.connect() as conn:
        candidate = conn.execute(query.order_by(parent.c.updated_at, parent.c.id).limit(1)).first()
    if candidate is None:
        return False
    with engine.begin() as conn:
        # DB-only work owns the workspace lock through commit; crash rolls back all
        # chunks and the readiness manifest. No external call requires a lease here.
        try:
            authorize(conn, candidate.actor, candidate.workspace_id)
        except DomainError:
            return False
        conn.execute(
            select(workspaces.c.id)
            .where(workspaces.c.id == candidate.workspace_id)
            .with_for_update()
        ).one()
        row = (
            conn.execute(
                select(parent)
                .where(parent.c.workspace_id == candidate.workspace_id, parent.c.id == candidate.id)
                .with_for_update()
            )
            .mappings()
            .one()
        )
        version = row["active_generation_id" if kind == "source" else "current_revision_id"]
        if row["deleted_at"] is not None or version is None or version != candidate.version:
            return False
        if conn.scalar(select(indexed(candidate.workspace_id, row["id"], version, kind))):
            return False
        table = source_generations if kind == "source" else revisions
        data = (
            conn.execute(
                select(table).where(
                    table.c.workspace_id == candidate.workspace_id,
                    (table.c.source_id if kind == "source" else table.c.note_id) == row["id"],
                    table.c.id == version,
                )
            )
            .mappings()
            .one()
        )
        publish_index(
            conn,
            kind,
            candidate.workspace_id,
            row["id"],
            version,
            data["canonical_text" if kind == "source" else "markdown_body"],
            data["page_map"] if kind == "source" else None,
        )
        if kind == "source" and row["processing_state"] == "readable_pending_index":
            conn.execute(
                update(sources)
                .where(sources.c.workspace_id == candidate.workspace_id, sources.c.id == row["id"])
                .values(processing_state="ready")
            )
    return True


def expire_snapshots(engine: Engine) -> None:
    """Content-free maintenance; expired snapshots can never serve another page."""
    with engine.begin() as conn:
        conn.execute(delete(search_snapshots).where(search_snapshots.c.expires_at <= now()))
