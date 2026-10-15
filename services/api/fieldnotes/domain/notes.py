import hashlib
import json
from typing import Any

from sqlalchemy import Connection, and_, insert, select, update

from fieldnotes.persistence.schema import creates, memberships, notes, now, revisions, uid


class DomainError(Exception):
    def __init__(self, status: int, code: str) -> None:
        self.status = status
        self.code = code


def authorize(conn: Connection, actor: str, workspace: str) -> None:
    # Lock membership against revocation until the current operation commits.
    member = conn.execute(
        select(memberships)
        .where(
            memberships.c.user_id == actor,
            memberships.c.workspace_id == workspace,
            memberships.c.status == "active",
        )
        .with_for_update()
    ).first()
    if not member:
        raise DomainError(404, "not_found")


def read_note(conn: Connection, workspace: str, note_id: str) -> dict[str, Any]:
    row = (
        conn.execute(
            select(notes, revisions.c.markdown_body)
            .join(
                revisions,
                and_(
                    notes.c.workspace_id == revisions.c.workspace_id,
                    notes.c.id == revisions.c.note_id,
                    notes.c.current_revision_id == revisions.c.id,
                ),
            )
            .where(notes.c.workspace_id == workspace, notes.c.id == note_id)
        )
        .mappings()
        .first()
    )
    if row is None:
        raise DomainError(404, "not_found")
    result = dict(row)
    result["revision_id"] = result.pop("current_revision_id")
    return result


def write_note(
    conn: Connection,
    workspace: str,
    actor: str,
    title: str,
    body: str,
    note_id: str | None = None,
    expected: str | None = None,
    key: str | None = None,
) -> dict[str, Any]:
    authorize(conn, actor, workspace)
    timestamp, revision_id = now(), uid()
    if note_id:
        row = (
            conn.execute(
                select(notes)
                .where(
                    notes.c.workspace_id == workspace,
                    notes.c.id == note_id,
                )
                .with_for_update()
            )
            .mappings()
            .first()
        )
        if row is None:
            raise DomainError(404, "not_found")
        if expected is None:
            raise DomainError(428, "revision_required")
        if expected != f'"{row["current_revision_id"]}"':
            raise DomainError(412, "revision_conflict")
        number = row["revision_number"] + 1
    else:
        if not key:
            raise DomainError(400, "idempotency_key_required")
        # Serialize same-workspace creates, including concurrent retries of the same key.
        conn.execute(
            select(memberships)
            .where(
                memberships.c.user_id == actor,
                memberships.c.workspace_id == workspace,
            )
            .with_for_update()
        ).first()
        payload_hash = hashlib.sha256(json.dumps([title, body]).encode()).hexdigest()
        previous = (
            conn.execute(
                select(creates).where(
                    creates.c.workspace_id == workspace,
                    creates.c.actor_id == actor,
                    creates.c.key == key,
                )
            )
            .mappings()
            .first()
        )
        if previous:
            if previous["payload_hash"] != payload_hash:
                raise DomainError(409, "idempotency_conflict")
            return read_note(conn, workspace, previous["note_id"])
        note_id, number = uid(), 1
        conn.execute(
            insert(notes).values(
                workspace_id=workspace,
                id=note_id,
                title=title,
                current_revision_id=revision_id,
                revision_number=number,
                created_at=timestamp,
                updated_at=timestamp,
            )
        )
        conn.execute(
            insert(creates).values(
                workspace_id=workspace,
                actor_id=actor,
                key=key,
                payload_hash=payload_hash,
                note_id=note_id,
            )
        )
    conn.execute(
        insert(revisions).values(
            workspace_id=workspace,
            note_id=note_id,
            id=revision_id,
            revision_number=number,
            title=title,
            markdown_body=body,
            body_sha256=hashlib.sha256(body.encode()).hexdigest(),
            created_by=actor,
            created_at=timestamp,
        )
    )
    conn.execute(
        update(notes)
        .where(
            notes.c.workspace_id == workspace,
            notes.c.id == note_id,
        )
        .values(
            title=title,
            current_revision_id=revision_id,
            revision_number=number,
            updated_at=timestamp,
        )
    )
    return read_note(conn, workspace, note_id)
