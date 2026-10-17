"""Authorized lexical/hybrid retrieval and immutable evidence lookup."""

import hashlib
import json
import re
import unicodedata
from dataclasses import dataclass
from datetime import timedelta
from typing import Any, Literal
from urllib.parse import urlencode

from itsdangerous import BadSignature, URLSafeSerializer
from sqlalchemy import Connection, delete, func, select, text

from fieldnotes.domain.access import DomainError
from fieldnotes.domain.organization import lock_workspace
from fieldnotes.persistence.schema import (
    collections,
    memberships,
    note_chunks,
    notes,
    now,
    revisions,
    search_snapshots,
    source_chunks,
    source_generations,
    sources,
    tags,
    uid,
)
from fieldnotes.retrieval.chunks import VERSION
from fieldnotes.retrieval.indexing import Kind, indexed
from fieldnotes.retrieval.semantic import (
    BRANCH_LIMIT,
    fuse,
    interleave,
    semantic_coverage,
    vector_candidates,
)
from fieldnotes.retrieval.semantic import (
    RETRIEVER as SEMANTIC_RETRIEVER,
)

RETRIEVER = "simple-fts-title-body-source-labels-v2"
MAX_RESULTS = 200


def evidence(
    conn: Connection,
    workspace: str,
    kind: Literal["source", "note"],
    evidence_id: str,
    active_only: bool = False,
) -> dict[str, Any]:
    chunks, parent, versions = (
        (source_chunks, sources, source_generations)
        if kind == "source"
        else (note_chunks, notes, revisions)
    )
    parent_key = chunks.c.source_id if kind == "source" else chunks.c.note_id
    version_key = chunks.c.generation_id if kind == "source" else chunks.c.revision_id
    pointer = parent.c.active_generation_id if kind == "source" else parent.c.current_revision_id
    joined = chunks.join(
        parent, (parent.c.workspace_id == chunks.c.workspace_id) & (parent.c.id == parent_key)
    ).join(
        versions,
        (versions.c.workspace_id == chunks.c.workspace_id)
        & ((versions.c.source_id if kind == "source" else versions.c.note_id) == parent_key)
        & (versions.c.id == version_key),
    )
    query = (
        select(
            chunks,
            (parent.c.title if kind == "source" else versions.c.title).label("title"),
            pointer.label("current_version"),
            (versions.c.revision_id if kind == "source" else versions.c.id).label(
                "revision_id_value"
            ),
        )
        .select_from(joined)
        .where(
            chunks.c.workspace_id == workspace,
            chunks.c.id == evidence_id,
            parent.c.deleted_at.is_(None),
        )
    )
    if active_only:
        query = query.where(pointer == version_key, chunks.c.chunker_version == VERSION)
    row = conn.execute(query).mappings().first()
    if row is None:
        raise DomainError(404, "not_found")
    parent_id = row["source_id" if kind == "source" else "note_id"]
    version = row["generation_id" if kind == "source" else "revision_id"]
    parameters = {"generation_id": version, "start_char": row["start_char"]}
    if row["page_number"] is not None:
        parameters["page_number"] = row["page_number"]
    return {
        "evidence_id": row["id"],
        "target_type": kind,
        "target_id": parent_id,
        "title": row["title"],
        "origin": "imported" if kind == "source" else "authored",
        "generation_id": version if kind == "source" else None,
        "revision_id": row["revision_id_value"],
        "chunker_version": row["chunker_version"],
        "text": row["text"],
        "text_sha256": row["text_sha256"],
        "start_char": row["start_char"],
        "end_char": row["end_char"],
        "page_number": row["page_number"],
        "heading": row["heading"],
        "is_current": version == row["current_version"],
        "reader_url": f"/sources/{parent_id}?" + urlencode(parameters)
        if kind == "source"
        else f"/notes/{parent_id}",
        "evidence_url": f"/evidence/{kind}/{row['id']}",
    }


