from collections.abc import Callable
from typing import Annotated, Any

from fastapi import APIRouter, Header, Request
from sqlalchemy import Engine

from fieldnotes.domain.access import authorize
from fieldnotes.domain.deletions import delete_note, deletion_status


def deletions_router(engine: Engine, actor: Callable[[Request], str]) -> APIRouter:
    router = APIRouter(prefix="/api/v1/workspaces/{workspace_id}")

    @router.delete("/notes/{note_id}", status_code=202)
    def remove(
        request: Request,
        workspace_id: str,
        note_id: str,
        if_match: Annotated[str | None, Header(max_length=100)] = None,
    ) -> Any:
        with engine.begin() as conn:
            return delete_note(conn, actor(request), workspace_id, note_id, if_match)

    @router.get("/deletions/{request_id}")
    def status(request: Request, workspace_id: str, request_id: str) -> Any:
        with engine.begin() as conn:
            authorize(conn, actor(request), workspace_id)
            return deletion_status(conn, workspace_id, request_id)

    return router
