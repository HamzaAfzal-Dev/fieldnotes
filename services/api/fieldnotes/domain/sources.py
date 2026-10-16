import json
from typing import Any

from sqlalchemy import Connection, and_, func, insert, select, update

from fieldnotes.config import Settings
from fieldnotes.domain.access import DomainError
from fieldnotes.domain.organization import check_revision, lock_workspace
from fieldnotes.ingestion.text import canonicalize, digest
from fieldnotes.persistence.schema import (
    now,
    source_generations,
    source_imports,
    source_jobs,
    source_revisions,
    sources,
    uid,
)
from fieldnotes.providers.blobs import LocalBlobStore

ACTIVE_JOBS = ["queued", "running", "retry_wait"]
STATE_LABELS = {
    "queued": "Waiting to process",
    "extracting": "Preparing reader text",
    "readable_pending_index": "Readable · search indexing pending",
    "failed": "Processing failed",
    "retry_wait": "Waiting to retry",
    "cancelled": "Processing cancelled",
}
ERRORS = {
    "original_unavailable": "Original unavailable. The worker will retry within its attempt limit.",
    "original_mismatch": "Original integrity check failed. Delete this source and upload it again.",
    "attempts_exhausted": "Automatic attempts exhausted. Check local storage before retrying.",
    "access_revoked": "Workspace access changed before publication.",
    "cancelled": "Processing was cancelled.",
    "source_superseded": "A newer source revision superseded this work.",
    "invalid_text": "The original is no longer valid UTF-8 text.",
}


def source_query(workspace: str) -> Any:
    return (
        select(
            sources,
            source_revisions.c.filename,
            source_revisions.c.byte_count,
            source_revisions.c.original_sha256,
            source_revisions.c.captured_at,
            source_jobs.c.id.label("job_id"),
            source_jobs.c.status.label("job_status"),
            source_jobs.c.error_code,
        )
        .join(
            source_revisions,
            and_(
                sources.c.workspace_id == source_revisions.c.workspace_id,
                sources.c.id == source_revisions.c.source_id,
                sources.c.current_revision_id == source_revisions.c.id,
            ),
        )
        .join(
            source_jobs,
            and_(
                sources.c.workspace_id == source_jobs.c.workspace_id,
                sources.c.id == source_jobs.c.source_id,
                source_jobs.c.kind == "ingest",
            ),
        )
        .where(sources.c.workspace_id == workspace, sources.c.deleted_at.is_(None))
    )


def source_summary(row: Any) -> dict[str, Any]:
    result = dict(row)
    result.pop("deleted_at", None)
    result["state_label"] = STATE_LABELS[result["processing_state"]]
    result["processing"] = result["job_status"] in ACTIVE_JOBS
    result["can_retry"] = (
        result["job_status"] in {"failed", "cancelled"}
        and result["error_code"] != "original_mismatch"
    )
    result["error_message"] = ERRORS.get(result["error_code"])
    result["lexical_ready"] = False
    result["semantic_ready"] = False
    return result


def read_source(conn: Connection, workspace: str, source_id: str) -> dict[str, Any]:
    row = conn.execute(source_query(workspace).where(sources.c.id == source_id)).mappings().first()
    if row is None:
        raise DomainError(404, "not_found")
    return source_summary(row)