def validate_filters(conn: Connection, workspace: str, filters: dict[str, Any]) -> None:
    for key, table in [("collection_ids", collections), ("tag_ids", tags), ("source_ids", sources)]:
        ids = filters[key]
        if not ids:
            continue
        query = select(table.c.id).where(table.c.workspace_id == workspace, table.c.id.in_(ids))
        if table is sources:
            query = query.where(sources.c.deleted_at.is_(None))
        if len(list(conn.scalars(query))) != len(ids):
            raise DomainError(404, "not_found")


def candidates(
    conn: Connection, workspace: str, query: str, filters: dict[str, Any], kind: str
) -> list[dict[str, Any]]:
    if kind not in filters["types"] or (kind == "note" and filters["source_ids"]):
        return []
    table, parent, parent_key, version_key, pointer = (
        ("source_chunks", "sources", "source_id", "generation_id", "active_generation_id")
        if kind == "source"
        else ("note_chunks", "notes", "note_id", "revision_id", "current_revision_id")
    )
    extra = ""
    parameters: dict[str, Any] = {"workspace": workspace, "query": query, "version": VERSION}
    if filters["source_ids"]:
        extra += " AND p.id = ANY(:source_ids)"
        parameters["source_ids"] = filters["source_ids"]
    for key, membership, label in [
        ("collection_ids", kind + "_collections", "collection_id"),
        ("tag_ids", kind + "_tags", "tag_id"),
    ]:
        for index, value in enumerate(filters[key]):
            name = f"{key}_{index}"
            extra += (
                f" AND EXISTS (SELECT 1 FROM {membership} m "
                f"WHERE m.workspace_id=p.workspace_id AND m.{kind}_id=p.id "
                f"AND m.{label}=:{name})"
            )
            parameters[name] = value
    # Carry matched fields into ranking instead of looking up each chunk/parent again.
    # The title branch excludes body matches, preserving UNION's deduplication while
    # avoiding its sort. Both branches retain independent indexable match paths.
    # Identifiers above are fixed server literals. All private input is parameterized.
    statement = text(f"""
      WITH q AS (SELECT websearch_to_tsquery('simple', :query) AS value),
      eligible AS NOT MATERIALIZED (
        SELECT p.* FROM {parent} p WHERE p.workspace_id=:workspace
          AND p.deleted_at IS NULL {extra}
      ), matched AS (
        SELECT c.id, p.id AS parent_id, c.ordinal, c.start_char, c.end_char,
          c.lexical_vector, p.title, true AS body_match
        FROM {table} c JOIN eligible p ON p.workspace_id=c.workspace_id
          AND p.id=c.{parent_key} AND p.{pointer}=c.{version_key}, q
        WHERE c.workspace_id=:workspace AND c.chunker_version=:version
          AND c.lexical_vector @@ q.value
        UNION ALL
        SELECT c.id, p.id AS parent_id, c.ordinal, c.start_char, c.end_char,
          c.lexical_vector, p.title, false AS body_match
        FROM eligible p JOIN {table} c ON p.workspace_id=c.workspace_id
          AND p.id=c.{parent_key} AND p.{pointer}=c.{version_key}, q
        WHERE c.workspace_id=:workspace AND c.chunker_version=:version AND c.ordinal=0
          AND to_tsvector('simple', p.title) @@ q.value AND NOT (c.lexical_vector @@ q.value)
      ), hits AS (
        SELECT id, parent_id, ordinal, start_char, end_char, body_match,
          ts_rank_cd(setweight(to_tsvector('simple', title), 'A') ||
                     setweight(lexical_vector, 'B'), q.value, 32) AS rank
        FROM matched, q
      ), diverse AS (
        SELECT *, row_number() OVER (PARTITION BY parent_id
          ORDER BY body_match DESC, rank DESC, ordinal) AS position FROM hits
      ) SELECT * FROM diverse WHERE position <= 3 ORDER BY rank DESC, parent_id, ordinal LIMIT 601
    """)
    return [
        dict(row) | {"target_type": kind} for row in conn.execute(statement, parameters).mappings()
    ]


