import json
from typing import Any

from sqlalchemy import Connection, and_, delete, func, insert, literal, select, update

from fieldnotes.config import Settings
from fieldnotes.domain.access import DomainError
from fieldnotes.domain.annotations import hide_source
from fieldnotes.domain.organization import check_revision, lock_workspace
from fieldnotes.domain.source_links import hide_endpoint
from fieldnotes.ingestion.text import canonicalize, digest
from fieldnotes.persistence.schema import (
    now,
    source_changes,
    source_collections,
    source_generations,
    source_imports,
    source_jobs,
    source_revisions,
    source_tags,
    sources,
    uid,
)
from fieldnotes.providers.blobs import LocalBlobStore
from fieldnotes.retrieval.indexing import indexed
from fieldnotes.retrieval.status import semantic_ready

ACTIVE_JOBS = ["queued", "running", "retry_wait"]
STATE_LABELS = {
    "ready": "Ready · keyword search",
    "queued": "Waiting to process",
    "extracting": "Preparing reader text",
    "readable_pending_index": "Readable · search indexing pending",
    "failed": "Processing failed",
    "retry_wait": "Waiting to retry",
    "cancelled": "Processing cancelled",
}
TERMINAL_ERRORS = {
    "original_mismatch",
    "encrypted_pdf",
    "ocr_required",
    "corrupt_pdf",
    "pdf_page_limit",
    "pdf_text_limit",
    "parser_output_invalid",
}
WARNING_LABELS = {
    "unmapped_text": "Some PDF characters could not be mapped. Check them in the original.",
    "layout_review": (
        "PDF text may change reading order, spacing or table "
        "relationships. Check the original when interpreting a passage."
    ),
    "partial_text": (
        "Some pages have no extracted text. They may be blank or need OCR; OCR is not available."
    ),
}
ERRORS = {
    "encrypted_pdf": "This PDF is encrypted. Upload an unencrypted, accessible copy.",
    "ocr_required": (
        "Too little readable text was found. This PDF may need OCR, which is not available."
    ),
    "corrupt_pdf": "This PDF could not be read safely. Try exporting a new text-based PDF.",
    "pdf_page_limit": "This PDF exceeds the 200-page limit. Split it into smaller files.",
    "pdf_text_limit": "Extracted PDF text exceeds the reader limit. Upload a shorter document.",
    "pdf_resource_limit": "PDF processing reached a resource limit. Try a simpler or smaller PDF.",
    "parser_unavailable": (
        "The restricted PDF parser is unavailable. The worker will retry within its attempt limit."
    ),
    "extraction_timeout": "PDF processing exceeded its time limit. Try a simpler or smaller PDF.",
    "parser_output_invalid": "PDF extraction could not be validated. Try a new text-based copy.",
    "original_unavailable": "Original unavailable. The worker will retry within its attempt limit.",
    "original_mismatch": "Original integrity check failed. Delete this source and upload it again.",
    "attempts_exhausted": "Automatic attempts exhausted. Check local storage before retrying.",
    "access_revoked": "Workspace access changed before publication.",
    "cancelled": "Processing was cancelled.",
    "source_superseded": "A newer source revision superseded this work.",
    "invalid_text": "The original is no longer valid UTF-8 text.",
}


def source_query(workspace: str, profile: str | None = None) -> Any:
    return (
        select(
            sources,
            semantic_ready(
                "source",
                sources.c.workspace_id,
                sources.c.id,
                sources.c.active_generation_id,
                profile,
            ).label("semantic_ready"),
            literal(profile).label("embedding_profile_id"),
            indexed(
                sources.c.workspace_id, sources.c.id, sources.c.active_generation_id, "source"
            ).label("lexical_ready"),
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
                source_jobs.c.id == sources.c.current_job_id,
            ),
        )
        .where(sources.c.workspace_id == workspace, sources.c.deleted_at.is_(None))
    )


