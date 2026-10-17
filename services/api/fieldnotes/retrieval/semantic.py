"""Leased local embedding work; active revision, membership and deletion publication fences."""

from datetime import timedelta
from typing import Any

from sqlalchemy import Connection, Engine, text, update
from sqlalchemy.dialects.postgresql import insert

from fieldnotes.domain.access import DomainError
from fieldnotes.domain.organization import lock_workspace
from fieldnotes.persistence.schema import (
    embedding_profiles,
    note_embeddings,
    now,
    source_embeddings,
    uid,
)
from fieldnotes.providers.embeddings import Embedder, EmbeddingUnavailable, normalized
from fieldnotes.retrieval.chunks import VERSION

RETRIEVER = "hybrid-rrf60-rescue-interleave-exact-cosine-v4"
BRANCH_LIMIT = 50


def tables(kind: str) -> tuple[str, str, str, str, str]:
    if kind == "source":
        return "source_chunks", "sources", "source_id", "generation_id", "active_generation_id"
    if kind == "note":
        return "note_chunks", "notes", "note_id", "revision_id", "current_revision_id"
    raise ValueError("Invalid evidence kind")


def eligible_sql(kind: str) -> str:
    chunks, parent, key, version, pointer = tables(kind)
    versions = "source_generations" if kind == "source" else "note_revisions"
    # Source generations carry the revision FK; resolve the author from that revision.
    author_join = (
        "JOIN source_revisions r ON r.workspace_id=g.workspace_id "
        "AND r.source_id=g.source_id AND r.id=g.revision_id"
        if kind == "source"
        else ""
    )
    author = "r.created_by" if kind == "source" else "g.created_by"
    return f"""FROM {chunks} c JOIN {parent} p ON p.workspace_id=c.workspace_id
      AND p.id=c.{key} AND p.{pointer}=c.{version}
      JOIN {versions} g ON g.workspace_id=c.workspace_id AND g.{key}=p.id
        AND g.id=c.{version} {author_join}
      JOIN memberships m ON m.workspace_id=c.workspace_id AND m.user_id={author}
        AND m.status='active'
      WHERE p.deleted_at IS NULL AND c.chunker_version=:chunker"""


def claim_batch(
    engine: Engine, embedder: Embedder, kind: str, workspace: str | None = None
) -> list[dict[str, Any]]:
    table = source_embeddings if kind == "source" else note_embeddings
    scope = " AND c.workspace_id=:workspace" if workspace else ""
    params = {"profile": embedder.profile_id, "chunker": VERSION, "workspace": workspace}
    with engine.begin() as conn:
        conn.execute(
            insert(embedding_profiles)
            .values(id=embedder.profile_id, descriptor=embedder.descriptor, created_at=now())
            .on_conflict_do_nothing()
        )
        # Reconciliation itself is repeatable; no private body is copied into job payloads.
        conn.execute(
            text(f"""
          INSERT INTO {table.name}
            (workspace_id, chunk_id, profile_id, input_sha256, next_attempt_at)
          SELECT c.workspace_id, c.id, CAST(:profile AS varchar(64)), c.text_sha256, now()
          {eligible_sql(kind)} {scope}
          AND NOT EXISTS (SELECT 1 FROM {table.name} e WHERE
            e.workspace_id=c.workspace_id AND e.chunk_id=c.id AND e.profile_id=:profile)
          ORDER BY c.workspace_id, c.id LIMIT 64 ON CONFLICT DO NOTHING
        """),
            params,
        )
        author = "r.created_by" if kind == "source" else "g.created_by"
        eligible = eligible_sql(kind).replace(
            "WHERE p.deleted_at",
            f"JOIN {table.name} e ON e.workspace_id=c.workspace_id "
            "AND e.chunk_id=c.id AND e.profile_id=:profile WHERE p.deleted_at",
        )
        rows = list(
            conn.execute(
                text(f"""
          SELECT e.*, c.text, c.{tables(kind)[2]} AS parent_id,
            c.{tables(kind)[3]} AS version_id, {author} AS actor
          {eligible} {scope}
          AND e.vector IS NULL AND e.attempts < 3 AND e.next_attempt_at <= now()
          AND (e.lease_until IS NULL OR e.lease_until <= now())
          ORDER BY e.next_attempt_at, e.chunk_id LIMIT 16 FOR UPDATE OF e SKIP LOCKED
        """),
                params,
            ).mappings()
        )
        claimed = []
        for row in rows:
            token = uid()
            conn.execute(
                update(table)
                .where(
                    table.c.workspace_id == row["workspace_id"],
                    table.c.chunk_id == row["chunk_id"],
                    table.c.profile_id == embedder.profile_id,
                )
                .values(
                    lease_token=token,
                    lease_until=now() + timedelta(seconds=90),
                    attempts=table.c.attempts + 1,
                )
            )
            claimed.append(dict(row) | {"lease_token": token})
        return claimed


