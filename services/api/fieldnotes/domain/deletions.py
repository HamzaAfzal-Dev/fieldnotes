from typing import Any

from sqlalchemy import Connection, Engine, delete, insert, or_, select, text, update

from fieldnotes.domain.access import DomainError
from fieldnotes.domain.annotations import detach_note
from fieldnotes.domain.organization import check_revision, lock_workspace
from fieldnotes.domain.source_links import hide_endpoint
from fieldnotes.persistence.schema import (
    note_collections,
    note_deletions,
    note_links,
    note_tags,
    notes,
    now,
    uid,
)


def deletion_status(conn: Connection, workspace: str, request_id: str) -> dict[str, Any]:
    row = (
        conn.execute(
            select(note_deletions).where(
                note_deletions.c.workspace_id == workspace,
                note_deletions.c.id == request_id,
            )
        )
        .mappings()
        .first()
    )
    if row is None:
        from fieldnotes.domain.sources import source_deletion_status

        return source_deletion_status(conn, workspace, request_id)
    return {
        "id": row["id"],
        "note_id": row["note_id"],
        "status": "complete" if row["completed_at"] else "pending",
        "requested_at": row["requested_at"],
        "completed_at": row["completed_at"],
    }


def delete_note(
    conn: Connection, actor: str, workspace: str, note_id: str, expected: str | None
) -> dict[str, Any]:
    lock_workspace(conn, actor, workspace)
    row = (
        conn.execute(
            select(notes)
            .where(notes.c.workspace_id == workspace, notes.c.id == note_id)
            .with_for_update()
        )
        .mappings()
        .first()
    )
    if row is None:
        raise DomainError(404, "not_found")
    previous = (
        conn.execute(
            select(note_deletions).where(
                note_deletions.c.workspace_id == workspace, note_deletions.c.note_id == note_id
            )
        )
        .mappings()
        .first()
    )
    if previous:
        check_revision(previous["cutoff_revision_id"], expected)
        return deletion_status(conn, workspace, previous["id"])
    check_revision(row["current_revision_id"], expected)
    request_id, timestamp = uid(), now()
    detach_note(conn, workspace, note_id)
    hide_endpoint(conn, workspace, "note", note_id)
    conn.execute(
        insert(note_deletions).values(
            workspace_id=workspace,
            id=request_id,
            note_id=note_id,
            cutoff_revision_id=row["current_revision_id"],
            requested_at=timestamp,
        )
    )
    conn.execute(
        update(notes)
        .where(notes.c.workspace_id == workspace, notes.c.id == note_id)
        .values(title="", current_revision_id=None, deleted_at=timestamp)
    )
    # Drop authored relationship text and assignments in the visibility transaction.
    conn.execute(
        delete(note_links).where(
            note_links.c.workspace_id == workspace,
            or_(note_links.c.from_note_id == note_id, note_links.c.to_note_id == note_id),
        )
    )
    for table in (note_collections, note_tags):
        conn.execute(
            delete(table).where(table.c.workspace_id == workspace, table.c.note_id == note_id)
        )
    return deletion_status(conn, workspace, request_id)


def cleanup_one(engine: Engine, workspace: str | None = None) -> bool:
    # All effects are in one DB transaction: row locks provide ownership, rollback
    # releases it on crash, and completed_at makes redelivery harmless. No expiring
    # lease is needed for this database-only job (external artifact jobs need leases).
    with engine.begin() as conn:
        query = (
            select(note_deletions.c.workspace_id, note_deletions.c.id)
            .where(note_deletions.c.completed_at.is_(None))
            .order_by(note_deletions.c.requested_at)
            .limit(1)
        )
        if workspace is not None:
            query = query.where(note_deletions.c.workspace_id == workspace)
        job = conn.execute(query).first()
        if job is None:
            return False
        conn.execute(
            text("SELECT public.cleanup_deleted_note(:space, :request)"),
            {"space": job.workspace_id, "request": job.id},
        )
        return True