def admit_source(
    conn: Connection,
    store: LocalBlobStore,
    settings: Settings,
    actor: str,
    workspace: str,
    title: str,
    filename: str,
    media_type: str,
    data: bytes,
    key: str | None,
) -> dict[str, Any]:
    lock_workspace(conn, actor, workspace)
    if not key:
        raise DomainError(400, "idempotency_key_required")
    if (
        not title.strip()
        or len(title) > 300
        or not filename
        or len(filename) > 255
        or any(char in filename for char in "/\\")
        or any(ord(char) < 32 for char in filename)
    ):
        raise DomainError(422, "invalid_source_metadata")
    extension = filename.lower().rsplit(".", 1)[-1]
    if extension not in {"txt", "md"} or media_type not in {
        "",
        "text/plain",
        "text/markdown",
        "text/x-markdown",
        "application/octet-stream",
    }:
        raise DomainError(415, "unsupported_type")
    if len(data) > settings.upload_max_bytes:
        raise DomainError(413, "upload_too_large")
    canonicalize(data, settings.source_max_chars)
    fingerprint = digest(json.dumps([title, filename, digest(data)], ensure_ascii=False).encode())
    previous = (
        conn.execute(
            select(source_imports).where(
                source_imports.c.workspace_id == workspace,
                source_imports.c.actor_id == actor,
                source_imports.c.key == key,
            )
        )
        .mappings()
        .first()
    )
    if previous:
        if previous["payload_hash"] != fingerprint:
            raise DomainError(409, "idempotency_conflict")
        return read_source(conn, workspace, previous["source_id"])
    pending = (
        conn.scalar(
            select(func.count())
            .select_from(source_jobs)
            .where(
                source_jobs.c.workspace_id == workspace,
                source_jobs.c.kind == "ingest",
                source_jobs.c.status.in_(ACTIVE_JOBS),
            )
        )
        or 0
    )
    used = (
        conn.scalar(
            select(func.coalesce(func.sum(source_revisions.c.byte_count), 0)).where(
                source_revisions.c.workspace_id == workspace
            )
        )
        or 0
    )
    if pending >= settings.source_pending_limit:
        raise DomainError(429, "import_queue_full")
    if used + len(data) > settings.source_workspace_bytes:
        raise DomainError(409, "source_storage_limit")
    source_id, revision_id, blob_id, job_id, timestamp = uid(), uid(), uid(), uid(), now()
    # The bounded local write and commit share the workspace lock with orphan
    # sweeping. An uploaded object with a rolled-back transaction is reclaimed later.
    store.put(workspace, blob_id, data)
    conn.execute(
        insert(sources).values(
            workspace_id=workspace,
            id=source_id,
            title=title,
            kind="markdown" if extension == "md" else "text",
            metadata_revision=uid(),
            current_revision_id=revision_id,
            processing_state="queued",
            created_at=timestamp,
            updated_at=timestamp,
        )
    )
    conn.execute(
        insert(source_revisions).values(
            workspace_id=workspace,
            source_id=source_id,
            id=revision_id,
            original_blob_id=blob_id,
            original_sha256=digest(data),
            byte_count=len(data),
            filename=filename,
            media_type="text/markdown" if extension == "md" else "text/plain",
            created_by=actor,
            captured_at=timestamp,
        )
    )
    conn.execute(
        insert(source_jobs).values(
            workspace_id=workspace,
            id=job_id,
            source_id=source_id,
            revision_id=revision_id,
            cutoff_revision_id=revision_id,
            actor_id=actor,
            kind="ingest",
            status="queued",
            next_attempt_at=timestamp,
            created_at=timestamp,
        )
    )
    conn.execute(
        insert(source_imports).values(
            workspace_id=workspace,
            actor_id=actor,
            key=key,
            payload_hash=fingerprint,
            source_id=source_id,
        )
    )
    return read_source(conn, workspace, source_id)


def job_summary(conn: Connection, workspace: str, job_id: str) -> dict[str, Any]:
    row = (
        conn.execute(
            select(source_jobs).where(
                source_jobs.c.workspace_id == workspace, source_jobs.c.id == job_id
            )
        )
        .mappings()
        .first()
    )
    if row is None:
        raise DomainError(404, "not_found")
    if row["kind"] == "ingest":
        read_source(conn, workspace, row["source_id"])
    return {
        key: row[key]
        for key in [
            "id",
            "source_id",
            "kind",
            "status",
            "attempt_count",
            "next_attempt_at",
            "error_code",
            "created_at",
            "completed_at",
        ]
    } | {"error_message": ERRORS.get(row["error_code"])}


def source_deletion_status(conn: Connection, workspace: str, job_id: str) -> dict[str, Any]:
    job = job_summary(conn, workspace, job_id)
    if job["kind"] != "cleanup":
        raise DomainError(404, "not_found")
    return {
        "id": job["id"],
        "source_id": job["source_id"],
        "target_type": "source",
        "status": "complete" if job["status"] == "succeeded" else "pending",
        "requested_at": job["created_at"],
        "completed_at": job["completed_at"],
    }