def preview(value: dict[str, Any], query: str) -> dict[str, Any]:
    # A display hint only: PostgreSQL decides matches/rank. The excerpt always
    # remains an exact slice, including markup, with code-point provenance.
    words = re.findall(r"\w+", query)[:30]
    match = (
        re.search(
            r"\b(?:" + "|".join(re.escape(word) for word in words) + r")\b",
            value["text"],
            re.IGNORECASE,
        )
        if words
        else None
    )
    start = max(0, match.start() - 100) if match else 0
    end = min(start + 600, len(value["text"]))
    return {key: item for key, item in value.items() if key != "text"} | {
        "excerpt": value["text"][start:end],
        "excerpt_start_char": value["start_char"] + start,
        "excerpt_end_char": value["start_char"] + end,
        "excerpt_has_more": start > 0 or end < len(value["text"]),
    }


def coverage(conn: Connection, workspace: str) -> dict[str, int]:
    result: dict[str, int] = {}
    parents: list[tuple[Kind, Any]] = [("source", sources), ("note", notes)]
    for kind, parent in parents:
        pointer = (
            parent.c.active_generation_id if kind == "source" else parent.c.current_revision_id
        )
        result["pending_" + kind + "s"] = int(
            conn.scalar(
                select(func.count())
                .select_from(parent)
                .where(
                    parent.c.workspace_id == workspace,
                    parent.c.deleted_at.is_(None),
                    pointer.is_not(None),
                    ~indexed(parent.c.workspace_id, parent.c.id, pointer, kind),
                )
            )
            or 0
        )
    return result


def request_identity(query: str, filters: dict[str, Any], limit: int, mode: str) -> tuple[str, str]:
    query = unicodedata.normalize("NFC", query.strip())
    if not query or any(ord(c) < 32 for c in query):
        raise DomainError(422, "invalid_query")
    return query, hashlib.sha256(
        json.dumps(
            [query, filters, limit, RETRIEVER, VERSION, mode]
            + ([SEMANTIC_RETRIEVER] if mode != "keyword" else []),
            sort_keys=True,
        ).encode()
    ).hexdigest()


@dataclass(frozen=True)
class RankedSearch:
    workspace: str
    actor: str
    fingerprint: str
    entries: list[dict[str, Any]]
    truncated: bool
    effective_mode: str
    degraded_reason: str | None
    profile: str | None


def relaxed_query(conn: Connection, query: str) -> str | None:
    # Only hybrid's empty lexical branch may broaden a plain-language query.
    # Explicit web-search syntax must not be silently rewritten.
    if '"' in query or re.search(r"\bOR\b|(?<!\w)-", query, re.IGNORECASE):
        return None
    terms = list(
        conn.scalars(
            text("""
              SELECT DISTINCT lower(token) AS term
              FROM ts_debug('pg_catalog.english', :query)
              WHERE cardinality(lexemes)>0 ORDER BY term LIMIT 17
            """),
            {"query": query},
        )
    )
    if not 2 <= len(terms) <= 16:
        return None
    # Keep original tokens, not English stems: stored vectors use 'simple'.
    # Values remain bound SQL parameters through candidates/websearch_to_tsquery.
    return " OR ".join('"' + term.replace('"', '""') + '"' for term in terms)


def relaxed_candidates(
    conn: Connection, workspace: str, query: str, filters: dict[str, Any]
) -> list[dict[str, Any]]:
    relaxed = relaxed_query(conn, query)
    if relaxed is None:
        return []
    return candidates(conn, workspace, relaxed, filters, "source") + candidates(
        conn, workspace, relaxed, filters, "note"
    )


