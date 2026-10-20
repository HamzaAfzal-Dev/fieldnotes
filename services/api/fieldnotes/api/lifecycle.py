"""Same-origin lifecycle controls; downloads always reauthorize, never public signed URLs."""

import hashlib
from collections.abc import Callable
from typing import Annotated, Any

from fastapi import APIRouter, Header, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Engine, select, update

from fieldnotes.config import Settings
from fieldnotes.domain import answers, lifecycle
from fieldnotes.domain.access import DomainError, authorize
from fieldnotes.domain.organization import lock_workspace
from fieldnotes.persistence import schema as s


class ConfirmExport(BaseModel):
    model_config = ConfigDict(extra="forbid")
    consent: bool = Field(strict=True)


class Confirmation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    confirmation: str = Field(min_length=1, max_length=300)


class Preferences(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ai_enabled: bool = Field(strict=True)


def lifecycle_router(
    engine: Engine, actor: Callable[[Request], str], config: Settings
) -> APIRouter:
    router = APIRouter(prefix="/api/v1")
    prefix = "/workspaces/{workspace_id}"

    @router.get(prefix + "/settings")
    def settings(request: Request, workspace_id: str) -> Any:
        with engine.begin() as conn:
            return lifecycle.settings_view(conn, actor(request), workspace_id, config)

    @router.patch(prefix + "/settings")
    def preferences(request: Request, workspace_id: str, payload: Preferences) -> Any:
        with engine.begin() as conn:
            principal = actor(request)
            lifecycle.owner(conn, principal, workspace_id)
            conn.execute(
                update(s.workspaces)
                .where(s.workspaces.c.id == workspace_id)
                .values(ai_enabled=payload.ai_enabled)
            )
            if not payload.ai_enabled:
                rows = (
                    conn.execute(
                        select(s.answer_runs)
                        .where(
                            s.answer_runs.c.workspace_id == workspace_id,
                            s.answer_runs.c.status.in_(answers.ACTIVE),
                        )
                        .with_for_update()
                    )
                    .mappings()
                    .all()
                )
                for row in rows:
                    answers.terminal(conn, dict(row), "cancelled", "workspace_generation_disabled")
            return lifecycle.settings_view(conn, principal, workspace_id, config)

    @router.get(prefix + "/exports")
    def history(request: Request, workspace_id: str) -> Any:
        with engine.begin() as conn:
            principal = actor(request)
            authorize(conn, principal, workspace_id)
            rows = (
                conn.execute(
                    select(s.exports)
                    .where(
                        s.exports.c.workspace_id == workspace_id, s.exports.c.actor_id == principal
                    )
                    .order_by(s.exports.c.created_at.desc())
                    .limit(20)
                )
                .mappings()
                .all()
            )
            return {"items": [lifecycle.export_view(row) for row in rows]}

    @router.post(prefix + "/exports", status_code=202)
    def start(
        request: Request,
        workspace_id: str,
        payload: ConfirmExport,
        idempotency_key: Annotated[str | None, Header(max_length=100)] = None,
    ) -> Any:
        if not payload.consent:
            raise DomainError(422, "export_consent_required")
        with engine.begin() as conn:
            principal = actor(request)
            lifecycle.recent(conn, principal, request.session.get("sid"))
            return lifecycle.create_export(conn, principal, workspace_id, idempotency_key)

    @router.get(prefix + "/exports/{job_id}")
    def status(request: Request, workspace_id: str, job_id: str) -> Any:
        with engine.begin() as conn:
            return lifecycle.export_view(
                lifecycle.export_row(conn, actor(request), workspace_id, job_id)
            )

    @router.delete(prefix + "/exports/{job_id}")
    def revoke(request: Request, workspace_id: str, job_id: str) -> Any:
        with engine.begin() as conn:
            principal = actor(request)
            lock_workspace(conn, principal, workspace_id)
            row = lifecycle.export_row(conn, principal, workspace_id, job_id)
            conn.execute(
                update(s.exports)
                .where(s.exports.c.workspace_id == workspace_id, s.exports.c.id == row["id"])
                .values(status="revoked", error_code=None)
            )
            return lifecycle.export_view(
                lifecycle.export_row(conn, principal, workspace_id, job_id)
            )

    @router.get(prefix + "/exports/{job_id}/download")
    def download(request: Request, workspace_id: str, job_id: str) -> Response:
        with engine.begin() as conn:
            principal = actor(request)
            lifecycle.owner(conn, principal, workspace_id)
            lifecycle.recent(conn, principal, request.session.get("sid"))
            row = lifecycle.export_row(conn, principal, workspace_id, job_id)
            if lifecycle.export_view(row)["status"] != "ready":
                raise DomainError(410, "export_unavailable")
            try:
                body = lifecycle.archive_store(config).get(
                    workspace_id, row["blob_id"], limit=lifecycle.ARCHIVE_LIMIT
                )
                if (
                    len(body) != row["byte_count"]
                    or hashlib.sha256(body).hexdigest() != row["sha256"]
                ):
                    raise OSError("integrity")
            except (OSError, ValueError):
                raise DomainError(410, "export_unavailable") from None
            return Response(
                body,
                media_type="application/zip",
                headers={
                    "Content-Disposition": 'attachment; filename="fieldnotes-export.zip"',
                    "Cache-Control": "private, no-store",
                },
            )

    @router.get("/account/erasure")
    def erasures(request: Request) -> Any:
        with engine.begin() as conn:
            return lifecycle.erasure_status(conn, actor(request))

    @router.post(prefix + "/erase", status_code=202)
    def erase(request: Request, workspace_id: str, payload: Confirmation) -> Any:
        with engine.begin() as conn:
            principal = actor(request)
            lifecycle.recent(conn, principal, request.session.get("sid"))
            return lifecycle.erase_workspace(conn, principal, workspace_id, payload.confirmation)

    @router.post("/account/erase", status_code=202)
    def close(request: Request, payload: Confirmation) -> Any:
        with engine.begin() as conn:
            principal = actor(request)
            lifecycle.recent(conn, principal, request.session.get("sid"))
            return lifecycle.erase_account(
                conn, principal, request.session.get("sid"), payload.confirmation
            )

    return router