def finish_batch(
    engine: Engine,
    embedder: Embedder,
    kind: str,
    jobs: list[dict[str, Any]],
    vectors: list[list[float]] | None,
) -> None:
    table = source_embeddings if kind == "source" else note_embeddings
    if vectors is not None:
        if len(vectors) != len(jobs):
            raise EmbeddingUnavailable()
        vectors = [normalized(v) for v in vectors]
    for index, job in enumerate(jobs):
        with engine.begin() as conn:
            try:
                lock_workspace(conn, job["actor"], job["workspace_id"])
            except DomainError:
                continue
            live = conn.scalar(
                text(f"""
              SELECT c.id {eligible_sql(kind)} AND c.workspace_id=:workspace
                AND c.id=:chunk AND c.text_sha256=:checksum
            """),
                {
                    "workspace": job["workspace_id"],
                    "chunk": job["chunk_id"],
                    "checksum": job["input_sha256"],
                    "chunker": VERSION,
                },
            )
            if not live:
                continue
            conn.execute(
                update(table)
                .where(
                    table.c.workspace_id == job["workspace_id"],
                    table.c.chunk_id == job["chunk_id"],
                    table.c.profile_id == embedder.profile_id,
                    table.c.lease_token == job["lease_token"],
                    table.c.lease_until > now(),
                    table.c.vector.is_(None),
                )
                .values(
                    vector=vectors[index] if vectors is not None else None,
                    lease_token=None,
                    lease_until=None,
                    next_attempt_at=now() + timedelta(seconds=5 * (job["attempts"] + 1)),
                )
            )


def embed_one(engine: Engine, embedder: Embedder, kind: str, workspace: str | None = None) -> bool:
    jobs = claim_batch(engine, embedder, kind, workspace)
    if not jobs:
        return False
    try:
        vectors = embedder.embed([j["text"] for j in jobs])
        finish_batch(engine, embedder, kind, jobs, vectors)
    except EmbeddingUnavailable:
        finish_batch(engine, embedder, kind, jobs, None)
    return True