def rank_search(
    conn: Connection,
    actor: str,
    workspace: str,
    query: str,
    filters: dict[str, Any],
    limit: int,
    mode: str = "keyword",
    profile: str | None = None,
    vector: list[float] | None = None,
    degraded_reason: str | None = None,
) -> RankedSearch:
    # Speculative read only. No private result or snapshot escapes until search()
    # reauthorizes and rechecks live evidence under the ordinary publication locks.
    if (
        conn.scalar(
            select(memberships.c.user_id).where(
                memberships.c.user_id == actor,
                memberships.c.workspace_id == workspace,
                memberships.c.status == "active",
            )
        )
        is None
    ):
        raise DomainError(404, "not_found")
    query, fingerprint = request_identity(query, filters, limit, mode)
    validate_filters(conn, workspace, filters)
    conn.execute(text("SET LOCAL statement_timeout = '2000ms'"))
    tree = conn.scalar(
        text("SELECT querytree(websearch_to_tsquery('simple', :query))"), {"query": query}
    )
    hits = (
        []
        if tree in {"", "T"}
        else candidates(conn, workspace, query, filters, "source")
        + candidates(conn, workspace, query, filters, "note")
    )
    hits.sort(
        key=lambda item: (
            -item["rank"],
            item["target_type"],
            item["parent_id"],
            item["ordinal"],
        )
    )
    effective_mode = "keyword"
    branch_truncated = False
    if mode != "keyword" and vector is not None and profile is not None:
        semantic = vector_candidates(conn, workspace, filters, "source", profile, vector)
        semantic += vector_candidates(conn, workspace, filters, "note", profile, vector)
        semantic.sort(key=lambda h: (-h["rank"], h["target_type"], h["parent_id"], h["ordinal"]))
        if semantic:
            rescued = False
            if mode == "hybrid" and not hits:
                hits = relaxed_candidates(conn, workspace, query, filters)
                rescued = bool(hits)
                hits.sort(
                    key=lambda h: (-h["rank"], h["target_type"], h["parent_id"], h["ordinal"])
                )
            branch_truncated = len(semantic) > BRANCH_LIMIT or (
                mode == "hybrid" and len(hits) > BRANCH_LIMIT
            )
            if mode == "hybrid":
                hits = interleave(hits, semantic) if rescued else fuse(hits, semantic)
            else:
                hits = semantic[:BRANCH_LIMIT]
            effective_mode = mode
        else:
            degraded_reason = "semantic_index_not_ready"
    chosen: list[dict[str, Any]] = []
    for hit in hits:
        if (
            sum(
                item["target_type"] == hit["target_type"] and item["parent_id"] == hit["parent_id"]
                for item in chosen
            )
            >= 3
        ):
            continue
        if any(
            item["target_type"] == hit["target_type"]
            and item["parent_id"] == hit["parent_id"]
            and item["start_char"] < hit["end_char"]
            and hit["start_char"] < item["end_char"]
            # Adjacent canonical chunks intentionally overlap. In meaning modes,
            # discard only evidence already contained in a higher-ranked passage;
            # partial overlap can carry several thousand new characters.
            and (
                effective_mode == "keyword"
                or item["start_char"] <= hit["start_char"]
                and hit["end_char"] <= item["end_char"]
            )
            for item in chosen
        ):
            continue
        chosen.append(hit)
        if len(chosen) > MAX_RESULTS:
            break
    truncated = branch_truncated or len(chosen) > MAX_RESULTS or len(hits) >= 601
    entries = [
        {"id": item["id"], "target_type": item["target_type"]} for item in chosen[:MAX_RESULTS]
    ]
    return RankedSearch(
        workspace, actor, fingerprint, entries, truncated, effective_mode, degraded_reason, profile
    )


