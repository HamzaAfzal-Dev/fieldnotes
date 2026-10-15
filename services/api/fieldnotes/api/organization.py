from collections.abc import Callable
from typing import Annotated, Any

from fastapi import APIRouter, Header, Request, Response
from itsdangerous import BadSignature, URLSafeSerializer
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Engine, select

from fieldnotes.domain.access import DomainError, authorize
from fieldnotes.domain.organization import (
    Kind,
    get_label,
    read_organization,
    remove_label,
    replace_organization,
    tables,
    write_label,
)


class NameInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=80, pattern=r"\S")


class OrganizationInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    collection_ids: list[Annotated[str, Field(min_length=1, max_length=100)]] = Field(max_length=50)
    tag_ids: list[Annotated[str, Field(min_length=1, max_length=100)]] = Field(max_length=50)


def label_router(
    engine: Engine, actor: Callable[[Request], str], signer: URLSafeSerializer, kind: Kind
) -> APIRouter:
    router = APIRouter(prefix=f"/api/v1/workspaces/{{workspace_id}}/{kind}")

    @router.get("")
    def list_labels(request: Request, workspace_id: str, cursor: str | None = None) -> Any:
        with engine.begin() as conn:
            authorize(conn, actor(request), workspace_id)
            table, _, _ = tables(kind)
            query = (
                select(table.c.id, table.c.name, table.c.revision_id)
                .where(
                    table.c.workspace_id == workspace_id,
                )
                .order_by(table.c.id)
            )
            if cursor:
                try:
                    scope, cursor_kind, last_id = signer.loads(cursor)
                    if scope != workspace_id or cursor_kind != kind:
                        raise DomainError(400, "invalid_cursor")
                except (BadSignature, ValueError, TypeError) as exc:
                    raise DomainError(400, "invalid_cursor") from exc
                query = query.where(table.c.id > last_id)
            rows = conn.execute(query.limit(51)).mappings().all()
            return {
                "items": [dict(row) for row in rows[:50]],
                "has_more": len(rows) > 50,
                "next_cursor": signer.dumps([workspace_id, kind, rows[49]["id"]])
                if len(rows) > 50
                else None,
            }

    @router.post("", status_code=201)
    def create_label(
        request: Request, workspace_id: str, payload: NameInput, response: Response
    ) -> Any:
        with engine.begin() as conn:
            result = write_label(conn, actor(request), workspace_id, kind, payload.name)
        response.headers["ETag"] = f'"{result["revision_id"]}"'
        return result

    @router.get("/{label_id}")
    def read_label(request: Request, workspace_id: str, label_id: str, response: Response) -> Any:
        with engine.begin() as conn:
            authorize(conn, actor(request), workspace_id)
            result = get_label(conn, workspace_id, kind, label_id)
        response.headers["ETag"] = f'"{result["revision_id"]}"'
        return result

    @router.patch("/{label_id}")
    def rename_label(
        request: Request,
        workspace_id: str,
        label_id: str,
        payload: NameInput,
        response: Response,
        if_match: Annotated[str | None, Header()] = None,
    ) -> Any:
        with engine.begin() as conn:
            result = write_label(
                conn,
                actor(request),
                workspace_id,
                kind,
                payload.name,
                label_id=label_id,
                expected=if_match,
            )
        response.headers["ETag"] = f'"{result["revision_id"]}"'
        return result

    @router.delete("/{label_id}", status_code=204)
    def delete_label(
        request: Request,
        workspace_id: str,
        label_id: str,
        if_match: Annotated[str | None, Header()] = None,
    ) -> Response:
        with engine.begin() as conn:
            remove_label(conn, actor(request), workspace_id, kind, label_id, if_match)
        return Response(status_code=204)

    return router


def organization_router(engine: Engine, actor: Callable[[Request], str], secret: str) -> APIRouter:
    router = APIRouter()
    signer = URLSafeSerializer(secret, salt="organization-cursor")
    for kind in ("collections", "tags"):
        router.include_router(label_router(engine, actor, signer, kind))
    path = "/api/v1/workspaces/{workspace_id}/notes/{note_id}/organization"

    @router.get(path)
    def get_organization(
        request: Request, workspace_id: str, note_id: str, response: Response
    ) -> Any:
        with engine.begin() as conn:
            authorize(conn, actor(request), workspace_id)
            result = read_organization(conn, workspace_id, note_id)
        response.headers["ETag"] = f'"{result["metadata_revision"]}"'
        return result

    @router.put(path)
    def save_organization(
        request: Request,
        workspace_id: str,
        note_id: str,
        payload: OrganizationInput,
        response: Response,
        if_match: Annotated[str | None, Header()] = None,
    ) -> Any:
        with engine.begin() as conn:
            result = replace_organization(
                conn,
                actor(request),
                workspace_id,
                note_id,
                payload.collection_ids,
                payload.tag_ids,
                if_match,
            )
        response.headers["ETag"] = f'"{result["metadata_revision"]}"'
        return result

    return router
