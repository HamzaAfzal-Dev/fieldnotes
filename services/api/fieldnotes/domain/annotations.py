"""Source quotations and authored commentary; no copied quotes in note revisions."""

import hashlib
import json
from typing import Any
from urllib.parse import urlencode

from sqlalchemy import Connection, func, insert, select, update

from fieldnotes.domain.access import DomainError
from fieldnotes.domain.connections import require_note
from fieldnotes.domain.organization import check_revision, lock_workspace
from fieldnotes.persistence.schema import (
    annotation_creates,
    annotations,
    notes,
    now,
    source_generations,
    sources,
    uid,
)


def query(workspace: str) -> Any:
    return (
        select(
            annotations,
            sources.c.title.label("source_title"),
            sources.c.active_generation_id,
            notes.c.title.label("note_title"),
        )
        .select_from(
            annotations.join(
                sources,
                (sources.c.workspace_id == annotations.c.workspace_id)
                & (sources.c.id == annotations.c.source_id),
            ).outerjoin(
                notes,
                (notes.c.workspace_id == annotations.c.workspace_id)
                & (notes.c.id == annotations.c.note_id)
                & notes.c.deleted_at.is_(None),
            )
        )
        .where(annotations.c.workspace_id == workspace, annotations.c.state != "removed")
    )


def summary(row: Any) -> dict[str, Any]:
    if row["state"] == "source_deleted":
        return {"id": row["id"], "state": "source_deleted"}
    value = {
        key: row[key]
        for key in [
            "id",
            "source_id",
            "generation_id",
            "start_char",
            "end_char",
            "page_number",
            "exact_quote",
            "prefix",
            "suffix",
            "commentary",
            "note_id",
            "note_title",
            "revision_id",
            "source_title",
            "state",
            "created_at",
            "updated_at",
        ]
    }
    params = {
        "generation_id": row["generation_id"],
        "start_char": row["start_char"],
        "end_char": row["end_char"],
        "annotation_id": row["id"],
    }
    if row["page_number"] is not None:
        params["page_number"] = row["page_number"]
    return value | {
        "reader_url": f"/sources/{row['source_id']}?" + urlencode(params),
        "is_current": row["generation_id"] == row["active_generation_id"],
        "quote_sha256": hashlib.sha256(row["exact_quote"].encode()).hexdigest(),
    }


def read(conn: Connection, workspace: str, annotation_id: str) -> dict[str, Any]:
    row = (
        conn.execute(
            query(workspace).where(
                annotations.c.id == annotation_id,
                annotations.c.state == "active",
                sources.c.deleted_at.is_(None),
            )
        )
        .mappings()
        .first()
    )
    if row is None:
        raise DomainError(404, "not_found")
    return summary(row)


