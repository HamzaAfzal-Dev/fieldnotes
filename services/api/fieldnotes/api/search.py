from collections.abc import Callable
from typing import Any, Literal

from fastapi import APIRouter, Request
from itsdangerous import URLSafeSerializer
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import Engine
from sqlalchemy.exc import DBAPIError

from fieldnotes.domain.access import DomainError, authorize
from fieldnotes.domain.search import evidence, search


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
    mode: Literal["keyword"] = "keyword"
    filters: Filters = Field(default_factory=Filters)
    limit: int = Field(default=20, ge=1, le=50)
    cursor: str | None = Field(default=None, max_length=2048)


def search_router(engine: Engine, actor: Callable[[Request], str], secret: str) -> APIRouter:
    router = APIRouter(prefix="/api/v1/workspaces/{workspace_id}")
    signer = URLSafeSerializer(secret, salt="lexical-search-cursor-v1")

    @router.post("/search")
    def find(request: Request, workspace_id: str, payload: SearchInput) -> Any:
        try:
            with engine.begin() as conn:
                return search(
                    conn,
                    signer,
                    actor(request),
                    workspace_id,
                    payload.query,
                    payload.filters.model_dump(),
                    payload.limit,
                    payload.cursor,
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
