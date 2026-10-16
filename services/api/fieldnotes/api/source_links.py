from collections.abc import Callable
from typing import Annotated, Any

from fastapi import APIRouter, Header, Query, Request, Response
from itsdangerous import BadSignature, URLSafeSerializer
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Engine, or_, select

from fieldnotes.domain import source_links as domain
from fieldnotes.domain.access import DomainError, authorize
from fieldnotes.domain.connections import RELATIONS, Relation
from fieldnotes.domain.source_links import Kind
from fieldnotes.persistence.schema import notes, source_links, sources


class LinkInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    from_kind: Kind
    from_id: str = Field(min_length=1, max_length=100)
    to_kind: Kind
    to_id: str = Field(min_length=1, max_length=100)
    relation_type: Relation
    explanation: str = Field(default="", max_length=2000)


def source_links_router(engine: Engine, actor: Callable[[Request], str], secret: str) -> APIRouter:
    router = APIRouter(prefix="/api/v1/workspaces/{workspace_id}/source-links")
    signer = URLSafeSerializer(secret, salt="source-links-v1")

    def decode(cursor: str | None, scope: list[str]) -> str | None:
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

    @router.get("/relations")
    def relations(request: Request, workspace_id: str) -> Any:
        with engine.begin() as conn:
            authorize(conn, actor(request), workspace_id)
        return {
            "items": [
                {
                    key: str(value)
                    .replace("This note", "This item")
                    .replace("this note", "this item")
                    for key, value in item.items()
                }
                for item in RELATIONS
            ]
        }

    @router.get("/candidates")
    def candidates(
        request: Request,
        workspace_id: str,
        kind: Kind,
        id: Annotated[str, Query(min_length=1, max_length=100)],
        target_kind: Kind,
        cursor: Annotated[str | None, Query(max_length=2048)] = None,
    ) -> Any:
        with engine.begin() as conn:
            authorize(conn, actor(request), workspace_id)
            domain.require_endpoint(conn, workspace_id, kind, id)
            if kind == target_kind == "note":
                raise DomainError(422, "source_endpoint_required")
            parent = sources if target_kind == "source" else notes
            scope = ["candidates", workspace_id, kind, id, target_kind]
            query = (
                select(parent.c.id, parent.c.title)
                .where(parent.c.workspace_id == workspace_id, parent.c.deleted_at.is_(None))
                .order_by(parent.c.id)
            )
            if kind == target_kind:
                query = query.where(parent.c.id != id)
            last = decode(cursor, scope)
            if last:
                query = query.where(parent.c.id > last)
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
        kind: Kind,
        id: Annotated[str, Query(min_length=1, max_length=100)],
        cursor: Annotated[str | None, Query(max_length=2048)] = None,
    ) -> Any:
        with engine.begin() as conn:
            authorize(conn, actor(request), workspace_id)
            domain.require_endpoint(conn, workspace_id, kind, id)
            scope = ["links", workspace_id, kind, id]
            query = (
                domain.query(workspace_id)
                .where(
                    or_(
                        source_links.c[f"from_{kind}_id"] == id,
                        source_links.c[f"to_{kind}_id"] == id,
                    )
                )
                .order_by(source_links.c.id)
            )
            last = decode(cursor, scope)
            if last:
                query = query.where(source_links.c.id > last)
            rows = conn.execute(query.limit(51)).mappings().all()
            return {
                "items": [domain.summary(row) for row in rows[:50]],
                "has_more": len(rows) > 50,
                "next_cursor": signer.dumps([*scope, rows[49]["id"]]) if len(rows) > 50 else None,
            }

    @router.post("", status_code=201)
    def create(
        request: Request,
        workspace_id: str,
        payload: LinkInput,
        idempotency_key: Annotated[str | None, Header(max_length=100)] = None,
    ) -> Any:
        with engine.begin() as conn:
            return domain.create(
                conn,
                actor(request),
                workspace_id,
                payload.from_kind,
                payload.from_id,
                payload.to_kind,
                payload.to_id,
                payload.relation_type,
                payload.explanation,
                idempotency_key,
            )

    @router.delete("/{link_id}", status_code=204)
    def remove(request: Request, workspace_id: str, link_id: str) -> Response:
        with engine.begin() as conn:
            domain.remove(conn, actor(request), workspace_id, link_id)
        return Response(status_code=204)

    return router
