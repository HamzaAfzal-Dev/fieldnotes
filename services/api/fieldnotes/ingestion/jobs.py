"""Database leases and fenced publication for bounded text originals."""

from datetime import timedelta
from typing import Any

from sqlalchemy import Connection, Engine, insert, or_, select, text, update

from fieldnotes.config import Settings
from fieldnotes.domain.access import DomainError, authorize
from fieldnotes.domain.sources import ACTIVE_JOBS
from fieldnotes.ingestion.pdf import database_scope, discard_container, extract_pdf
from fieldnotes.ingestion.pdf_contract import Extraction, ParserFailure
from fieldnotes.ingestion.text import NORMALIZATION, PIPELINE, canonicalize, digest
from fieldnotes.persistence.schema import (
    now,
    source_generations,
    source_jobs,
    source_revisions,
    sources,
    uid,
    workspaces,
)
from fieldnotes.providers.blobs import LocalBlobStore
from fieldnotes.retrieval.indexing import publish_index

LEASE_SECONDS = 30
MAX_ATTEMPTS = 3


def eligible(job: Any) -> bool:
    return (
        job["status"] in ACTIVE_JOBS
        and job["next_attempt_at"] <= now()
        and (job["status"] != "running" or job["lease_expires_at"] <= now())
    )


def lock_context(conn: Connection, snapshot: Any) -> tuple[Any, Any]:
    # Ingest follows the same membership -> workspace -> source -> job order as
    # web mutations. Already-authorized erasure must finish after revocation too.
    denied = False
    if snapshot["kind"] == "ingest":
        try:
            authorize(conn, snapshot["actor_id"], snapshot["workspace_id"])
        except DomainError:
            denied = True
    conn.execute(
        select(workspaces.c.id).where(workspaces.c.id == snapshot["workspace_id"]).with_for_update()
    ).one()
    source = (
        conn.execute(
            select(sources)
            .where(
                sources.c.workspace_id == snapshot["workspace_id"],
                sources.c.id == snapshot["source_id"],
            )
            .with_for_update()
        )
        .mappings()
        .one()
    )
    job = (
        conn.execute(
            select(source_jobs)
            .where(
                source_jobs.c.workspace_id == snapshot["workspace_id"],
                source_jobs.c.id == snapshot["id"],
            )
            .with_for_update()
        )
        .mappings()
        .one()
    )
    return source, {**job, "access_denied": denied}


def settle(conn: Connection, job: Any, status: str, code: str | None = None) -> None:
    conn.execute(
        update(source_jobs)
        .where(source_jobs.c.workspace_id == job["workspace_id"], source_jobs.c.id == job["id"])
        .values(
            status=status,
            lease_token=None,
            lease_expires_at=None,
            error_code=code,
            completed_at=now() if status in {"succeeded", "failed", "cancelled"} else None,
        )
    )
    if job["kind"] == "ingest":
        conn.execute(
            update(sources)
            .where(
                sources.c.workspace_id == job["workspace_id"],
                sources.c.id == job["source_id"],
                sources.c.deleted_at.is_(None),
                sources.c.current_job_id == job["id"],
            )
            .values(
                processing_state=status if status != "succeeded" else "readable_pending_index",
                updated_at=now(),
            )
        )


def current(source: Any, job: Any) -> bool:
    return (
        not job["access_denied"]
        and source["deleted_at"] is None
        and source["current_revision_id"] == job["revision_id"]
        and source["current_job_id"] == job["id"]
    )


