import hashlib
import json
from enum import StrEnum
from typing import Any

from sqlalchemy import Connection, Select, and_, insert, select, update

from fieldnotes.domain.access import DomainError
from fieldnotes.domain.organization import lock_workspace
from fieldnotes.persistence.schema import note_link_creates, note_links, notes, now, uid


class Relation(StrEnum):
    SUPPORTS = "supports"
    CONTRASTS = "contrasts"
    EXTENDS = "extends"
    RELATED = "related"


RELATIONS = [
    {
        "value": Relation.RELATED,
        "label": "Related to",
        "outgoing": "This note relates to",
        "incoming": "Relates to this note",
    },
    {
        "value": Relation.SUPPORTS,
        "label": "Supports",
        "outgoing": "This note supports",
        "incoming": "Supports this note",
    },
    {
        "value": Relation.CONTRASTS,
        "label": "Contrasts with",
        "outgoing": "This note contrasts with",
        "incoming": "Contrasts with this note",
    },
    {
        "value": Relation.EXTENDS,
        "label": "Extends",
        "outgoing": "This note extends",
        "incoming": "Extends this note",
    },
]


def require_note(conn: Connection, workspace: str, note_id: str) -> None:
    if (
        conn.execute(
            select(notes.c.id).where(
                notes.c.workspace_id == workspace,
                notes.c.id == note_id,
                notes.c.deleted_at.is_(None),
            )
        ).first()
        is None
    ):
        raise DomainError(404, "not_found")


def connection_query(workspace: str) -> Select[Any]:
    source, target = notes.alias("from_note"), notes.alias("to_note")
    return (
        select(
            note_links.c.id,
            note_links.c.from_note_id,
            note_links.c.to_note_id,
            note_links.c.relation_type,
            note_links.c.explanation,
            note_links.c.origin,
            note_links.c.created_at,
            source.c.title.label("from_title"),
            target.c.title.label("to_title"),
        )
        .select_from(
            note_links.join(
                source,
                and_(
                    source.c.workspace_id == note_links.c.workspace_id,
                    source.c.id == note_links.c.from_note_id,
                ),
            ).join(
                target,
                and_(
                    target.c.workspace_id == note_links.c.workspace_id,
                    target.c.id == note_links.c.to_note_id,
                ),
            )
        )
        .where(
            note_links.c.workspace_id == workspace,
            note_links.c.deleted_at.is_(None),
            source.c.deleted_at.is_(None),
            target.c.deleted_at.is_(None),
        )
    )


def read_connection(conn: Connection, workspace: str, link_id: str) -> dict[str, Any]:
    row = (
        conn.execute(connection_query(workspace).where(note_links.c.id == link_id))
        .mappings()
        .first()
    )
    if row is None:
        raise DomainError(404, "not_found")
    return dict(row)


def create_connection(
    conn: Connection,
    actor: str,
    workspace: str,
    from_note_id: str,
    to_note_id: str,
    relation: Relation,
    explanation: str,
    key: str | None,
) -> dict[str, Any]:
    lock_workspace(conn, actor, workspace)
    # Share the membership, workspace, then sorted endpoint lock order with deletion.
    ids = set(
        conn.scalars(
            select(notes.c.id)
            .where(
                notes.c.workspace_id == workspace,
                notes.c.id.in_([from_note_id, to_note_id]),
                notes.c.deleted_at.is_(None),
            )
            .order_by(notes.c.id)
            .with_for_update()
        )
    )
    if ids != {from_note_id, to_note_id}:
        raise DomainError(404, "not_found")
    if from_note_id == to_note_id:
        raise DomainError(422, "self_connection")
    if not key:
        raise DomainError(400, "idempotency_key_required")
    if len(explanation) > 2000:
        raise DomainError(422, "explanation_too_long")
    payload_hash = hashlib.sha256(
        json.dumps([from_note_id, to_note_id, relation, explanation]).encode()
    ).hexdigest()
    previous = (
        conn.execute(
            select(note_link_creates).where(
                note_link_creates.c.workspace_id == workspace,
                note_link_creates.c.actor_id == actor,
                note_link_creates.c.key == key,
            )
        )
        .mappings()
        .first()
    )
    if previous:
        if previous["payload_hash"] != payload_hash:
            raise DomainError(409, "idempotency_conflict")
        removed = conn.scalar(
            select(note_links.c.deleted_at).where(
                note_links.c.workspace_id == workspace,
                note_links.c.id == previous["link_id"],
            )
        )
        if removed is not None:
            raise DomainError(410, "connection_removed")
        return read_connection(conn, workspace, previous["link_id"])
    duplicate = (
        conn.execute(
            select(note_links.c.id, note_links.c.explanation).where(
                note_links.c.workspace_id == workspace,
                note_links.c.from_note_id == from_note_id,
                note_links.c.to_note_id == to_note_id,
                note_links.c.relation_type == relation,
                note_links.c.deleted_at.is_(None),
            )
        )
        .mappings()
        .first()
    )
    if duplicate:
        if duplicate["explanation"] != explanation:
            raise DomainError(409, "connection_exists")
        link_id = str(duplicate["id"])
    else:
        link_id = uid()
        conn.execute(
            insert(note_links).values(
                workspace_id=workspace,
                id=link_id,
                from_note_id=from_note_id,
                to_note_id=to_note_id,
                relation_type=relation,
                explanation=explanation,
                created_by=actor,
                created_at=now(),
            )
        )
    conn.execute(
        insert(note_link_creates).values(
            workspace_id=workspace,
            actor_id=actor,
            key=key,
            payload_hash=payload_hash,
            link_id=link_id,
        )
    )
    return read_connection(conn, workspace, link_id)


def remove_connection(conn: Connection, actor: str, workspace: str, link_id: str) -> None:
    lock_workspace(conn, actor, workspace)
    exists = conn.execute(
        select(note_links.c.id).where(
            note_links.c.workspace_id == workspace,
            note_links.c.id == link_id,
        )
    ).first()
    if exists is None:
        raise DomainError(404, "not_found")
    # Retain only lifecycle/reference metadata so a late create retry cannot restore the link.
    conn.execute(
        update(note_links)
        .where(
            note_links.c.workspace_id == workspace,
            note_links.c.id == link_id,
            note_links.c.deleted_at.is_(None),
        )
        .values(deleted_at=now(), explanation="")
    )
