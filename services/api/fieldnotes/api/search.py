from collections.abc import Callable
from typing import Any, Literal

from fastapi import APIRouter, Request
from itsdangerous import URLSafeSerializer
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import Engine
from sqlalchemy.exc import DBAPIError

from fieldnotes.config import Settings
from fieldnotes.domain.access import DomainError, authorize
from fieldnotes.domain.search import RankedSearch, evidence, rank_search, search, validate_filters
from fieldnotes.providers.embeddings import EmbeddingUnavailable, get_embedder
from fieldnotes.retrieval.status import configured_profile, indexing_status, retry_failed


class Filters(BaseModel):
    model_config = ConfigDict(extra="forbid")
    types: list[Literal["source", "note"]] = Field(
        default=["source", "note"], min_length=1, max_length=2
    )
    collection_ids: list[str] = Field(default_factory=list, max_length=10)
    tag_ids: list[str] = Field(default_factory=list, max_length=10)
    source_ids: list[str] = Field(default_factory=list, max_length=20)

    @model_validator(mode="after")
    def unique_filters(self) -> "Filters":
        for name in ["types", "collection_ids", "tag_ids", "source_ids"]:
            values: list[str] = list(getattr(self, name))
            if len(set(values)) != len(values) or any(len(value) > 100 for value in values):
                raise ValueError("Invalid filters")
        return self


class SearchInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    query: str = Field(min_length=1, max_length=1000)
    mode: Literal["keyword", "semantic", "hybrid"] = "keyword"
    filters: Filters = Field(default_factory=Filters)
    limit: int = Field(default=20, ge=1, le=50)
    cursor: str | None = Field(default=None, max_length=2048)


class RetryIndexInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    embedding_profile_id: str = Field(pattern=r"^[a-f0-9]{64}$")


def retrieve(
    engine: Engine, principal: str, workspace_id: str, payload: SearchInput, settings: Settings
) -> RankedSearch | None:
    """Speculative ranking; callers must reauthorize and resolve live evidence."""
    vector = None
    profile = None
    reason = None
    if payload.mode != "keyword" and payload.cursor is None:
        # Authorize the requested scope before inference; no transaction or locks
        # are held while the bounded local subprocess runs. Search reauthorizes.
        with engine.begin() as conn:
            authorize(conn, principal, workspace_id)
            validate_filters(conn, workspace_id, payload.filters.model_dump())
        try:
            embedder = get_embedder(settings)
            if embedder is None:
                reason = "semantic_disabled"
            else:
                profile = embedder.profile_id
                vector = embedder.embed([payload.query.strip()], query=True)[0]
                if embedder.descriptor["provider"] == "deterministic-fake":
                    reason = "deterministic_fake"
        except EmbeddingUnavailable:
            reason = "embedding_unavailable"
    ranked = None
    if payload.cursor is None:
        with (
            engine.connect().execution_options(isolation_level="REPEATABLE READ") as conn,
            conn.begin(),
        ):
            conn.exec_driver_sql("SET TRANSACTION READ ONLY")
            ranked = rank_search(
                conn,
                principal,
                workspace_id,
                payload.query,
                payload.filters.model_dump(),
                payload.limit,
                payload.mode,
                profile,
                vector,
                reason,
            )
    return ranked


def search_router(engine: Engine, actor: Callable[[Request], str], settings: Settings) -> APIRouter:
    router = APIRouter(prefix="/api/v1/workspaces/{workspace_id}")
    signer = URLSafeSerializer(settings.session_secret, salt="lexical-search-cursor-v1")

    @router.get("/indexing")
    def status(request: Request, workspace_id: str) -> Any:
        with engine.begin() as conn:
            principal = actor(request)
            authorize(conn, principal, workspace_id)
            profile, backend = configured_profile(settings)
            return indexing_status(conn, principal, workspace_id, profile, backend)

    @router.post("/indexing/retry", status_code=202)
    def retry_index(request: Request, workspace_id: str, payload: RetryIndexInput) -> Any:
        with engine.begin() as conn:
            principal = actor(request)
            authorize(conn, principal, workspace_id)
            profile, backend = configured_profile(settings)
            if profile is None:
                raise DomainError(409, "semantic_not_configured")
            if profile != payload.embedding_profile_id:
                raise DomainError(409, "embedding_profile_changed")
            changed = retry_failed(conn, principal, workspace_id, profile)
            return {
                "requeued_chunks": changed,
                **indexing_status(conn, principal, workspace_id, profile, backend),
            }

    @router.post("/search")
    def find(request: Request, workspace_id: str, payload: SearchInput) -> Any:
        principal = actor(request)
        try:
            ranked = retrieve(engine, principal, workspace_id, payload, settings)
            with engine.begin() as conn:
                # A logout/expiry during ranking or inference must not publish a result.
                if actor(request) != principal:
                    raise DomainError(401, "authentication_required")
                return search(
                    conn,
                    signer,
                    principal,
                    workspace_id,
                    payload.query,
                    payload.filters.model_dump(),
                    payload.limit,
                    payload.cursor,
                    payload.mode,
                    ranked=ranked,
                )
        except DBAPIError as exc:
            if getattr(exc.orig, "sqlstate", None) == "57014":
                raise DomainError(503, "search_temporarily_unavailable") from None
            raise

    @router.get("/evidence/{kind}/{evidence_id}")
    def get_evidence(
        request: Request, workspace_id: str, kind: Literal["source", "note"], evidence_id: str
    ) -> Any:
        with engine.begin() as conn:
            authorize(conn, actor(request), workspace_id)
            return evidence(conn, workspace_id, kind, evidence_id)

    return router
