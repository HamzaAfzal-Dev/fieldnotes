from collections.abc import Callable
from datetime import datetime
from typing import Annotated, Any, cast
from urllib.parse import quote

from fastapi import APIRouter, Header, Query, Request, Response
from itsdangerous import BadSignature, URLSafeSerializer
from sqlalchemy import Connection, Engine, literal, select, tuple_
from starlette.datastructures import UploadFile
from starlette.exceptions import HTTPException

from fieldnotes.api.organization import OrganizationInput
from fieldnotes.config import Settings
from fieldnotes.domain.access import DomainError, authorize
from fieldnotes.domain.organization import (
    Kind,
    get_label,
    lock_workspace,
    read_organization,
    replace_organization,
)
from fieldnotes.domain.sources import (
    admit_source,
    change_processing,
    change_source,
    delete_source,
    job_summary,
    read_source,
    read_text,
    source_query,
    source_summary,
)
from fieldnotes.ingestion.text import digest
from fieldnotes.persistence.schema import (
    source_collections,
    source_generations,
    source_revisions,
    source_tags,
    sources,
)
from fieldnotes.providers.blobs import LocalBlobStore
from fieldnotes.retrieval.status import configured_profile, semantic_ready


def sources_router(
    engine: Engine, actor: Callable[[Request], str], config: Settings, store: LocalBlobStore
) -> APIRouter:
    router = APIRouter(prefix="/api/v1/workspaces/{workspace_id}")
    signer = URLSafeSerializer(config.session_secret, salt="source-list-cursor")

    def with_profile(conn: Connection, workspace: str, result: dict[str, Any]) -> dict[str, Any]:
        profile, _ = configured_profile(config)
        ready = conn.scalar(
            select(
                semantic_ready(
                    "source",
                    workspace,
                    result["id"],
                    result["active_generation_id"],
                    profile,
                )
            )
        )
        return result | {"semantic_ready": bool(ready), "embedding_profile_id": profile}

    @router.get("/imports/capabilities")
    def capabilities(request: Request, workspace_id: str) -> Any:
        with engine.begin() as conn:
            authorize(conn, actor(request), workspace_id)
        return {
            "max_upload_bytes": config.upload_max_bytes,
            "formats": [".txt", ".md", ".pdf"],
            "description": (
                "UTF-8 .txt/.md and text-based PDFs (up to 200 pages). "
                "Keyword indexing follows processing. OCR and URLs are not available."
            ),
        }

    @router.post("/imports", status_code=202)
    async def upload(
        request: Request,
        workspace_id: str,
        idempotency_key: Annotated[str | None, Header(max_length=100)] = None,
    ) -> Any:
        return await receive_upload(request, workspace_id, idempotency_key)

    @router.post("/sources/{source_id}/revisions", status_code=202)
    async def replace_original(
        request: Request,
        workspace_id: str,
        source_id: str,
        idempotency_key: Annotated[str | None, Header(max_length=100)] = None,
        if_match: Annotated[str | None, Header(max_length=100)] = None,
    ) -> Any:
        return await receive_upload(request, workspace_id, idempotency_key, source_id, if_match)

    @router.post("/sources/{source_id}/reprocess", status_code=202)
    def reprocess(
        request: Request,
        workspace_id: str,
        source_id: str,
        idempotency_key: Annotated[str | None, Header(max_length=100)] = None,
        if_match: Annotated[str | None, Header(max_length=100)] = None,
    ) -> Any:
        with engine.begin() as conn:
            return with_profile(
                conn,
                workspace_id,
                change_source(
                    conn,
                    store,
                    config,
                    actor(request),
                    workspace_id,
                    source_id,
                    if_match,
                    idempotency_key,
                ),
            )

    async def receive_upload(
        request: Request,
        workspace_id: str,
        idempotency_key: str | None,
        source_id: str | None = None,
        if_match: str | None = None,
    ) -> Any:
        user_id = actor(request)
        with engine.begin() as conn:
            authorize(conn, user_id, workspace_id)
        if request.headers.get("content-type", "").split(";")[0] != "multipart/form-data":
            raise DomainError(415, "multipart_required")
        try:
            async with request.form(max_files=1, max_fields=1, max_part_size=2048) as form:
                if (
                    set(form) - {"file", "title"}
                    or len(form.getlist("file")) != 1
                    or len(form.getlist("title")) > 1
                ):
                    raise DomainError(422, "invalid_import")
                file, title = form.get("file"), form.get("title")
                if not isinstance(file, UploadFile) or (
                    title is not None and not isinstance(title, str)
                ):
                    raise DomainError(422, "invalid_import")
                data = bytearray()
                while chunk := await file.read(65536):
                    data.extend(chunk)
                    if len(data) > config.upload_max_bytes:
                        raise DomainError(413, "upload_too_large")
                with engine.begin() as conn:
                    if source_id:
                        return with_profile(
                            conn,
                            workspace_id,
                            change_source(
                                conn,
                                store,
                                config,
                                user_id,
                                workspace_id,
                                source_id,
                                if_match,
                                idempotency_key,
                                (file.filename or "", file.content_type or "", bytes(data)),
                            ),
                        )
                    return with_profile(
                        conn,
                        workspace_id,
                        admit_source(
                            conn,
                            store,
                            config,
                            user_id,
                            workspace_id,
                            title
                            if isinstance(title, str)
                            else (file.filename or "Imported source"),
                            file.filename or "",
                            file.content_type or "",
                            bytes(data),
                            idempotency_key,
                        ),
                    )
        except HTTPException:
            raise DomainError(422, "invalid_import") from None
        except OSError:
            raise DomainError(503, "storage_unavailable") from None

    @router.get("/sources")
    def list_sources(
        request: Request,
        workspace_id: str,
        cursor: Annotated[str | None, Query(max_length=2048)] = None,
        collection_id: Annotated[str | None, Query(min_length=1, max_length=100)] = None,
        tag_id: Annotated[str | None, Query(min_length=1, max_length=100)] = None,
    ) -> Any:
        with engine.begin() as conn:
            authorize(conn, actor(request), workspace_id)
            query = source_query(workspace_id, configured_profile(config)[0]).order_by(sources.c.id)
            for kind, value, table, key in [
                ("collections", collection_id, source_collections, "collection_id"),
                ("tags", tag_id, source_tags, "tag_id"),
            ]:
                if value:
                    get_label(conn, workspace_id, cast(Kind, kind), value)
                    query = query.where(
                        sources.c.id.in_(
                            select(table.c.source_id).where(
                                table.c.workspace_id == workspace_id, table.c[key] == value
                            )
                        )
                    )
            if cursor:
                try:
                    workspace, collection, tag, last_id = signer.loads(cursor)
                    if [workspace, collection, tag] != [workspace_id, collection_id, tag_id]:
                        raise DomainError(400, "invalid_cursor")
                    query = query.where(sources.c.id > last_id)
                except (BadSignature, ValueError, TypeError):
                    raise DomainError(400, "invalid_cursor") from None
            rows = conn.execute(query.limit(51)).mappings().all()
            return {
                "items": [source_summary(row) for row in rows[:50]],
                "has_more": len(rows) > 50,
                "next_cursor": signer.dumps([workspace_id, collection_id, tag_id, rows[49]["id"]])
                if len(rows) > 50
                else None,
            }

    @router.get("/sources/{source_id}")
    def get_source(request: Request, workspace_id: str, source_id: str, response: Response) -> Any:
        with engine.begin() as conn:
            authorize(conn, actor(request), workspace_id)
            result = read_source(conn, workspace_id, source_id, configured_profile(config)[0])
        response.headers["ETag"] = '"' + result["current_revision_id"] + '"'
        return result

    @router.get("/sources/{source_id}/organization")
    def organization(
        request: Request, response: Response, workspace_id: str, source_id: str
    ) -> Any:
        with engine.begin() as conn:
            authorize(conn, actor(request), workspace_id)
            result = read_organization(conn, workspace_id, source_id, "source")
        response.headers["ETag"] = '"' + result["metadata_revision"] + '"'
        return result

    @router.put("/sources/{source_id}/organization")
    def save_organization(
        request: Request,
        response: Response,
        workspace_id: str,
        source_id: str,
        payload: OrganizationInput,
        if_match: Annotated[str | None, Header()] = None,
    ) -> Any:
        with engine.begin() as conn:
            result = replace_organization(
                conn,
                actor(request),
                workspace_id,
                source_id,
                payload.collection_ids,
                payload.tag_ids,
                if_match,
                "source",
            )
        response.headers["ETag"] = '"' + result["metadata_revision"] + '"'
        return result

    @router.get("/sources/{source_id}/generations")
    def history(
        request: Request,
        workspace_id: str,
        source_id: str,
        cursor: Annotated[str | None, Query(max_length=2048)] = None,
    ) -> Any:
        with engine.begin() as conn:
            authorize(conn, actor(request), workspace_id)
            read_source(conn, workspace_id, source_id)
            query = (
                select(
                    source_generations.c.id,
                    source_generations.c.revision_id,
                    source_generations.c.published_at,
                    source_generations.c.pipeline_version,
                    source_revisions.c.filename,
                )
                .join(
                    source_revisions,
                    (source_revisions.c.workspace_id == source_generations.c.workspace_id)
                    & (source_revisions.c.source_id == source_generations.c.source_id)
                    & (source_revisions.c.id == source_generations.c.revision_id),
                )
                .where(
                    source_generations.c.workspace_id == workspace_id,
                    source_generations.c.source_id == source_id,
                )
            )
            if cursor:
                try:
                    purpose, space, parent, published, last_id = signer.loads(cursor)
                    if [purpose, space, parent] != ["generations", workspace_id, source_id]:
                        raise DomainError(400, "invalid_cursor")
                    query = query.where(
                        tuple_(source_generations.c.published_at, source_generations.c.id)
                        < tuple_(literal(datetime.fromisoformat(published)), literal(last_id))
                    )
                except (BadSignature, ValueError, TypeError):
                    raise DomainError(400, "invalid_cursor") from None
            rows = (
                conn.execute(
                    query.order_by(
                        source_generations.c.published_at.desc(), source_generations.c.id.desc()
                    ).limit(51)
                )
                .mappings()
                .all()
            )
            return {
                "items": [dict(row) for row in rows[:50]],
                "has_more": len(rows) > 50,
                "next_cursor": signer.dumps(
                    [
                        "generations",
                        workspace_id,
                        source_id,
                        rows[49]["published_at"].isoformat(),
                        rows[49]["id"],
                    ]
                )
                if len(rows) > 50
                else None,
            }

    @router.get("/sources/{source_id}/text")
    def get_text(
        request: Request,
        workspace_id: str,
        source_id: str,
        generation_id: Annotated[str | None, Query(max_length=100)] = None,
        start_char: Annotated[int, Query(ge=0)] = 0,
        limit: Annotated[int, Query(ge=1, le=16000)] = 16000,
        page_number: Annotated[int | None, Query(ge=1, le=200)] = None,
    ) -> Any:
        with engine.begin() as conn:
            authorize(conn, actor(request), workspace_id)
            return read_text(
                conn, workspace_id, source_id, generation_id, start_char, limit, page_number
            )

    @router.get("/sources/{source_id}/download")
    def download(
        request: Request,
        workspace_id: str,
        source_id: str,
        revision_id: Annotated[str | None, Query(min_length=1, max_length=100)] = None,
    ) -> Response:
        with engine.begin() as conn:
            lock_workspace(conn, actor(request), workspace_id)
            source = read_source(conn, workspace_id, source_id)
            row = (
                conn.execute(
                    select(source_revisions).where(
                        source_revisions.c.workspace_id == workspace_id,
                        source_revisions.c.source_id == source_id,
                        source_revisions.c.id == (revision_id or source["current_revision_id"]),
                    )
                )
                .mappings()
                .first()
            )
            if row is None:
                raise DomainError(404, "not_found")
            try:
                data = store.get(workspace_id, row["original_blob_id"], row["byte_count"])
            except OSError:
                raise DomainError(503, "original_unavailable") from None
            if len(data) != row["byte_count"] or digest(data) != row["original_sha256"]:
                raise DomainError(503, "original_unavailable")
        return Response(
            data,
            media_type="application/octet-stream",
            headers={
                "Content-Disposition": "attachment; filename*=UTF-8''"
                + quote(row["filename"], safe=""),
                "Content-Security-Policy": "sandbox; default-src 'none'",
            },
        )

    @router.get("/jobs/{job_id}")
    def get_job(request: Request, workspace_id: str, job_id: str) -> Any:
        with engine.begin() as conn:
            authorize(conn, actor(request), workspace_id)
            return job_summary(conn, workspace_id, job_id)

    @router.post("/jobs/{job_id}/cancel", status_code=202)
    def cancel_job(request: Request, workspace_id: str, job_id: str) -> Any:
        with engine.begin() as conn:
            user_id = actor(request)
            lock_workspace(conn, user_id, workspace_id)
            job = job_summary(conn, workspace_id, job_id)
            if job["kind"] != "ingest":
                raise DomainError(409, "cleanup_cannot_cancel")
            if read_source(conn, workspace_id, job["source_id"])["job_id"] != job_id:
                raise DomainError(409, "source_superseded")
            return with_profile(
                conn,
                workspace_id,
                change_processing(
                    conn,
                    user_id,
                    workspace_id,
                    job["source_id"],
                    False,
                    config.source_pending_limit,
                ),
            )

    @router.post("/sources/{source_id}/retry", status_code=202)
    def retry(request: Request, workspace_id: str, source_id: str) -> Any:
        with engine.begin() as conn:
            return with_profile(
                conn,
                workspace_id,
                change_processing(
                    conn, actor(request), workspace_id, source_id, True, config.source_pending_limit
                ),
            )

    @router.delete("/sources/{source_id}", status_code=202)
    def remove(
        request: Request,
        workspace_id: str,
        source_id: str,
        if_match: Annotated[str | None, Header(max_length=100)] = None,
    ) -> Any:
        with engine.begin() as conn:
            return delete_source(conn, actor(request), workspace_id, source_id, if_match)

    return router
