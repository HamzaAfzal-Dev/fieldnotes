from typing import Annotated, Any

from fastapi import FastAPI, Header, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from itsdangerous import BadSignature, URLSafeSerializer
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Table, create_engine, select
from starlette.middleware.sessions import SessionMiddleware

from fieldnotes.api.accounts import accounts_router
from fieldnotes.api.annotations import annotations_router
from fieldnotes.api.answers import answers_router
from fieldnotes.api.body_limit import BodyLimitMiddleware
from fieldnotes.api.connections import connections_router
from fieldnotes.api.deletions import deletions_router
from fieldnotes.api.identity import identity_router
from fieldnotes.api.lifecycle import lifecycle_router
from fieldnotes.api.organization import organization_router
from fieldnotes.api.search import search_router
from fieldnotes.api.source_links import source_links_router
from fieldnotes.api.sources import sources_router
from fieldnotes.config import Settings
from fieldnotes.domain.access import DomainError, authorize
from fieldnotes.domain.notes import read_note, write_note
from fieldnotes.domain.organization import Kind, get_label
from fieldnotes.persistence.schema import (
    note_collections,
    note_tags,
    notes,
    now,
    sessions,
)
from fieldnotes.providers.blobs import LocalBlobStore


class NoteInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=False)
    title: str = Field(min_length=1, max_length=300, pattern=r"\S")
    markdown_body: str = Field(max_length=200_000)