def vector_candidates(
    conn: Connection,
    workspace: str,
    filters: dict[str, Any],
    kind: str,
    profile: str,
    vector: list[float],
) -> list[dict[str, Any]]:
    if kind not in filters["types"] or (kind == "note" and filters["source_ids"]):
        return []
    chunks, parent, key, version, pointer = tables(kind)
    extra = ""
    params: dict[str, Any] = {
        "workspace": workspace,
        "chunker": VERSION,
        "profile": profile,
        "vector": str(normalized(vector)),
    }
    if filters["source_ids"]:
        extra += " AND p.id=ANY(:source_ids)"
        params["source_ids"] = filters["source_ids"]
    for label in ["collection", "tag"]:
        for index, value in enumerate(filters[label + "_ids"]):
            parameter = f"{label}_{index}"
            extra += f""" AND EXISTS (SELECT 1 FROM {kind}_{label}s m
              WHERE m.workspace_id=p.workspace_id AND m.{key}=p.id
                AND m.{label}_id=:{parameter})"""
            params[parameter] = value
    # Diversify before the pool bound so one long document cannot consume it.
    # Materialize scoped ready parents so completeness is checked once per parent,
    # rather than repeating its embedding joins for each of that parent's chunks.
    # One extra candidate detects truncation; exact search keeps filters in scope.
    return [
        dict(row) | {"target_type": kind}
        for row in conn.execute(
            text(f"""
      WITH eligible AS MATERIALIZED (
        SELECT p.workspace_id, p.id, p.{pointer} FROM {parent} p
        WHERE p.workspace_id=:workspace AND p.deleted_at IS NULL {extra}
          AND NOT EXISTS (SELECT 1 FROM {chunks} x LEFT JOIN {kind}_embeddings y
            ON y.workspace_id=x.workspace_id AND y.chunk_id=x.id AND y.profile_id=:profile
            WHERE x.workspace_id=p.workspace_id AND x.{key}=p.id AND x.{version}=p.{pointer}
              AND x.chunker_version=:chunker AND y.vector IS NULL)
      ), hits AS (
      SELECT c.id, p.id AS parent_id, c.ordinal, c.start_char, c.end_char,
        1 - (e.vector <=> CAST(:vector AS vector(384))) AS rank
      FROM {chunks} c JOIN eligible p ON p.workspace_id=c.workspace_id
        AND p.id=c.{key} AND p.{pointer}=c.{version}
      JOIN {kind}_embeddings e ON e.workspace_id=c.workspace_id AND e.chunk_id=c.id
        AND e.profile_id=:profile AND e.vector IS NOT NULL
      WHERE c.workspace_id=:workspace AND c.chunker_version=:chunker
      ), diverse AS (
        SELECT *, row_number() OVER (PARTITION BY parent_id
          ORDER BY rank DESC, ordinal) AS parent_position FROM hits
      ) SELECT * FROM diverse WHERE parent_position <= 3
      ORDER BY rank DESC, parent_id, ordinal LIMIT 51
    """),
            params,
        ).mappings()
    ]


def fuse(lexical: list[dict[str, Any]], semantic: list[dict[str, Any]]) -> list[dict[str, Any]]:
    hits: dict[tuple[str, str], dict[str, Any]] = {}
    for branch in [lexical[:BRANCH_LIMIT], semantic[:BRANCH_LIMIT]]:
        for rank, item in enumerate(branch, 1):
            key = item["target_type"], item["id"]
            if key not in hits:
                hits[key] = item | {"rank": 0.0}
            hits[key]["rank"] += 1 / (60 + rank)
    return sorted(
        hits.values(), key=lambda h: (-h["rank"], h["target_type"], h["parent_id"], h["ordinal"])
    )


def interleave(
    lexical: list[dict[str, Any]], semantic: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    # A new lexical-only hypothesis must survive branch agreement bias in RRF.
    # Alternate the two bounded rankings; final evidence/diversity guards still apply.
    result: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for index in range(BRANCH_LIMIT):
        for branch in [lexical, semantic]:
            if index < len(branch):
                hit = branch[index]
                key = hit["target_type"], hit["id"]
                if key not in seen:
                    seen.add(key)
                    result.append(hit)
    return result


def semantic_coverage(conn: Connection, workspace: str, profile: str | None) -> dict[str, int]:
    result = {"pending_embeddings": 0, "failed_embeddings": 0}
    if profile is None:
        return result
    for kind in ["source", "note"]:
        chunks, parent, key, version, pointer = tables(kind)
        row = conn.execute(
            text(f"""
          SELECT count(*) FILTER (WHERE e.vector IS NULL) AS pending,
            count(*) FILTER (WHERE e.vector IS NULL AND e.attempts=3
              AND (e.lease_until IS NULL OR e.lease_until<=now())) AS failed
          FROM {chunks} c JOIN {parent} p ON p.workspace_id=c.workspace_id
            AND p.id=c.{key} AND p.{pointer}=c.{version}
          LEFT JOIN {kind}_embeddings e ON e.workspace_id=c.workspace_id
            AND e.chunk_id=c.id AND e.profile_id=:profile
          WHERE c.workspace_id=:workspace AND p.deleted_at IS NULL AND c.chunker_version=:chunker
        """),
            {"workspace": workspace, "profile": profile, "chunker": VERSION},
        ).one()
        result["pending_embeddings"] += row.pending
        result["failed_embeddings"] += row.failed
    return result
