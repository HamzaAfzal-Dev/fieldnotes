"""Private portable snapshots and durable erasure using existing lifecycle fences."""

import hashlib
import io
import json
import time
import zipfile
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import Connection, Engine, Table, delete, func, insert, select, text, update

from fieldnotes.config import Settings
from fieldnotes.domain import answers
from fieldnotes.domain.access import DomainError, authorize
from fieldnotes.domain.deletions import delete_note
from fieldnotes.domain.organization import lock_workspace
from fieldnotes.domain.sources import delete_source
from fieldnotes.persistence import schema as s
from fieldnotes.providers.blobs import LocalBlobStore

ARCHIVE_LIMIT = 256 * 1024 * 1024
EXPORT_TTL = timedelta(hours=24)
RECENT_SIGN_IN = timedelta(minutes=15)


def archive_store(config: Settings) -> LocalBlobStore:
    return LocalBlobStore(config.blob_root / "exports")


def recent(conn: Connection, actor: str, sid: str | None) -> None:
    found = conn.scalar(
        select(s.sessions.c.id).where(
            s.sessions.c.id == sid,
            s.sessions.c.user_id == actor,
            s.sessions.c.expires_at > s.now(),
            s.sessions.c.authenticated_at >= s.now() - RECENT_SIGN_IN,
        )
    )
    if not found:
        raise DomainError(401, "recent_sign_in_required")


def owner(conn: Connection, actor: str, workspace: str) -> None:
    lock_workspace(conn, actor, workspace)
    if (
        conn.scalar(select(s.workspaces.c.owner_user_id).where(s.workspaces.c.id == workspace))
        != actor
    ):
        raise DomainError(404, "not_found")


def export_view(row: Any) -> dict[str, Any]:
    status = (
        "expired"
        if row["status"] in {"queued", "ready"} and row["expires_at"] <= s.now()
        else row["status"]
    )
    return {
        k: row[k] for k in ("id", "created_at", "expires_at", "byte_count", "sha256", "error_code")
    } | {"status": status}


def export_row(conn: Connection, actor: str, workspace: str, job_id: str) -> Any:
    authorize(conn, actor, workspace)
    row = (
        conn.execute(
            select(s.exports).where(
                s.exports.c.workspace_id == workspace,
                s.exports.c.actor_id == actor,
                s.exports.c.id == job_id,
            )
        )
        .mappings()
        .first()
    )
    if row is None:
        raise DomainError(404, "not_found")
    return row


def create_export(conn: Connection, actor: str, workspace: str, key: str | None) -> dict[str, Any]:
    owner(conn, actor, workspace)
    if not key or not key.strip():
        raise DomainError(400, "idempotency_key_required")
    old = (
        conn.execute(
            select(s.exports).where(
                s.exports.c.workspace_id == workspace,
                s.exports.c.actor_id == actor,
                s.exports.c.key == key,
            )
        )
        .mappings()
        .first()
    )
    if old:
        return export_view(old)
    count = conn.scalar(
        select(func.count())
        .select_from(s.exports)
        .where(
            s.exports.c.workspace_id == workspace,
            s.exports.c.expires_at > s.now(),
            s.exports.c.status.in_(["queued", "ready"]),
        )
    )
    if count and count >= 3:
        raise DomainError(429, "export_limit_reached")
    job_id = s.uid()
    conn.execute(
        insert(s.exports).values(
            workspace_id=workspace,
            actor_id=actor,
            id=job_id,
            key=key,
            status="queued",
            blob_id=s.uid(),
            created_at=s.now(),
            expires_at=s.now() + EXPORT_TTL,
        )
    )
    return export_view(export_row(conn, actor, workspace, job_id))


def json_bytes(value: Any) -> bytes:
    def convert(item: Any) -> str:
        if isinstance(item, datetime):
            return item.isoformat()
        raise TypeError("Unsupported archive value")

    return (
        json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2, default=convert) + "\n"
    ).encode()