def create(
    conn: Connection, actor: str, workspace: str, payload: dict[str, Any], key: str | None
) -> dict[str, Any]:
    lock_workspace(conn, actor, workspace)
    if not key:
        raise DomainError(400, "idempotency_key_required")
    fingerprint = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
    previous = (
        conn.execute(
            select(annotation_creates).where(
                annotation_creates.c.workspace_id == workspace,
                annotation_creates.c.actor_id == actor,
                annotation_creates.c.key == key,
            )
        )
        .mappings()
        .first()
    )
    if previous:
        if previous["payload_hash"] != fingerprint:
            raise DomainError(409, "idempotency_conflict")
        state = conn.scalar(
            select(annotations.c.state).where(
                annotations.c.workspace_id == workspace,
                annotations.c.id == previous["annotation_id"],
            )
        )
        if state != "active":
            raise DomainError(410, "annotation_removed")
        return read(conn, workspace, previous["annotation_id"])
    generation = (
        conn.execute(
            select(source_generations)
            .join(
                sources,
                (sources.c.workspace_id == source_generations.c.workspace_id)
                & (sources.c.id == source_generations.c.source_id),
            )
            .where(
                sources.c.workspace_id == workspace,
                sources.c.id == payload["source_id"],
                sources.c.deleted_at.is_(None),
                source_generations.c.id == payload["generation_id"],
            )
            .with_for_update(of=sources)
        )
        .mappings()
        .first()
    )
    if generation is None:
        raise DomainError(404, "not_found")
    start, end, body = payload["start_char"], payload["end_char"], generation["canonical_text"]
    if start < 0 or end <= start or end > len(body) or body[start:end] != payload["exact_quote"]:
        raise DomainError(422, "quotation_mismatch")
    page = None
    if generation["page_map"]:
        matching = [
            p for p in generation["page_map"] if p["start_char"] <= start < end <= p["end_char"]
        ]
        if not matching:
            raise DomainError(422, "quotation_crosses_page")
        page = matching[0]["page"]
    if payload["note_id"]:
        require_note(conn, workspace, payload["note_id"])
    count = conn.scalar(
        select(func.count())
        .select_from(annotations)
        .where(
            annotations.c.workspace_id == workspace,
            annotations.c.source_id == payload["source_id"],
            annotations.c.state == "active",
        )
    )
    if count is not None and count >= 1000:
        raise DomainError(409, "annotation_limit")
    annotation_id, timestamp = uid(), now()
    conn.execute(
        insert(annotations).values(
            workspace_id=workspace,
            id=annotation_id,
            **payload,
            prefix=body[max(0, start - 80) : start],
            suffix=body[end : end + 80],
            page_number=page,
            revision_id=uid(),
            state="active",
            created_by=actor,
            created_at=timestamp,
            updated_at=timestamp,
        )
    )
    conn.execute(
        insert(annotation_creates).values(
            workspace_id=workspace,
            actor_id=actor,
            key=key,
            payload_hash=fingerprint,
            annotation_id=annotation_id,
        )
    )
    return read(conn, workspace, annotation_id)


def edit(
    conn: Connection,
    actor: str,
    workspace: str,
    annotation_id: str,
    expected: str | None,
    commentary: str,
    note_id: str | None,
) -> dict[str, Any]:
    lock_workspace(conn, actor, workspace)
    current = read(conn, workspace, annotation_id)
    check_revision(current["revision_id"], expected)
    if note_id:
        require_note(conn, workspace, note_id)
    conn.execute(
        update(annotations)
        .where(annotations.c.workspace_id == workspace, annotations.c.id == annotation_id)
        .values(commentary=commentary, note_id=note_id, revision_id=uid(), updated_at=now())
    )
    return read(conn, workspace, annotation_id)


def clear_values(state: str) -> dict[str, Any]:
    return {
        "state": state,
        "generation_id": None,
        "start_char": None,
        "end_char": None,
        "page_number": None,
        "exact_quote": "",
        "prefix": "",
        "suffix": "",
        "commentary": "",
        "updated_at": now(),
    }


def remove(
    conn: Connection, actor: str, workspace: str, annotation_id: str, expected: str | None
) -> None:
    lock_workspace(conn, actor, workspace)
    row = (
        conn.execute(
            select(annotations).where(
                annotations.c.workspace_id == workspace, annotations.c.id == annotation_id
            )
        )
        .mappings()
        .first()
    )
    if row is None or row["state"] == "source_deleted":
        raise DomainError(404, "not_found")
    check_revision(row["revision_id"], expected)
    conn.execute(
        update(annotations)
        .where(annotations.c.workspace_id == workspace, annotations.c.id == annotation_id)
        .values(**clear_values("removed"), note_id=None)
    )


def hide_source(conn: Connection, workspace: str, source_id: str) -> None:
    conn.execute(
        update(annotations)
        .where(
            annotations.c.workspace_id == workspace,
            annotations.c.source_id == source_id,
            annotations.c.state == "active",
        )
        .values(**clear_values("source_deleted"), revision_id=uid())
    )


def detach_note(conn: Connection, workspace: str, note_id: str) -> None:
    conn.execute(
        update(annotations)
        .where(annotations.c.workspace_id == workspace, annotations.c.note_id == note_id)
        .values(note_id=None, revision_id=uid(), updated_at=now())
    )