def claim(engine: Engine, workspace: str | None = None) -> dict[str, Any] | None:
    with engine.connect() as conn:
        query = (
            select(source_jobs)
            .where(
                source_jobs.c.status.in_(ACTIVE_JOBS),
                source_jobs.c.next_attempt_at <= now(),
                or_(source_jobs.c.status != "running", source_jobs.c.lease_expires_at <= now()),
            )
            .order_by(source_jobs.c.next_attempt_at, source_jobs.c.id)
            .limit(20)
        )
        if workspace:
            query = query.where(source_jobs.c.workspace_id == workspace)
        candidates = conn.execute(query).mappings().all()
    for candidate in candidates:
        with engine.begin() as conn:
            source, job = lock_context(conn, candidate)
            if not eligible(job):
                continue
            if job["kind"] == "ingest" and not current(source, job):
                settle(
                    conn,
                    job,
                    "cancelled",
                    "access_revoked" if job["access_denied"] else "source_superseded",
                )
                continue
            if job["kind"] == "cleanup" and source["deleted_at"] is None:
                settle(conn, job, "cancelled", "cancelled")
                continue
            # Erasure retries remain eligible indefinitely; read-only ingestion has
            # a finite automatic budget. The job never stores a private file body.
            if job["kind"] == "ingest" and job["attempt_count"] >= MAX_ATTEMPTS:
                settle(conn, job, "failed", "attempts_exhausted")
                continue
            token, expiry = uid(), now() + timedelta(seconds=LEASE_SECONDS)
            conn.execute(
                update(source_jobs)
                .where(
                    source_jobs.c.workspace_id == job["workspace_id"], source_jobs.c.id == job["id"]
                )
                .values(
                    status="running",
                    lease_token=token,
                    lease_expires_at=expiry,
                    attempt_count=job["attempt_count"] + 1,
                    error_code=None,
                )
            )
            if job["kind"] == "ingest":
                conn.execute(
                    update(sources)
                    .where(
                        sources.c.workspace_id == job["workspace_id"],
                        sources.c.id == job["source_id"],
                    )
                    .values(processing_state="extracting", updated_at=now())
                )
            revision = (
                conn.execute(
                    select(source_revisions).where(
                        source_revisions.c.workspace_id == job["workspace_id"],
                        source_revisions.c.source_id == job["source_id"],
                        source_revisions.c.id == job["revision_id"],
                    )
                )
                .mappings()
                .one()
            )
            return {
                **job,
                "lease_token": token,
                "lease_expires_at": expiry,
                "attempt_count": job["attempt_count"] + 1,
                "status": "running",
                "original_blob_id": revision["original_blob_id"],
                "byte_count": revision["byte_count"],
                "original_sha256": revision["original_sha256"],
                "kind_source": "pdf" if revision["media_type"] == "application/pdf" else "text",
                "originals": list(
                    conn.scalars(
                        select(source_revisions.c.original_blob_id).where(
                            source_revisions.c.workspace_id == job["workspace_id"],
                            source_revisions.c.source_id == job["source_id"],
                        )
                    )
                )
                if job["kind"] == "cleanup"
                else [],
            }
    return None


def owns(job: Any, lease: Any) -> bool:
    return bool(
        job["status"] == "running"
        and job["lease_token"] == lease["lease_token"]
        and job["lease_expires_at"] > now()
    )


def publish(conn: Connection, lease: dict[str, Any], canonical: str | Extraction) -> bool:
    result = (
        canonical
        if isinstance(canonical, Extraction)
        else Extraction(canonical, PIPELINE, NORMALIZATION)
    )
    source, job = lock_context(conn, lease)
    if not owns(job, lease):
        return False
    if not current(source, job):
        settle(
            conn,
            job,
            "cancelled",
            "access_revoked" if job["access_denied"] else "source_superseded",
        )
        return False
    with conn.begin_nested() as publication:
        generation_id = uid()
        conn.execute(
            insert(source_generations).values(
                workspace_id=job["workspace_id"],
                source_id=job["source_id"],
                id=generation_id,
                revision_id=job["revision_id"],
                pipeline_version=result.pipeline,
                normalization_version=result.normalization,
                canonical_text=result.text,
                canonical_sha256=digest(result.text.encode()),
                canonical_length=len(result.text),
                page_map=result.pages,
                extraction_warnings=result.warnings,
                published_at=now(),
            )
        )
        if source["active_generation_id"]:
            publish_index(
                conn,
                "source",
                job["workspace_id"],
                job["source_id"],
                generation_id,
                result.text,
                result.pages,
            )
        conn.execute(
            update(sources)
            .where(sources.c.workspace_id == job["workspace_id"], sources.c.id == job["source_id"])
            .values(active_generation_id=generation_id)
        )
        settle(conn, job, "succeeded")
        if source["active_generation_id"]:
            conn.execute(
                update(sources)
                .where(
                    sources.c.workspace_id == job["workspace_id"], sources.c.id == job["source_id"]
                )
                .values(processing_state="ready")
            )
        # Index building is bounded, but may still outlive a lease on a slow database.
        if not owns(job, lease):
            publication.rollback()
            return False
        return True


def renew(conn: Connection, lease: dict[str, Any]) -> bool:
    source, job = lock_context(conn, lease)
    if not owns(job, lease) or (job["kind"] == "ingest" and not current(source, job)):
        return False
    conn.execute(
        update(source_jobs)
        .where(source_jobs.c.workspace_id == job["workspace_id"], source_jobs.c.id == job["id"])
        .values(lease_expires_at=now() + timedelta(seconds=LEASE_SECONDS))
    )
    return True


