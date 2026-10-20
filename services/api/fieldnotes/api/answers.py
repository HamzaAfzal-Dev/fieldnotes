from collections.abc import Callable
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Header, Request
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import Engine, select
from sqlalchemy.exc import DBAPIError

from fieldnotes.api.search import Filters, SearchInput, retrieve
from fieldnotes.config import Settings
from fieldnotes.domain import answers
from fieldnotes.domain.access import DomainError
from fieldnotes.domain.organization import lock_workspace
from fieldnotes.persistence.schema import answer_runs


class EvidenceHandle(BaseModel):
    model_config = ConfigDict(extra="forbid")
    target_type: Literal["source", "note"]
    evidence_id: str = Field(min_length=1, max_length=100)


class AnswerScope(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["workspace", "sources"]
    source_ids: list[str] = Field(default_factory=list, max_length=20)

    @model_validator(mode="after")
    def valid_scope(self) -> "AnswerScope":
        if (self.kind == "sources") != bool(self.source_ids):
            raise ValueError("Choose sources or the workspace")
        if len(set(self.source_ids)) != len(self.source_ids) or any(
            not value or len(value) > 100 for value in self.source_ids
        ):
            raise ValueError("Invalid source selection")
        return self


class AnswerInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question: str = Field(min_length=1, max_length=4000, pattern=r"\S")
    evidence: list[EvidenceHandle] = Field(default_factory=list, max_length=8)
    scope: AnswerScope | None = None
    consent: bool = Field(strict=True)
    allow_repair: bool = Field(default=False, strict=True)
    provider_id: str | None = Field(default=None, min_length=1, max_length=100)

    @model_validator(mode="after")
    def valid_selection(self) -> "AnswerInput":
        if bool(self.evidence) == (self.scope is not None):
            raise ValueError("Choose passages or a retrieval scope")
        if self.scope is not None and len(self.question) > 1000:
            raise ValueError("Scoped questions are limited to 1000 characters")
        return self


class RecoveryInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    consent: bool = Field(strict=True)
    allow_repair: bool = Field(default=False, strict=True)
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
                **answers.usage(conn, workspace_id, config, principal),
            }

    @router.post("", status_code=202)
    def start(
        request: Request,
        workspace_id: str,
        payload: AnswerInput,
        idempotency_key: Annotated[str | None, Header(max_length=100)] = None,
    ) -> Any:
        principal = actor(request)
        handles = [handle.model_dump() for handle in payload.evidence]
        scope = payload.scope.model_dump() if payload.scope else None
        ranked = None
        if scope is not None:
            # Exact retries must not rerank or depend on provider/index availability.
            with engine.begin() as conn:
                old = answers.replay(
                    conn,
                    principal,
                    workspace_id,
                    payload.question,
                    handles,
                    payload.consent,
                    idempotency_key,
                    payload.provider_id,
                    scope,
                    payload.allow_repair,
                )
                if old is not None:
                    return old
                answers.admit_provider(payload.consent, config, payload.provider_id)
            try:
                ranked = retrieve(
                    engine,
                    principal,
                    workspace_id,
                    SearchInput(
                        query=payload.question,
                        mode="hybrid",
                        limit=50,
                        filters=Filters(**answers.scope_filters(scope)),
                    ),
                    config,
                )
            except DBAPIError as exc:
                if getattr(exc.orig, "sqlstate", None) == "57014":
                    raise DomainError(503, "search_temporarily_unavailable") from None
                raise
        with engine.begin() as conn:
            if actor(request) != principal:
                raise DomainError(401, "authentication_required")
            return answers.create(
                conn,
                principal,
                workspace_id,
                payload.question,
                handles,
                payload.consent,
                idempotency_key,
                config,
                expected_provider=payload.provider_id,
                scope=scope,
                ranked=ranked,
                allow_repair=payload.allow_repair,
            )

    @router.get("/{run_id}")
    def status(request: Request, workspace_id: str, run_id: str) -> Any:
        with engine.begin() as conn:
            return answers.read(conn, actor(request), workspace_id, run_id)

    @router.post("/{run_id}/retry", status_code=202)
    def recover(
        request: Request,
        workspace_id: str,
        run_id: str,
        payload: RecoveryInput,
        idempotency_key: Annotated[str | None, Header(max_length=100)] = None,
    ) -> Any:
        with engine.begin() as conn:
            return answers.create(
                conn,
                actor(request),
                workspace_id,
                "",
                [],
                payload.consent,
                idempotency_key,
                config,
                expected_provider=payload.provider_id,
                allow_repair=payload.allow_repair,
                retry_of=run_id,
            )

    @router.post("/{run_id}/cancel")
    def cancel(request: Request, workspace_id: str, run_id: str) -> Any:
        with engine.begin() as conn:
            return answers.cancel(conn, actor(request), workspace_id, run_id)

    return router