def delete_source(
    conn: Connection, actor: str, workspace: str, source_id: str, expected: str | None
) -> dict[str, Any]:
    lock_workspace(conn, actor, workspace)
    row = (
        conn.execute(
            select(sources)
            .where(sources.c.workspace_id == workspace, sources.c.id == source_id)
            .with_for_update()
        )
        .mappings()
        .first()
    )
    if row is None:
        raise DomainError(404, "not_found")
    previous = (
        conn.execute(
            select(source_jobs).where(
                source_jobs.c.workspace_id == workspace,
                source_jobs.c.source_id == source_id,
                source_jobs.c.kind == "cleanup",
            )
        )
        .mappings()
        .first()
    )
    check_revision(
        previous["cutoff_revision_id"] if previous else row["current_revision_id"], expected
    )
    if previous:
        return source_deletion_status(conn, workspace, previous["id"])
    timestamp, job_id = now(), uid()
    conn.execute(
        update(sources)
        .where(sources.c.workspace_id == workspace, sources.c.id == source_id)
        .values(
            title="",
            current_revision_id=None,
            active_generation_id=None,
            processing_state="deleted",
            deleted_at=timestamp,
        )
    )
    conn.execute(
        update(source_jobs)
        .where(
            source_jobs.c.workspace_id == workspace,
            source_jobs.c.source_id == source_id,
            source_jobs.c.kind == "ingest",
        )
        .values(status="cancelled", lease_token=None, lease_expires_at=None, error_code="cancelled")
    )
    conn.execute(
        insert(source_jobs).values(
            workspace_id=workspace,
            id=job_id,
            source_id=source_id,
            revision_id=row["current_revision_id"],
            cutoff_revision_id=row["current_revision_id"],
            actor_id=actor,
            kind="cleanup",
            status="queued",
            next_attempt_at=timestamp,
            created_at=timestamp,
        )
    )
    return source_deletion_status(conn, workspace, job_id)


def change_processing(
    conn: Connection, actor: str, workspace: str, source_id: str, retry: bool, pending_limit: int
) -> dict[str, Any]:
    lock_workspace(conn, actor, workspace)
    source = read_source(conn, workspace, source_id)
    if retry and source["job_status"] in ACTIVE_JOBS:
        return source
    if retry and not source["can_retry"]:
        raise DomainError(409, "source_not_retryable")
    if not retry and not source["processing"]:
        return source
    if retry:
        count = (
            conn.scalar(
                select(func.count())
                .select_from(source_jobs)
                .where(
                    source_jobs.c.workspace_id == workspace,
                    source_jobs.c.kind == "ingest",
                    source_jobs.c.status.in_(ACTIVE_JOBS),
                )
            )
            or 0
        )
        if count >= pending_limit:
            raise DomainError(429, "import_queue_full")
    conn.execute(
        update(source_jobs)
        .where(source_jobs.c.workspace_id == workspace, source_jobs.c.id == source["job_id"])
        .values(
            status="queued" if retry else "cancelled",
            lease_token=None,
            lease_expires_at=None,
            next_attempt_at=now(),
            completed_at=None,
            error_code=None if retry else "cancelled",
            **({"attempt_count": 0} if retry else {}),
        )
    )
    conn.execute(
        update(sources)
        .where(sources.c.workspace_id == workspace, sources.c.id == source_id)
        .values(processing_state="queued" if retry else "cancelled", updated_at=now())
    )
    return read_source(conn, workspace, source_id)


def read_text(
    conn: Connection,
    workspace: str,
    source_id: str,
    generation_id: str | None,
    start: int,
    limit: int,
) -> dict[str, Any]:
    source = read_source(conn, workspace, source_id)
    generation_id = generation_id or source["active_generation_id"]
    row = (
        conn.execute(
            select(source_generations).where(
                source_generations.c.workspace_id == workspace,
                source_generations.c.source_id == source_id,
                source_generations.c.id == generation_id,
            )
        )
        .mappings()
        .first()
    )
    if row is None:
        raise DomainError(404, "not_found")
    if start > row["canonical_length"]:
        raise DomainError(416, "range_unavailable")
    end = min(start + limit, row["canonical_length"])
    return {
        "generation_id": row["id"],
        "revision_id": row["revision_id"],
        "canonical_sha256": row["canonical_sha256"],
        "normalization_version": row["normalization_version"],
        "text": row["canonical_text"][start:end],
        "start_char": start,
        "end_char": end,
        "total_chars": row["canonical_length"],
        "has_more": end < row["canonical_length"],
    }