def fail(engine: Engine, lease: dict[str, Any], code: str, retryable: bool) -> None:
    with engine.begin() as conn:
        source, job = lock_context(conn, lease)
        if not owns(job, lease):
            return
        if job["kind"] == "ingest" and not current(source, job):
            settle(
                conn,
                job,
                "cancelled",
                "access_revoked" if job["access_denied"] else "source_superseded",
            )
            return
        retry = retryable and (job["kind"] == "cleanup" or job["attempt_count"] < MAX_ATTEMPTS)
        settle(conn, job, "retry_wait" if retry else "failed", code)
        if retry:
            conn.execute(
                update(source_jobs)
                .where(
                    source_jobs.c.workspace_id == job["workspace_id"], source_jobs.c.id == job["id"]
                )
                .values(
                    next_attempt_at=now()
                    + timedelta(seconds=min(5 * 2 ** min(job["attempt_count"] - 1, 7), 600))
                )
            )


def process_one(
    engine: Engine, store: LocalBlobStore, settings: Settings, workspace: str | None = None
) -> bool:
    lease = claim(engine, workspace)
    if lease is None:
        return False
    try:
        if lease["kind"] == "cleanup":
            for blob_id in lease["originals"]:
                store.remove(lease["workspace_id"], blob_id)
            with engine.begin() as conn:
                conn.execute(
                    text("SELECT public.finish_source_cleanup(:space, :job, :token)"),
                    {
                        "space": lease["workspace_id"],
                        "job": lease["id"],
                        "token": lease["lease_token"],
                    },
                )
        else:
            data = store.get(lease["workspace_id"], lease["original_blob_id"], lease["byte_count"])
            if len(data) != lease["byte_count"] or digest(data) != lease["original_sha256"]:
                fail(engine, lease, "original_mismatch", False)
                return True

            def heartbeat() -> bool:
                with engine.begin() as conn:
                    return renew(conn, lease)

            canonical: str | Extraction
            if lease["kind_source"] == "pdf":
                canonical = extract_pdf(
                    data,
                    heartbeat,
                    settings.source_max_chars,
                    lease["lease_token"],
                    database_scope(engine.url.render_as_string(hide_password=True)),
                )
            else:
                canonical = canonicalize(data, settings.source_max_chars)
            with engine.begin() as conn:
                if not renew(conn, lease):
                    return True
            with engine.begin() as conn:
                publish(conn, lease, canonical)
    except ParserFailure as exc:
        fail(engine, lease, exc.code, exc.retryable)
    except OSError:
        fail(engine, lease, "original_unavailable", True)
    except DomainError:
        fail(engine, lease, "invalid_text", False)
    return True


def sweep_orphans(engine: Engine, store: LocalBlobStore, grace_seconds: int = 86400) -> int:
    removed = 0
    with engine.connect() as conn:
        spaces = list(conn.scalars(select(workspaces.c.id)))
    for workspace in spaces:
        with engine.begin() as conn:
            conn.execute(
                select(workspaces.c.id).where(workspaces.c.id == workspace).with_for_update()
            ).one()
            for blob_id, modified in store.objects(workspace):
                if modified > (now() - timedelta(seconds=grace_seconds)).timestamp():
                    continue
                attached = conn.scalar(
                    select(source_revisions.c.id).where(
                        source_revisions.c.workspace_id == workspace,
                        source_revisions.c.original_blob_id == blob_id,
                    )
                )
                if attached is None:
                    store.remove(workspace, blob_id)
                    removed += 1
                    if removed >= 100:
                        return removed
    return removed


def reap_parsers(engine: Engine) -> int:
    """Remove abandoned parser containers only for this database, after ownership expires."""
    import subprocess

    scope = database_scope(engine.url.render_as_string(hide_password=True))
    try:
        result = subprocess.run(
            [
                "docker",
                "ps",
                "-a",
                "--filter",
                "label=fieldnotes.parser=pdf-v1",
                "--filter",
                "label=fieldnotes.parser_scope=" + scope,
                "--format",
                "{{.Names}}",
            ],
            capture_output=True,
            timeout=5,
            check=True,
        )
    except (OSError, subprocess.SubprocessError):
        return 0
    with engine.connect() as conn:
        live = {
            "fieldnotes-pdf-" + token.replace("-", "")
            for token in conn.scalars(
                select(source_jobs.c.lease_token).where(
                    source_jobs.c.status == "running",
                    source_jobs.c.lease_expires_at > now(),
                    source_jobs.c.lease_token.is_not(None),
                )
            )
        }
    removed = 0
    for name in result.stdout.decode().splitlines():
        if name.startswith("fieldnotes-pdf-") and name not in live:
            discard_container(name)
            removed += 1
    return removed
