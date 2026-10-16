from collections.abc import Callable
from typing import Annotated, Any

from fastapi import APIRouter, Header, Query, Request, Response
from itsdangerous import BadSignature, URLSafeSerializer
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Engine, or_, select

from fieldnotes.domain import annotations as domain
from fieldnotes.domain.access import DomainError, authorize
from fieldnotes.domain.connections import require_note
from fieldnotes.persistence.schema import annotations, notes, sources


class EditInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    commentary: str = Field(default="", max_length=5000)
    note_id: str | None = Field(default=None, min_length=1, max_length=100)


class CreateInput(EditInput):
    source_id: str = Field(min_length=1, max_length=100)
    generation_id: str = Field(min_length=1, max_length=100)
    start_char: int = Field(ge=0, le=2_000_000, strict=True)
    end_char: int = Field(ge=1, le=2_000_000, strict=True)
    exact_quote: str = Field(min_length=1, max_length=4000)


def annotations_router(engine: Engine, actor: Callable[[Request], str], secret: str) -> APIRouter:
    router = APIRouter(prefix="/api/v1/workspaces/{workspace_id}/annotations")
    signer = URLSafeSerializer(secret, salt="annotations-cursor-v1")

    def position(cursor: str | None, scope: list[str]) -> str | None:
        if not cursor:
            return None
        try:
            value = signer.loads(cursor)
            if (
                not isinstance(value, list)
                or len(value) != len(scope) + 1
                or value[:-1] != scope
                or not isinstance(value[-1], str)
            ):
                raise DomainError(400, "invalid_cursor")
            return str(value[-1])
        except (BadSignature, ValueError, TypeError):
            raise DomainError(400, "invalid_cursor") from None

    @router.get("/note-candidates")
    def candidates(
        request: Request,
        workspace_id: str,
        cursor: Annotated[str | None, Query(max_length=2048)] = None,
    ) -> Any:
        with engine.begin() as conn:
            authorize(conn, actor(request), workspace_id)
            scope = [workspace_id, "note-candidates"]
            query = (
                select(notes.c.id, notes.c.title)
                .where(notes.c.workspace_id == workspace_id, notes.c.deleted_at.is_(None))
                .order_by(notes.c.id)
            )
            last = position(cursor, scope)
            if last:
                query = query.where(notes.c.id > last)
            rows = conn.execute(query.limit(51)).mappings().all()
            return {
                "items": [dict(row) for row in rows[:50]],
                "has_more": len(rows) > 50,
                "next_cursor": signer.dumps([*scope, rows[49]["id"]]) if len(rows) > 50 else None,
            }

    @router.get("")
    def listing(
        request: Request,
        workspace_id: str,
        source_id: Annotated[str | None, Query(min_length=1, max_length=100)] = None,
        note_id: Annotated[str | None, Query(min_length=1, max_length=100)] = None,
        cursor: Annotated[str | None, Query(max_length=2048)] = None,
    ) -> Any:
        if bool(source_id) == bool(note_id):
            raise DomainError(422, "one_annotation_scope_required")
        with engine.begin() as conn:
            authorize(conn, actor(request), workspace_id)
            if source_id:
                if not conn.scalar(
                    select(sources.c.id).where(
                        sources.c.workspace_id == workspace_id,
                        sources.c.id == source_id,
                        sources.c.deleted_at.is_(None),
                    )
                ):
                    raise DomainError(404, "not_found")
                query = domain.query(workspace_id).where(
                    annotations.c.source_id == source_id,
                    annotations.c.state == "active",
                    sources.c.deleted_at.is_(None),
                )
            else:
                require_note(conn, workspace_id, str(note_id))
                query = domain.query(workspace_id).where(
                    annotations.c.note_id == note_id,
                    or_(annotations.c.state == "source_deleted", sources.c.deleted_at.is_(None)),
                )
            scope = [workspace_id, "source" if source_id else "note", str(source_id or note_id)]
            last = position(cursor, scope)
            if last:
                query = query.where(annotations.c.id > last)
            rows = conn.execute(query.order_by(annotations.c.id).limit(51)).mappings().all()
            return {
                "items": [domain.summary(row) for row in rows[:50]],
                "has_more": len(rows) > 50,
                "next_cursor": signer.dumps([*scope, rows[49]["id"]]) if len(rows) > 50 else None,
            }

    @router.get("/{annotation_id}")
    def get(request: Request, response: Response, workspace_id: str, annotation_id: str) -> Any:
        with engine.begin() as conn:
            authorize(conn, actor(request), workspace_id)
            result = domain.read(conn, workspace_id, annotation_id)
        response.headers["ETag"] = '"' + result["revision_id"] + '"'
        return result

    @router.post("", status_code=201)
    def create(
        request: Request,
        response: Response,
        workspace_id: str,
        payload: CreateInput,
        idempotency_key: Annotated[str | None, Header(max_length=100)] = None,
    ) -> Any:
        with engine.begin() as conn:
            result = domain.create(
                conn, actor(request), workspace_id, payload.model_dump(), idempotency_key
            )
        response.headers["ETag"] = '"' + result["revision_id"] + '"'
        return result

    @router.put("/{annotation_id}")
    def edit(
        request: Request,
        response: Response,
        workspace_id: str,
        annotation_id: str,
        payload: EditInput,
        if_match: Annotated[str | None, Header()] = None,
    ) -> Any:
        with engine.begin() as conn:
            result = domain.edit(
                conn,
                actor(request),
                workspace_id,
                annotation_id,
                if_match,
                payload.commentary,
                payload.note_id,
            )
        response.headers["ETag"] = '"' + result["revision_id"] + '"'
        return result

    @router.delete("/{annotation_id}", status_code=204)
    def remove(
        request: Request,
        workspace_id: str,
        annotation_id: str,
        if_match: Annotated[str | None, Header()] = None,
    ) -> Response:
        with engine.begin() as conn:
            domain.remove(conn, actor(request), workspace_id, annotation_id, if_match)
        return Response(status_code=204)

    return router