def portable_snapshot(conn: Connection, workspace: str, actor: str) -> dict[str, Any]:
    """Export content/provenance, never credentials, idempotency payloads, queues or vectors."""
    note_ids = select(s.notes.c.id).where(
        s.notes.c.workspace_id == workspace, s.notes.c.deleted_at.is_(None)
    )
    source_ids = select(s.sources.c.id).where(
        s.sources.c.workspace_id == workspace, s.sources.c.deleted_at.is_(None)
    )
    tables = [
        s.notes,
        s.revisions,
        s.collections,
        s.tags,
        s.note_collections,
        s.note_tags,
        s.note_links,
        s.sources,
        s.source_revisions,
        s.source_generations,
        s.source_collections,
        s.source_tags,
        s.source_links,
        s.annotations,
        s.note_chunks,
        s.source_chunks,
    ]
    result: dict[str, Any] = {
        "schema_version": "fieldnotes.workspace.v1",
        "workspace_id": workspace,
        "workspace_name": conn.scalar(
            select(s.workspaces.c.name).where(s.workspaces.c.id == workspace)
        ),
        "captured_at": s.now(),
        "tables": {},
    }
    snapshot_bytes = 0
    read_started = time.monotonic()

    def take(query: Any) -> list[dict[str, Any]]:
        nonlocal snapshot_bytes
        records: list[dict[str, Any]] = []
        with conn.execute(
            query.limit(100001).execution_options(stream_results=True, yield_per=4)
        ) as cursor:
            for item in cursor.mappings():
                record = dict(item)
                snapshot_bytes += len(json_bytes(record))
                if (
                    len(records) >= 100000
                    or snapshot_bytes > ARCHIVE_LIMIT
                    or time.monotonic() - read_started > 60
                ):
                    raise ValueError("archive_limit")
                records.append(record)
        return records

    for table in tables:
        columns = [c for c in table.c if c.name not in {"lexical_vector", "original_blob_id"}]
        query = select(*columns).where(table.c.workspace_id == workspace)
        if "deleted_at" in table.c:
            query = query.where(table.c.deleted_at.is_(None))
        if "note_id" in table.c and table not in (s.annotations,):
            query = query.where(table.c.note_id.in_(note_ids))
        if "source_id" in table.c:
            query = query.where(table.c.source_id.in_(source_ids))
        if table is s.annotations:
            query = query.where(s.annotations.c.state == "active")
        rows = take(query)
        result["tables"][table.name] = rows
    cols = [
        s.answer_runs.c[name]
        for name in (
            "id",
            "question",
            "evidence_refs",
            "retrieval",
            "status",
            "provider",
            "prompt_version",
            "model_name",
            "model_digest",
            "output",
            "created_at",
            "completed_at",
        )
    ]
    result["tables"]["generated_answers"] = [
        row | {"origin": "generated", "support_state": "not_evaluated"}
        for row in take(
            select(*cols).where(
                s.answer_runs.c.workspace_id == workspace,
                s.answer_runs.c.actor_id == actor,
                s.answer_runs.c.status.in_(["complete", "insufficient_evidence"]),
            )
        )
    ]
    return result


def build_archive(conn: Connection, workspace: str, actor: str, store: LocalBlobStore) -> bytes:
    started = time.monotonic()
    data = portable_snapshot(conn, workspace, actor)
    buffer = io.BytesIO()
    files: list[dict[str, Any]] = []
    total = 0
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:

        def add(path: str, body: bytes) -> None:
            nonlocal total
            total += len(body)
            if total > ARCHIVE_LIMIT or time.monotonic() - started > 90:
                raise ValueError("archive_limit")
            archive.writestr(path, body)
            files.append(
                {"path": path, "sha256": hashlib.sha256(body).hexdigest(), "byte_count": len(body)}
            )

        for revision in data["tables"]["note_revisions"]:
            name = hashlib.sha256((revision["note_id"] + "/" + revision["id"]).encode()).hexdigest()
            revision["markdown_path"] = f"notes/{name}.md"
            add(revision["markdown_path"], revision["markdown_body"].encode())
        for revision in data["tables"]["source_revisions"]:
            blob_id = conn.scalar(
                select(s.source_revisions.c.original_blob_id).where(
                    s.source_revisions.c.workspace_id == workspace,
                    s.source_revisions.c.id == revision["id"],
                    s.source_revisions.c.source_id == revision["source_id"],
                )
            )
            if not isinstance(blob_id, str):
                raise OSError("original_unavailable")
            body = store.get(workspace, blob_id, limit=revision["byte_count"])
            if (
                len(body) != revision["byte_count"]
                or hashlib.sha256(body).hexdigest() != revision["original_sha256"]
            ):
                raise OSError("original_integrity")
            name = hashlib.sha256(
                (revision["source_id"] + "/" + revision["id"]).encode()
            ).hexdigest()
            extension = (
                "pdf"
                if revision["media_type"] == "application/pdf"
                else "md"
                if revision["filename"].lower().endswith(".md")
                else "txt"
            )
            revision["original_path"] = f"originals/{name}.{extension}"
            add(revision["original_path"], body)
        add("workspace.json", json_bytes(data))
        add(
            "README.txt",
            (
                b"Fieldnotes portable export v1\n"
                b"Read workspace.json for titles, filenames, revisions, annotations and links.\n"
                b"Markdown and originals are mapped there. Generated answers are separate\n"
                b"from authored notes and source quotations. Embeddings can be rebuilt.\n"
                b"This is an open data export; there is no archive import endpoint.\n"
                b"Downloaded copies are outside application deletion control.\n"
            ),
        )
        archive.writestr(
            "manifest.json",
            json_bytes(
                {
                    "schema_version": "fieldnotes.export.v1",
                    "workspace_id": workspace,
                    "captured_at": data["captured_at"],
                    "files": files,
                }
            ),
        )
    if buffer.tell() > ARCHIVE_LIMIT:
        raise ValueError("archive_limit")
    return buffer.getvalue()