def search(
    conn: Connection,
    signer: URLSafeSerializer,
    actor: str,
    workspace: str,
    query: str,
    filters: dict[str, Any],
    limit: int,
    cursor: str | None,
    mode: str = "keyword",
    *,
    ranked: RankedSearch | None = None,
) -> dict[str, Any]:
    lock_workspace(conn, actor, workspace)
    query, fingerprint = request_identity(query, filters, limit, mode)
    validate_filters(conn, workspace, filters)
    if cursor is None:
        conn.execute(text("SET LOCAL statement_timeout = '2000ms'"))
    timestamp = now()
    conn.execute(
        delete(search_snapshots).where(
            search_snapshots.c.workspace_id == workspace,
            search_snapshots.c.actor_id == actor,
            search_snapshots.c.expires_at <= timestamp,
        )
    )
    offset = 0
    if cursor:
        try:
            space, user, snapshot_id, offset = signer.loads(cursor)
            if space != workspace or user != actor or not isinstance(offset, int) or offset < 0:
                raise DomainError(400, "invalid_cursor")
        except (BadSignature, TypeError, ValueError):
            raise DomainError(400, "invalid_cursor") from None
        snapshot = (
            conn.execute(
                select(search_snapshots).where(
                    search_snapshots.c.workspace_id == workspace,
                    search_snapshots.c.actor_id == actor,
                    search_snapshots.c.id == snapshot_id,
                )
            )
            .mappings()
            .first()
        )
        if snapshot is None:
            raise DomainError(410, "search_expired")
        if snapshot["fingerprint"] != fingerprint:
            raise DomainError(400, "invalid_cursor")
        entries, truncated = snapshot["entries"], snapshot["truncated"]
        effective_mode = snapshot["effective_mode"]
        degraded_reason = snapshot["degraded_reason"]
        profile = snapshot["embedding_profile_id"]
    else:
        if ranked is None or (ranked.workspace, ranked.actor, ranked.fingerprint) != (
            workspace,
            actor,
            fingerprint,
        ):
            raise DomainError(400, "invalid_search_candidates")
        entries, truncated = ranked.entries, ranked.truncated
        effective_mode, degraded_reason, profile = (
            ranked.effective_mode,
            ranked.degraded_reason,
            ranked.profile,
        )
        snapshot_id = uid()
        old = list(
            conn.scalars(
                select(search_snapshots.c.id)
                .where(
                    search_snapshots.c.workspace_id == workspace,
                    search_snapshots.c.actor_id == actor,
                )
                .order_by(search_snapshots.c.created_at.desc())
                .offset(19)
            )
        )
        if old:
            conn.execute(
                delete(search_snapshots).where(
                    search_snapshots.c.workspace_id == workspace, search_snapshots.c.id.in_(old)
                )
            )
        conn.execute(
            search_snapshots.insert().values(
                workspace_id=workspace,
                id=snapshot_id,
                actor_id=actor,
                fingerprint=fingerprint,
                entries=entries,
                truncated=truncated,
                effective_mode=effective_mode,
                degraded_reason=degraded_reason,
                embedding_profile_id=profile,
                created_at=timestamp,
                expires_at=timestamp + timedelta(minutes=10),
            )
        )
    items: list[dict[str, Any]] = []
    while offset < len(entries) and len(items) < limit:
        entry = entries[offset]
        offset += 1
        try:
            item = evidence(conn, workspace, entry["target_type"], entry["id"], active_only=True)
            # Organization changes also remove an item from an existing query page.
            parent = item["target_id"]
            kind = item["target_type"]
            if kind in {"source", "note"}:
                for key, table, label in [
                    ("collection_ids", kind + "_collections", "collection_id"),
                    ("tag_ids", kind + "_tags", "tag_id"),
                ]:
                    ids = filters[key]
                    if ids and conn.scalar(
                        text(
                            f"SELECT count(*) FROM {table} WHERE workspace_id=:space "
                            f"AND {kind}_id=:note AND {label}=ANY(:ids)"
                        ),
                        {"space": workspace, "note": parent, "ids": ids},
                    ) != len(ids):
                        break
                else:
                    items.append(preview(item, query))
                continue
            items.append(preview(item, query))
        except DomainError as exc:
            if exc.status != 404:
                raise
    has_more = offset < len(entries)
    return {
        "items": items,
        "has_more": has_more,
        "next_cursor": signer.dumps([workspace, actor, snapshot_id, offset]) if has_more else None,
        "query_snapshot_id": snapshot_id,
        "effective_mode": effective_mode,
        "degraded_reason": degraded_reason,
        "embedding_profile_id": profile,
        "semantic_is_fake": degraded_reason == "deterministic_fake",
        "retriever_version": RETRIEVER if effective_mode == "keyword" else SEMANTIC_RETRIEVER,
        "truncated": truncated,
        **coverage(conn, workspace),
        **semantic_coverage(conn, workspace, profile),
    }
