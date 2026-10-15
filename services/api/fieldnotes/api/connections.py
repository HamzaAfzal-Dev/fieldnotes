from collections.abc import Callable
from typing import Annotated, Any

from fastapi import APIRouter, Header, Query, Request, Response
from itsdangerous import BadSignature, URLSafeSerializer
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Engine, or_, select

from fieldnotes.domain.access import DomainError, authorize
from fieldnotes.domain.connections import (
    RELATIONS,
    Relation,
    connection_query,
    create_connection,
    remove_connection,
    require_note,
)
from fieldnotes.persistence.schema import note_links, notes


class ConnectionInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    from_note_id: str = Field(min_length=1, max_length=100)
    to_note_id: str = Field(min_length=1, max_length=100)
    relation_type: Relation
    explanation: str = Field(default="", max_length=2000)


def connections_router(engine: Engine, actor: Callable[[Request], str], secret: str) -> APIRouter:
    router = APIRouter(prefix="/api/v1/workspaces/{workspace_id}/links")
    signer = URLSafeSerializer(secret, salt="note-connections-cursor")

    def decode(cursor: str, scope: list[str]) -> str:
        try:
            purpose, workspace, note_id, last_id = signer.loads(cursor)
            if [purpose, workspace, note_id] != scope:
                raise DomainError(400, "invalid_cursor")
            return str(last_id)
        except (BadSignature, ValueError, TypeError) as exc:
            raise DomainError(400, "invalid_cursor") from exc

    @router.get("/relations")
    def relations(request: Request, workspace_id: str) -> Any:
        with engine.begin() as conn:
            authorize(conn, actor(request), workspace_id)
        return {"items": RELATIONS}

    @router.get("/candidates")
    def candidates(
        request: Request,
        workspace_id: str,
        note_id: Annotated[str, Query(min_length=1, max_length=100)],
        cursor: Annotated[str | None, Query(max_length=2048)] = None,
    ) -> Any:
        with engine.begin() as conn:
            authorize(conn, actor(request), workspace_id)
            require_note(conn, workspace_id, note_id)
            scope = ["candidates", workspace_id, note_id]
            query = (
                select(notes.c.id, notes.c.title)
                .where(
                    notes.c.workspace_id == workspace_id,
                    notes.c.id != note_id,
                    notes.c.deleted_at.is_(None),
                )
                .order_by(notes.c.id)
            )
            if cursor:
                query = query.where(notes.c.id > decode(cursor, scope))
            rows = conn.execute(query.limit(51)).mappings().all()
            return {
                "items": [dict(row) for row in rows[:50]],
                "has_more": len(rows) > 50,
                "next_cursor": signer.dumps([*scope, rows[49]["id"]]) if len(rows) > 50 else None,
            }

    @router.get("")
    def list_connections(
        request: Request,
        workspace_id: str,
        note_id: Annotated[str, Query(min_length=1, max_length=100)],
        cursor: Annotated[str | None, Query(max_length=2048)] = None,
    ) -> Any:
        with engine.begin() as conn:
            authorize(conn, actor(request), workspace_id)
            require_note(conn, workspace_id, note_id)
            scope = ["connections", workspace_id, note_id]
            query = (
                connection_query(workspace_id)
                .where(
                    or_(
                        note_links.c.from_note_id == note_id,
                        note_links.c.to_note_id == note_id,
                    )
                )
                .order_by(note_links.c.id)
            )
            if cursor:
                query = query.where(note_links.c.id > decode(cursor, scope))
            rows = conn.execute(query.limit(51)).mappings().all()
            return {
                "items": [dict(row) for row in rows[:50]],
                "has_more": len(rows) > 50,
                "next_cursor": signer.dumps([*scope, rows[49]["id"]]) if len(rows) > 50 else None,
            }

    @router.post("", status_code=201)
    def add_connection(
        request: Request,
        workspace_id: str,
        payload: ConnectionInput,
        idempotency_key: Annotated[str | None, Header(max_length=100)] = None,
    ) -> Any:
        with engine.begin() as conn:
            return create_connection(
                conn,
                actor(request),
                workspace_id,
                payload.from_note_id,
                payload.to_note_id,
                payload.relation_type,
                payload.explanation,
                idempotency_key,
            )

    @router.delete("/{link_id}", status_code=204)
    def delete_connection(request: Request, workspace_id: str, link_id: str) -> Response:
        with engine.begin() as conn:
            remove_connection(conn, actor(request), workspace_id, link_id)
        return Response(status_code=204)

    return router