def export_one(engine: Engine, config: Settings, workspace: str | None = None) -> bool:
    store = archive_store(config)
    # Cleanup also runs when no active member remains. Downloads enforce expiry immediately.
    with engine.begin() as conn:
        query = select(s.exports).where(
            s.exports.c.blob_id.is_not(None),
            (s.exports.c.status.in_(["revoked", "failed"])) | (s.exports.c.expires_at <= s.now()),
        )
        if workspace:
            query = query.where(s.exports.c.workspace_id == workspace)
        row = conn.execute(query.limit(1).with_for_update(skip_locked=True)).mappings().first()
        if row:
            store.remove(row["workspace_id"], row["blob_id"])
            conn.execute(
                update(s.exports)
                .where(s.exports.c.workspace_id == row["workspace_id"], s.exports.c.id == row["id"])
                .values(
                    blob_id=None,
                    status="expired" if row["expires_at"] <= s.now() else row["status"],
                )
            )
            return True
    # One bounded transaction holds ownership through fsync/publication. A crash rolls it
    # back to queued; the same assigned private object is replaced on the next attempt.
    with (
        engine.connect().execution_options(isolation_level="REPEATABLE READ") as conn,
        conn.begin(),
    ):
        conn.execute(text("SET LOCAL statement_timeout = '15s'"))
        query = select(s.exports).where(
            s.exports.c.status == "queued", s.exports.c.expires_at > s.now()
        )
        if workspace:
            query = query.where(s.exports.c.workspace_id == workspace)
        candidate = conn.execute(query.order_by(s.exports.c.created_at).limit(1)).mappings().first()
        if not candidate:
            return False
        try:
            owner(conn, candidate["actor_id"], candidate["workspace_id"])
        except DomainError:
            conn.execute(
                update(s.exports)
                .where(
                    s.exports.c.workspace_id == candidate["workspace_id"],
                    s.exports.c.id == candidate["id"],
                )
                .values(status="revoked")
            )
            return True
        row = (
            conn.execute(
                select(s.exports)
                .where(
                    s.exports.c.workspace_id == candidate["workspace_id"],
                    s.exports.c.id == candidate["id"],
                )
                .with_for_update()
            )
            .mappings()
            .one()
        )
        if row["status"] != "queued":
            return False
        store.remove(row["workspace_id"], row["blob_id"])
        try:
            body = build_archive(
                conn, row["workspace_id"], row["actor_id"], LocalBlobStore(config.blob_root)
            )
            store.put(row["workspace_id"], row["blob_id"], body)
        except (OSError, ValueError):
            conn.execute(
                update(s.exports)
                .where(s.exports.c.workspace_id == row["workspace_id"], s.exports.c.id == row["id"])
                .values(status="failed", error_code="archive_unavailable")
            )
            return True
        conn.execute(
            update(s.exports)
            .where(s.exports.c.workspace_id == row["workspace_id"], s.exports.c.id == row["id"])
            .values(status="ready", byte_count=len(body), sha256=hashlib.sha256(body).hexdigest())
        )
        return True