def source_summary(row: Any) -> dict[str, Any]:
    result = dict(row)
    result.pop("deleted_at", None)
    result["state_label"] = STATE_LABELS[result["processing_state"]]
    result["processing"] = result["job_status"] in ACTIVE_JOBS
    if result["active_generation_id"] and result["processing"]:
        result["state_label"] = "Updating · " + result["state_label"]
    result["can_retry"] = (
        result["job_status"] in {"failed", "cancelled"}
        and result["error_code"] not in TERMINAL_ERRORS
    )
    result["error_message"] = ERRORS.get(result["error_code"])
    result["lexical_ready"] = bool(result["lexical_ready"])
    result["semantic_ready"] = bool(result["semantic_ready"])
    return result


def read_source(
    conn: Connection, workspace: str, source_id: str, profile: str | None = None
) -> dict[str, Any]:
    row = (
        conn.execute(source_query(workspace, profile).where(sources.c.id == source_id))
        .mappings()
        .first()
    )
    if row is None:
        raise DomainError(404, "not_found")
    return source_summary(row)


def validate_upload(
    settings: Settings, title: str, filename: str, media_type: str, data: bytes
) -> tuple[str, bool]:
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
    media_type = media_type.split(";")[0].strip().lower()
    is_pdf = extension == "pdf"
    compatible = (
        {"", "application/octet-stream", "application/pdf"}
        if is_pdf
        else {"", "text/plain", "text/markdown", "text/x-markdown", "application/octet-stream"}
    )
    if extension not in {"txt", "md", "pdf"} or media_type not in compatible:
        raise DomainError(415, "unsupported_type")
    if len(data) > settings.upload_max_bytes:
        raise DomainError(413, "upload_too_large")
    if is_pdf:
        if not data.startswith(b"%PDF-"):
            raise DomainError(415, "unsupported_type")
    else:
        canonicalize(data, settings.source_max_chars)
    return extension, is_pdf


