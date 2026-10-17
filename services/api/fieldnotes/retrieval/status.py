"""Current-profile indexing readiness and bounded, authorized recovery."""

from typing import Any

from sqlalchemy import Connection, exists, func, literal, select, text, update

from fieldnotes.config import Settings
from fieldnotes.domain.access import authorize
from fieldnotes.domain.organization import lock_workspace
from fieldnotes.persistence.schema import (
    note_chunks,
    note_embeddings,
    note_indexes,
    now,
    source_chunks,
    source_embeddings,
    source_indexes,
)
from fieldnotes.providers.embeddings import EmbeddingUnavailable, get_embedder
from fieldnotes.retrieval.chunks import VERSION
from fieldnotes.retrieval.semantic import eligible_sql, tables

RETRY_LIMIT = 64


def configured_profile(settings: Settings) -> tuple[str | None, str]:
    try:
        provider = get_embedder(settings)
        if provider is None:
            return None, "disabled"
        return provider.profile_id, (
            "test" if provider.descriptor["provider"] == "deterministic-fake" else "local"
        )
    except EmbeddingUnavailable:
        return None, "unavailable"


def semantic_ready(
    kind: str, workspace: Any, parent: Any, version: Any, profile: str | None
) -> Any:
    if profile is None:
        return literal(False)
    chunks, embeddings, indexes = (
        (source_chunks, source_embeddings, source_indexes)
        if kind == "source"
        else (note_chunks, note_embeddings, note_indexes)
    )
    key, version_key = tables(kind)[2:4]
    completed = (
        select(func.count())
        .select_from(
            chunks.join(
                embeddings,
                (embeddings.c.workspace_id == chunks.c.workspace_id)
                & (embeddings.c.chunk_id == chunks.c.id)
                & (embeddings.c.profile_id == profile)
                & embeddings.c.vector.is_not(None),
            )
        )
        .where(
            chunks.c.workspace_id == workspace,
            chunks.c[key] == parent,
            chunks.c[version_key] == version,
            chunks.c.chunker_version == VERSION,
        )
        .correlate_except(chunks, embeddings)
        .scalar_subquery()
    )
    return exists(
        select(1)
        .where(
            indexes.c.workspace_id == workspace,
            indexes.c[key] == parent,
            indexes.c[version_key] == version,
            indexes.c.chunker_version == VERSION,
            indexes.c.chunk_count > 0,
            indexes.c.chunk_count == completed,
        )
        .correlate_except(indexes)
    )


def indexing_status(
    conn: Connection, actor: str, workspace: str, profile: str | None, backend: str
) -> dict[str, Any]:
    authorize(conn, actor, workspace)
    result: dict[str, Any] = {
        "embedding_profile_id": profile,
        "backend": backend,
        "documents": 0,
        "ready_documents": 0,
        "waiting_for_keyword": 0,
        "chunks": 0,
        "ready_chunks": 0,
        "pending_chunks": 0,
        "failed_chunks": 0,
        "retryable_chunks": 0,
    }
    for kind in ["source", "note"]:
        chunks, parent, key, version, pointer = tables(kind)
        rows = conn.execute(
            text(f"""
          SELECT p.id, i.chunk_count, count(c.id) AS total,
            count(e.vector) AS ready,
            count(*) FILTER (WHERE e.vector IS NULL AND e.attempts=3
              AND (e.lease_until IS NULL OR e.lease_until<=now())) AS failed
          FROM {parent} p LEFT JOIN {kind}_lexical_indexes i
            ON i.workspace_id=p.workspace_id AND i.{key}=p.id
              AND i.{version}=p.{pointer} AND i.chunker_version=:chunker
          LEFT JOIN {chunks} c ON c.workspace_id=p.workspace_id AND c.{key}=p.id
            AND c.{version}=p.{pointer} AND c.chunker_version=:chunker
          LEFT JOIN {kind}_embeddings e ON e.workspace_id=c.workspace_id
            AND e.chunk_id=c.id AND e.profile_id=:profile
          WHERE p.workspace_id=:workspace AND p.deleted_at IS NULL
          GROUP BY p.id, i.chunk_count
        """),
            {"workspace": workspace, "chunker": VERSION, "profile": profile},
        ).mappings()
        for row in rows:
            result["documents"] += 1
            result["waiting_for_keyword"] += row["chunk_count"] is None
            result["chunks"] += row["total"]
            if profile is not None:
                result["ready_documents"] += bool(
                    row["total"] > 0 and row["chunk_count"] == row["total"] == row["ready"]
                )
                result["ready_chunks"] += row["ready"]
                result["pending_chunks"] += row["total"] - row["ready"]
                result["failed_chunks"] += row["failed"]
        if profile is not None:
            result["retryable_chunks"] += (
                conn.scalar(
                    text(f"""
                SELECT count(*) {_retryable_sql(kind)} AND c.workspace_id=:workspace
            """),
                    {"workspace": workspace, "chunker": VERSION, "profile": profile},
                )
                or 0
            )
    return result


def _retryable_sql(kind: str) -> str:
    return (
        eligible_sql(kind).replace(
            "WHERE p.deleted_at",
            f"JOIN {kind}_embeddings e "
            "ON e.workspace_id=c.workspace_id AND e.chunk_id=c.id AND e.profile_id=:profile "
            "WHERE p.deleted_at",
        )
        + """ AND e.vector IS NULL AND e.attempts=3
      AND (e.lease_until IS NULL OR e.lease_until<=now())"""
    )


def retry_failed(conn: Connection, actor: str, workspace: str, profile: str) -> int:
    lock_workspace(conn, actor, workspace)
    changed = 0
    for kind, table in [("source", source_embeddings), ("note", note_embeddings)]:
        if changed == RETRY_LIMIT:
            break
        ids = list(
            conn.scalars(
                text(f"""
          SELECT e.chunk_id {_retryable_sql(kind)} AND c.workspace_id=:workspace
          ORDER BY e.chunk_id LIMIT :limit FOR UPDATE OF e SKIP LOCKED
        """),
                {
                    "profile": profile,
                    "chunker": VERSION,
                    "workspace": workspace,
                    "limit": RETRY_LIMIT - changed,
                },
            )
        )
        if ids:
            conn.execute(
                update(table)
                .where(
                    table.c.workspace_id == workspace,
                    table.c.profile_id == profile,
                    table.c.chunk_id.in_(ids),
                )
                .values(
                    attempts=0,
                    lease_token=None,
                    lease_until=None,
                    next_attempt_at=now(),
                )
            )
            changed += len(ids)
    return changed