def erase_workspace(
    conn: Connection, actor: str, workspace: str, confirmation: str
) -> dict[str, Any]:
    # The content-free owner receipt is accessible after membership revocation, including retries.
    previous = (
        conn.execute(
            select(s.workspace_erasures).where(
                s.workspace_erasures.c.workspace_id == workspace,
                s.workspace_erasures.c.actor_id == actor,
            )
        )
        .mappings()
        .first()
    )
    if previous:
        return erasure_view(previous)
    authorize(conn, actor, workspace)
    if (
        conn.scalar(select(s.workspaces.c.owner_user_id).where(s.workspaces.c.id == workspace))
        != actor
    ):
        raise DomainError(404, "not_found")
    # Acquire every member before the workspace so another member's in-flight
    # mutation can finish without a workspace/member lock inversion.
    conn.execute(
        select(s.memberships.c.user_id)
        .where(s.memberships.c.workspace_id == workspace)
        .order_by(s.memberships.c.user_id)
        .with_for_update()
    ).all()
    owner(conn, actor, workspace)
    name = conn.scalar(select(s.workspaces.c.name).where(s.workspaces.c.id == workspace))
    if confirmation != name:
        raise DomainError(422, "confirmation_mismatch")
    for row in conn.execute(
        select(s.notes.c.id, s.notes.c.current_revision_id).where(
            s.notes.c.workspace_id == workspace, s.notes.c.deleted_at.is_(None)
        )
    ).all():
        delete_note(conn, actor, workspace, row.id, f'"{row.current_revision_id}"')
    for row in conn.execute(
        select(s.sources.c.id, s.sources.c.current_revision_id).where(
            s.sources.c.workspace_id == workspace, s.sources.c.deleted_at.is_(None)
        )
    ).all():
        delete_source(conn, actor, workspace, row.id, f'"{row.current_revision_id}"')
    for table in (s.collections, s.tags, s.search_snapshots):
        conn.execute(delete(table).where(table.c.workspace_id == workspace))
    conn.execute(
        update(s.workspaces).where(s.workspaces.c.id == workspace).values(name="", ai_enabled=False)
    )
    conn.execute(
        update(s.memberships)
        .where(s.memberships.c.workspace_id == workspace)
        .values(status="revoked")
    )
    conn.execute(
        insert(s.workspace_erasures).values(
            workspace_id=workspace, actor_id=actor, requested_at=s.now()
        )
    )
    return {
        "workspace_id": workspace,
        "status": "pending",
        "requested_at": s.now(),
        "completed_at": None,
    }


def erasure_view(row: Any) -> dict[str, Any]:
    return {
        "workspace_id": row["workspace_id"],
        "status": "complete" if row["completed_at"] else "pending",
        "requested_at": row["requested_at"],
        "completed_at": row["completed_at"],
    }


def erasure_status(conn: Connection, actor: str) -> dict[str, Any]:
    account = (
        conn.execute(select(s.account_erasures).where(s.account_erasures.c.user_id == actor))
        .mappings()
        .first()
    )
    rows = (
        conn.execute(select(s.workspace_erasures).where(s.workspace_erasures.c.actor_id == actor))
        .mappings()
        .all()
    )
    return {
        "account": None
        if account is None
        else {
            "status": "complete" if account["completed_at"] else "pending",
            "requested_at": account["requested_at"],
            "completed_at": account["completed_at"],
        },
        "workspaces": [erasure_view(row) for row in rows],
    }


def erase_account(
    conn: Connection, actor: str, sid: str | None, confirmation: str
) -> dict[str, Any]:
    conn.execute(select(s.users.c.id).where(s.users.c.id == actor).with_for_update()).one()
    if conn.scalar(
        select(s.account_erasures.c.user_id).where(s.account_erasures.c.user_id == actor)
    ):
        return erasure_status(conn, actor)
    if confirmation != "DELETE MY ACCOUNT":
        raise DomainError(422, "confirmation_mismatch")
    owned = conn.execute(
        select(s.workspaces.c.id, s.workspaces.c.name)
        .where(s.workspaces.c.owner_user_id == actor)
        .order_by(s.workspaces.c.id)
    ).all()
    for space in owned:
        erase_workspace(conn, actor, space.id, space.name)
    conn.execute(
        update(s.memberships).where(s.memberships.c.user_id == actor).values(status="revoked")
    )
    conn.execute(delete(s.sessions).where(s.sessions.c.user_id == actor, s.sessions.c.id != sid))
    conn.execute(update(s.users).where(s.users.c.id == actor).values(display_name=""))
    conn.execute(delete(s.user_provider_keys).where(s.user_provider_keys.c.user_id == actor))
    conn.execute(
        update(s.password_accounts)
        .where(s.password_accounts.c.user_id == actor)
        .values(password_hash="", status="closed")
    )
    conn.execute(insert(s.account_erasures).values(user_id=actor, requested_at=s.now()))
    return erasure_status(conn, actor)