def check_capacity(
    conn: Connection, settings: Settings, workspace: str, byte_count: int, excluding_job: str = ""
) -> None:
    pending = (
        conn.scalar(
            select(func.count())
            .select_from(source_jobs)
            .where(
                source_jobs.c.workspace_id == workspace,
                source_jobs.c.kind == "ingest",
                source_jobs.c.status.in_(ACTIVE_JOBS),
                source_jobs.c.id != excluding_job,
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
    if used + byte_count > settings.source_workspace_bytes:
        raise DomainError(409, "source_storage_limit")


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
    extension, is_pdf = validate_upload(settings, title, filename, media_type, data)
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
    check_capacity(conn, settings, workspace, len(data))
    source_id, revision_id, blob_id, job_id, timestamp = uid(), uid(), uid(), uid(), now()
    # The bounded local write and commit share the workspace lock with orphan
    # sweeping. An uploaded object with a rolled-back transaction is reclaimed later.
    store.put(workspace, blob_id, data)
    conn.execute(
        insert(sources).values(
            workspace_id=workspace,
            id=source_id,
            title=title,
            kind="pdf" if is_pdf else "markdown" if extension == "md" else "text",
            metadata_revision=uid(),
            current_revision_id=revision_id,
            current_job_id=job_id,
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
            media_type="application/pdf"
            if is_pdf
            else "text/markdown"
            if extension == "md"
            else "text/plain",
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
    hide_source(conn, workspace, source_id)
    hide_endpoint(conn, workspace, "source", source_id)
    for table in (source_collections, source_tags):
        conn.execute(
            delete(table).where(table.c.workspace_id == workspace, table.c.source_id == source_id)
        )
    conn.execute(
        update(sources)
        .where(sources.c.workspace_id == workspace, sources.c.id == source_id)
        .values(
            title="",
            current_revision_id=None,
            active_generation_id=None,
            current_job_id=None,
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
    page_number: int | None = None,
) -> dict[str, Any]:
    source = read_source(conn, workspace, source_id)
    generation_id = generation_id or source["active_generation_id"]
    row = (
        conn.execute(
            select(
                source_generations,
                source_revisions.c.filename,
                source_revisions.c.media_type,
                source_revisions.c.original_sha256,
            )
            .join(
                source_revisions,
                (source_revisions.c.workspace_id == source_generations.c.workspace_id)
                & (source_revisions.c.source_id == source_generations.c.source_id)
                & (source_revisions.c.id == source_generations.c.revision_id),
            )
            .where(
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
    pages = row["page_map"]
    page = None
    if pages:
        number = page_number or 1
        if number > len(pages):
            raise DomainError(416, "range_unavailable")
        page = pages[number - 1]
        start = max(start, page["start_char"])
    elif page_number is not None:
        raise DomainError(416, "range_unavailable")
    range_end = page["end_char"] if page else row["canonical_length"]
    if start > range_end:
        raise DomainError(416, "range_unavailable")
    end = min(start + limit, range_end)
    return {
        "filename": row["filename"],
        "media_type": row["media_type"],
        "original_sha256": row["original_sha256"],
        "generation_id": row["id"],
        "revision_id": row["revision_id"],
        "canonical_sha256": row["canonical_sha256"],
        "normalization_version": row["normalization_version"],
        "text": row["canonical_text"][start:end],
        "start_char": start,
        "end_char": end,
        "total_chars": row["canonical_length"],
        "has_more": end < range_end,
        "pages": pages,
        "page_number": page["page"] if page else None,
        "page_start_char": page["start_char"] if page else 0,
        "warnings": [WARNING_LABELS[code] for code in row["extraction_warnings"]],
    }


def change_source(
    conn: Connection,
    store: LocalBlobStore,
    settings: Settings,
    actor: str,
    workspace: str,
    source_id: str,
    expected: str | None,
    key: str | None,
    replacement: tuple[str, str, bytes] | None = None,
) -> dict[str, Any]:
    lock_workspace(conn, actor, workspace)
    source = read_source(conn, workspace, source_id)
    if not key:
        raise DomainError(400, "idempotency_key_required")
    fingerprint = digest(
        json.dumps(
            [
                source_id,
                expected,
                "replace" if replacement else "reprocess",
                [replacement[0], replacement[1], digest(replacement[2])] if replacement else None,
            ]
        ).encode()
    )
    previous = (
        conn.execute(
            select(source_changes).where(
                source_changes.c.workspace_id == workspace,
                source_changes.c.actor_id == actor,
                source_changes.c.key == key,
            )
        )
        .mappings()
        .first()
    )
    if previous:
        if previous["payload_hash"] != fingerprint:
            raise DomainError(409, "idempotency_conflict")
        return source
    check_revision(source["current_revision_id"], expected)
    if not replacement and source["processing"]:
        raise DomainError(409, "source_processing")
    revision_id, job_id, timestamp = source["current_revision_id"], uid(), now()
    kind = source["kind"]
    if replacement:
        filename, media_type, data = replacement
        extension, is_pdf = validate_upload(settings, source["title"], filename, media_type, data)
        check_capacity(conn, settings, workspace, len(data), source["job_id"])
        revision_id, blob_id = uid(), uid()
        store.put(workspace, blob_id, data)
        kind = "pdf" if is_pdf else "markdown" if extension == "md" else "text"
        conn.execute(
            insert(source_revisions).values(
                workspace_id=workspace,
                source_id=source_id,
                id=revision_id,
                original_blob_id=blob_id,
                original_sha256=digest(data),
                byte_count=len(data),
                filename=filename,
                media_type="application/pdf"
                if is_pdf
                else "text/markdown"
                if extension == "md"
                else "text/plain",
                created_by=actor,
                captured_at=timestamp,
            )
        )
    else:
        check_capacity(conn, settings, workspace, 0)
    conn.execute(
        update(source_jobs)
        .where(
            source_jobs.c.workspace_id == workspace,
            source_jobs.c.id == source["job_id"],
            source_jobs.c.status.in_(ACTIVE_JOBS),
        )
        .values(
            status="cancelled",
            lease_token=None,
            lease_expires_at=None,
            error_code="source_superseded",
            completed_at=timestamp,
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
        update(sources)
        .where(sources.c.workspace_id == workspace, sources.c.id == source_id)
        .values(
            current_revision_id=revision_id,
            current_job_id=job_id,
            kind=kind,
            processing_state="queued",
            updated_at=timestamp,
        )
    )
    conn.execute(
        insert(source_changes).values(
            workspace_id=workspace,
            actor_id=actor,
            key=key,
            payload_hash=fingerprint,
            source_id=source_id,
        )
    )
    return read_source(conn, workspace, source_id)