def create_app(settings: Settings | None = None) -> FastAPI:
    config = settings or Settings()
    engine = create_engine(config.database_url, pool_pre_ping=True, hide_parameters=True)
    app = FastAPI(title="Fieldnotes", version="0.1.0", docs_url=None, redoc_url=None)
    app.state.engine = engine
    store = LocalBlobStore(config.blob_root)
    app.state.blobstore = store
    app.state.config = config
    app.add_middleware(
        SessionMiddleware,
        secret_key=config.session_secret,
        session_cookie="fieldnotes_session",
        same_site="lax",
        https_only=config.environment == "production",
        max_age=28800,
    )
    app.add_middleware(BodyLimitMiddleware, upload_limit=config.upload_max_bytes + 65536)
    cursor_signer = URLSafeSerializer(config.session_secret, salt="note-list-cursor")

    @app.middleware("http")
    async def privacy_and_origin(request: Request, call_next: Any) -> Any:
        if request.method not in {"GET", "HEAD", "OPTIONS"}:
            if request.headers.get("origin") != config.origin:
                return JSONResponse(
                    {"error": {"code": "origin_rejected"}},
                    status_code=403,
                    headers={"Cache-Control": "private, no-store"},
                )
        response = await call_next(request)
        response.headers["Cache-Control"] = "private, no-store"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    @app.exception_handler(DomainError)
    async def domain_error(request: Request, exc: DomainError) -> JSONResponse:
        return JSONResponse({"error": {"code": exc.code}}, status_code=exc.status)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        # Pydantic's default detail can echo private request bodies.
        return JSONResponse({"error": {"code": "invalid_request"}}, status_code=422)

    def actor(request: Request) -> str:
        with engine.begin() as conn:
            user_id = conn.execute(
                select(sessions.c.user_id).where(
                    sessions.c.id == request.session.get("sid"),
                    sessions.c.expires_at > now(),
                )
            ).scalar_one_or_none()
        if user_id is None:
            raise DomainError(401, "authentication_required")
        if config.password_auth_enabled:
            from fieldnotes.domain.accounts import guest_guard
            from fieldnotes.persistence import schema as tables

            with engine.begin() as conn:
                account = conn.execute(
                    select(tables.password_accounts.c.status).where(
                        tables.password_accounts.c.user_id == user_id
                    )
                ).first()
                guest = conn.scalar(
                    select(tables.guest_access.c.user_id).where(
                        tables.guest_access.c.user_id == user_id
                    )
                )
                if (account is None and not guest) or (
                    account is not None and account.status == "revoked"
                ):
                    raise DomainError(401, "authentication_required")
                guest_guard(conn, str(user_id), request.method, request.url.path)
        return str(user_id)

    @app.get("/api/health")
    def health() -> dict[str, str]:
        with engine.connect() as conn:
            conn.execute(select(1))
        return {"status": "ok"}

    prefix = "/api/v1/workspaces/{workspace_id}/notes"

    @app.get(prefix)
    def list_notes(
        request: Request,
        workspace_id: str,
        cursor: str | None = None,
        collection_id: str | None = None,
        tag_id: str | None = None,
    ) -> Any:
        user_id = actor(request)
        with engine.begin() as conn:
            authorize(conn, user_id, workspace_id)
            query = (
                select(notes)
                .where(notes.c.workspace_id == workspace_id, notes.c.deleted_at.is_(None))
                .order_by(notes.c.id)
            )
            organization_filters: list[tuple[Kind, str | None, Table, str]] = [
                ("collections", collection_id, note_collections, "collection_id"),
                ("tags", tag_id, note_tags, "tag_id"),
            ]
            for kind, label_id, association, key in organization_filters:
                if label_id:
                    get_label(conn, workspace_id, kind, label_id)
                    query = query.where(
                        notes.c.id.in_(
                            select(association.c.note_id).where(
                                association.c.workspace_id == workspace_id,
                                association.c[key] == label_id,
                            )
                        )
                    )
            if cursor:
                try:
                    scope, cursor_collection, cursor_tag, last_id = cursor_signer.loads(cursor)
                    if [scope, cursor_collection, cursor_tag] != [
                        workspace_id,
                        collection_id,
                        tag_id,
                    ]:
                        raise DomainError(400, "invalid_cursor")
                except (BadSignature, ValueError, TypeError) as exc:
                    raise DomainError(400, "invalid_cursor") from exc
                query = query.where(notes.c.id > last_id)
            rows = conn.execute(query.limit(51)).mappings().all()
            items = [read_note(conn, workspace_id, row["id"]) for row in rows[:50]]
            next_cursor = (
                cursor_signer.dumps([workspace_id, collection_id, tag_id, rows[49]["id"]])
                if len(rows) > 50
                else None
            )
            return {"items": items, "next_cursor": next_cursor, "has_more": len(rows) > 50}

    @app.post(prefix, status_code=201)
    def create_note(
        request: Request,
        workspace_id: str,
        payload: NoteInput,
        idempotency_key: Annotated[str | None, Header(max_length=100)] = None,
    ) -> Any:
        with engine.begin() as conn:
            result = write_note(
                conn,
                workspace_id,
                actor(request),
                payload.title,
                payload.markdown_body,
                key=idempotency_key,
            )
        return JSONResponse(
            jsonable_encoder(result),
            status_code=201,
            headers={"ETag": f'"{result["revision_id"]}"'},
        )

    @app.get(prefix + "/{note_id}")
    def get_note(request: Request, workspace_id: str, note_id: str) -> Any:
        with engine.begin() as conn:
            authorize(conn, actor(request), workspace_id)
            result = read_note(conn, workspace_id, note_id)
        return JSONResponse(
            jsonable_encoder(result), headers={"ETag": f'"{result["revision_id"]}"'}
        )

    @app.put(prefix + "/{note_id}")
    def save_note(
        request: Request,
        workspace_id: str,
        note_id: str,
        payload: NoteInput,
        if_match: Annotated[str | None, Header()] = None,
    ) -> Any:
        with engine.begin() as conn:
            result = write_note(
                conn,
                workspace_id,
                actor(request),
                payload.title,
                payload.markdown_body,
                note_id=note_id,
                expected=if_match,
            )
        return JSONResponse(
            jsonable_encoder(result), headers={"ETag": f'"{result["revision_id"]}"'}
        )

    identity, oauth = identity_router(engine, config, actor)
    app.state.oauth = oauth
    app.include_router(identity)
    app.include_router(accounts_router(engine, config, actor))
    app.include_router(lifecycle_router(engine, actor, config))
    app.include_router(source_links_router(engine, actor, config.session_secret))
    app.include_router(sources_router(engine, actor, config, store))
    app.include_router(annotations_router(engine, actor, config.session_secret))
    app.include_router(search_router(engine, actor, config))
    app.include_router(answers_router(engine, actor, config))
    app.include_router(organization_router(engine, actor, config.session_secret))
    app.include_router(deletions_router(engine, actor))
    app.include_router(connections_router(engine, actor, config.session_secret))
    return app


app = create_app()