def erasure_one(engine: Engine, config: Settings, workspace: str | None = None) -> bool:
    with engine.begin() as conn:
        query = select(s.workspace_erasures).where(s.workspace_erasures.c.completed_at.is_(None))
        if workspace:
            query = query.where(s.workspace_erasures.c.workspace_id == workspace)
        jobs = (
            conn.execute(query.order_by(s.workspace_erasures.c.requested_at).limit(20))
            .mappings()
            .all()
        )
        for job in jobs:
            space = job["workspace_id"]
            conn.execute(
                select(s.workspaces.c.id).where(s.workspaces.c.id == space).with_for_update()
            ).one()
            pending_notes = conn.scalar(
                select(func.count())
                .select_from(s.note_deletions)
                .where(
                    s.note_deletions.c.workspace_id == space,
                    s.note_deletions.c.completed_at.is_(None),
                )
            )
            pending_sources = conn.scalar(
                select(func.count())
                .select_from(s.source_jobs)
                .where(
                    s.source_jobs.c.workspace_id == space,
                    s.source_jobs.c.kind == "cleanup",
                    s.source_jobs.c.status != "succeeded",
                )
            )
            if pending_notes or pending_sources:
                continue
            for store in (LocalBlobStore(config.blob_root), archive_store(config)):
                for blob_id, _ in store.objects(space):
                    store.remove(space, blob_id)
            conn.execute(
                update(s.exports).where(s.exports.c.workspace_id == space).values(blob_id=None)
            )
            conn.execute(
                update(s.workspace_erasures)
                .where(
                    s.workspace_erasures.c.workspace_id == space,
                    s.workspace_erasures.c.completed_at.is_(None),
                )
                .values(completed_at=s.now())
            )
            return True
        accounts = (
            conn.execute(
                select(s.account_erasures.c.user_id).where(
                    s.account_erasures.c.completed_at.is_(None)
                )
            )
            .scalars()
            .all()
        )
        for actor in accounts:
            pending = conn.scalar(
                select(func.count())
                .select_from(s.workspace_erasures)
                .where(
                    s.workspace_erasures.c.actor_id == actor,
                    s.workspace_erasures.c.completed_at.is_(None),
                )
            )
            pending_exports = conn.scalar(
                select(func.count())
                .select_from(s.exports)
                .where(s.exports.c.actor_id == actor, s.exports.c.blob_id.is_not(None))
            )
            if not pending and not pending_exports:
                conn.execute(
                    update(s.account_erasures)
                    .where(s.account_erasures.c.user_id == actor)
                    .values(completed_at=s.now())
                )
                return True
    return False


def settings_view(conn: Connection, actor: str, workspace: str, config: Settings) -> dict[str, Any]:
    lock_workspace(conn, actor, workspace)
    space = (
        conn.execute(select(s.workspaces).where(s.workspaces.c.id == workspace)).mappings().one()
    )

    def count(table: Table) -> int:
        return int(
            conn.scalar(
                select(func.count())
                .select_from(table)
                .where(table.c.workspace_id == workspace, table.c.deleted_at.is_(None))
            )
            or 0
        )

    storage = conn.scalar(
        select(func.coalesce(func.sum(s.source_revisions.c.byte_count), 0)).where(
            s.source_revisions.c.workspace_id == workspace
        )
    )
    return {
        "workspace_id": workspace,
        "workspace_name": space["name"],
        "owner": space["owner_user_id"] == actor,
        "guest": bool(
            conn.scalar(select(s.guest_access.c.user_id).where(s.guest_access.c.user_id == actor))
        ),
        "ai_enabled": space["ai_enabled"],
        "notes": count(s.notes),
        "sources": count(s.sources),
        "storage_bytes": storage,
        "storage_limit": config.source_workspace_bytes,
        "upload_limit": config.upload_max_bytes,
        "pending_import_limit": config.source_pending_limit,
        "embedding_backend": config.embedding_backend,
        "answers": answers.usage(conn, workspace, config, actor),
        "export_limit": ARCHIVE_LIMIT,
        "export_retention_hours": 24,
        "external_processing": config.answer_backend == "groq",
    }
