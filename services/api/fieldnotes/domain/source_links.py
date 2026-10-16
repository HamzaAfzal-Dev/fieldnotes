"""Authored source/source and source/note relationships; never evidence citations."""

import hashlib
import json
from typing import Any, Literal

from sqlalchemy import Connection, Select, func, insert, or_, select, update

from fieldnotes.domain.access import DomainError
from fieldnotes.domain.connections import Relation
from fieldnotes.domain.organization import lock_workspace
from fieldnotes.persistence.schema import (
    notes,
    now,
    source_link_creates,
    source_links,
    sources,
    uid,
)

Kind = Literal["source", "note"]


def require_endpoint(conn: Connection, workspace: str, kind: Kind, identity: str) -> None:
    parent = sources if kind == "source" else notes
    if not conn.scalar(
        select(parent.c.id)
        .where(
            parent.c.workspace_id == workspace,
            parent.c.id == identity,
            parent.c.deleted_at.is_(None),
        )
        .with_for_update()
    ):
        raise DomainError(404, "not_found")


def query(workspace: str) -> Select[Any]:
    fs, ts, fn, tn = sources.alias("fs"), sources.alias("ts"), notes.alias("fn"), notes.alias("tn")
    joined: Any = source_links
    for parent, column in [
        (fs, "from_source_id"),
        (ts, "to_source_id"),
        (fn, "from_note_id"),
        (tn, "to_note_id"),
    ]:
        joined = joined.outerjoin(
            parent,
            (parent.c.workspace_id == source_links.c.workspace_id)
            & (parent.c.id == source_links.c[column])
            & parent.c.deleted_at.is_(None),
        )
    return (
        select(
            source_links,
            func.coalesce(fs.c.title, fn.c.title).label("from_title"),
            func.coalesce(ts.c.title, tn.c.title).label("to_title"),
        )
        .select_from(joined)
        .where(
            source_links.c.workspace_id == workspace,
            source_links.c.deleted_at.is_(None),
            or_(fs.c.id.is_not(None), fn.c.id.is_not(None)),
            or_(ts.c.id.is_not(None), tn.c.id.is_not(None)),
        )
    )


def summary(row: Any) -> dict[str, Any]:
    return {
        key: row[key]
        for key in [
            "id",
            "relation_type",
            "explanation",
            "origin",
            "created_at",
            "from_title",
            "to_title",
        ]
    } | {
        "from_kind": "source" if row["from_source_id"] else "note",
        "from_id": row["from_source_id"] or row["from_note_id"],
        "to_kind": "source" if row["to_source_id"] else "note",
        "to_id": row["to_source_id"] or row["to_note_id"],
    }


def read(conn: Connection, workspace: str, link_id: str) -> dict[str, Any]:
    row = conn.execute(query(workspace).where(source_links.c.id == link_id)).mappings().first()
    if row is None:
        raise DomainError(404, "not_found")
    return summary(row)


def create(
    conn: Connection,
    actor: str,
    workspace: str,
    from_kind: Kind,
    from_id: str,
    to_kind: Kind,
    to_id: str,
    relation: Relation,
    explanation: str,
    key: str | None,
) -> dict[str, Any]:
    lock_workspace(conn, actor, workspace)
    for kind, identity in sorted({(from_kind, from_id), (to_kind, to_id)}):
        require_endpoint(conn, workspace, kind, identity)
    if from_kind == to_kind and from_id == to_id:
        raise DomainError(422, "self_connection")
    if from_kind == to_kind == "note":
        raise DomainError(422, "source_endpoint_required")
    if not key:
        raise DomainError(400, "idempotency_key_required")
    fingerprint = hashlib.sha256(
        json.dumps([from_kind, from_id, to_kind, to_id, relation, explanation]).encode()
    ).hexdigest()
    previous = (
        conn.execute(
            select(source_link_creates).where(
                source_link_creates.c.workspace_id == workspace,
                source_link_creates.c.actor_id == actor,
                source_link_creates.c.key == key,
            )
        )
        .mappings()
        .first()
    )
    if previous:
        if previous["payload_hash"] != fingerprint:
            raise DomainError(409, "idempotency_conflict")
        removed = conn.scalar(
            select(source_links.c.deleted_at).where(
                source_links.c.workspace_id == workspace, source_links.c.id == previous["link_id"]
            )
        )
        if removed is not None:
            raise DomainError(410, "connection_removed")
        return read(conn, workspace, previous["link_id"])
    duplicate = (
        conn.execute(
            select(source_links).where(
                source_links.c.workspace_id == workspace,
                source_links.c[f"from_{from_kind}_id"] == from_id,
                source_links.c[f"to_{to_kind}_id"] == to_id,
                source_links.c.relation_type == relation,
                source_links.c.deleted_at.is_(None),
            )
        )
        .mappings()
        .first()
    )
    if duplicate:
        if duplicate["explanation"] != explanation:
            raise DomainError(409, "connection_exists")
        link_id = duplicate["id"]
    else:
        link_id = uid()
        conn.execute(
            insert(source_links).values(
                workspace_id=workspace,
                id=link_id,
                **{f"from_{from_kind}_id": from_id, f"to_{to_kind}_id": to_id},
                relation_type=relation,
                explanation=explanation,
                created_by=actor,
                created_at=now(),
            )
        )
    conn.execute(
        insert(source_link_creates).values(
            workspace_id=workspace,
            actor_id=actor,
            key=key,
            payload_hash=fingerprint,
            link_id=link_id,
        )
    )
    return read(conn, workspace, link_id)


def remove(conn: Connection, actor: str, workspace: str, link_id: str) -> None:
    lock_workspace(conn, actor, workspace)
    if not conn.scalar(
        select(source_links.c.id).where(
            source_links.c.workspace_id == workspace, source_links.c.id == link_id
        )
    ):
        raise DomainError(404, "not_found")
    conn.execute(
        update(source_links)
        .where(
            source_links.c.workspace_id == workspace,
            source_links.c.id == link_id,
            source_links.c.deleted_at.is_(None),
        )
        .values(deleted_at=now(), explanation="")
    )


def hide_endpoint(conn: Connection, workspace: str, kind: Kind, identity: str) -> None:
    conn.execute(
        update(source_links)
        .where(
            source_links.c.workspace_id == workspace,
            source_links.c.deleted_at.is_(None),
            or_(
                source_links.c[f"from_{kind}_id"] == identity,
                source_links.c[f"to_{kind}_id"] == identity,
            ),
        )
        .values(deleted_at=now(), explanation="")
    )
