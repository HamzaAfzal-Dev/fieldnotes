from collections.abc import Callable
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Header, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Engine, select

from fieldnotes.config import Settings
from fieldnotes.domain import answers
from fieldnotes.domain.organization import lock_workspace
from fieldnotes.persistence.schema import answer_runs


class EvidenceHandle(BaseModel):
    model_config = ConfigDict(extra="forbid")
    target_type: Literal["source", "note"]
    evidence_id: str = Field(min_length=1, max_length=100)


class AnswerInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question: str = Field(min_length=1, max_length=4000, pattern=r"\S")
    evidence: list[EvidenceHandle] = Field(min_length=1, max_length=8)
    consent: bool = Field(strict=True)
    provider_id: str | None = Field(default=None, min_length=1, max_length=100)


def answers_router(engine: Engine, actor: Callable[[Request], str], config: Settings) -> APIRouter:
    router = APIRouter(prefix="/api/v1/workspaces/{workspace_id}/answers")

    @router.get("")
    def recent(request: Request, workspace_id: str) -> Any:
        principal = actor(request)
        with engine.begin() as conn:
            lock_workspace(conn, principal, workspace_id)
            rows = (
                conn.execute(
                    select(
                        answer_runs.c.id,
                        answer_runs.c.question,
                        answer_runs.c.status,
                        answer_runs.c.created_at,
                    )
                    .where(
                        answer_runs.c.workspace_id == workspace_id,
                        answer_runs.c.actor_id == principal,
                    )
                    .order_by(answer_runs.c.created_at.desc(), answer_runs.c.id)
                    .limit(20)
                )
                .mappings()
                .all()
            )
            return {
                "items": [dict(row) for row in rows],
                **answers.usage(conn, workspace_id, config),
            }

    @router.post("", status_code=202)
    def start(
        request: Request,
        workspace_id: str,
        payload: AnswerInput,
        idempotency_key: Annotated[str | None, Header(max_length=100)] = None,
    ) -> Any:
        with engine.begin() as conn:
            return answers.create(
                conn,
                actor(request),
                workspace_id,
                payload.question,
                [handle.model_dump() for handle in payload.evidence],
                payload.consent,
                idempotency_key,
                config,
                expected_provider=payload.provider_id,
            )

    @router.get("/{run_id}")
    def status(request: Request, workspace_id: str, run_id: str) -> Any:
        with engine.begin() as conn:
            return answers.read(conn, actor(request), workspace_id, run_id)

    @router.post("/{run_id}/cancel")
    def cancel(request: Request, workspace_id: str, run_id: str) -> Any:
        with engine.begin() as conn:
            return answers.cancel(conn, actor(request), workspace_id, run_id)

    return router
