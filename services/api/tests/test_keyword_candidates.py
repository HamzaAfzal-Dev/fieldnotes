"""Exact candidate/rank parity with the frozen pre-optimization PostgreSQL query."""

from pathlib import Path
from typing import Any

from sqlalchemy import Connection, create_engine, text

from fieldnotes.domain.notes import write_note
from fieldnotes.domain.search import candidates
from fieldnotes.providers.blobs import LocalBlobStore
from fieldnotes.retrieval.chunks import VERSION
from fieldnotes.retrieval.evaluation_runner import owner, sandbox, seed
from fieldnotes.retrieval.indexing import publish_index
from fieldnotes.retrieval.stress_corpus import load_stress_suite

LEGACY = (Path(__file__).parent / "fixtures/lexical_candidates_v2.sql").read_text()


def legacy(
    conn: Connection, workspace: str, query: str, filters: dict[str, Any], kind: str
) -> list[dict[str, Any]]:
    if kind not in filters["types"] or kind == "note" and filters["source_ids"]:
        return []
    names = {
        "source": (
            "sources",
            "source_chunks",
            "source_id",
            "generation_id",
            "active_generation_id",
        ),
        "note": ("notes", "note_chunks", "note_id", "revision_id", "current_revision_id"),
    }
    parent, table, parent_key, version_key, pointer = names[kind]
    params = {"workspace": workspace, "query": query, "version": VERSION}
    extra = ""
    if filters["source_ids"]:
        extra += " AND p.id = ANY(:source_ids)"
        params["source_ids"] = filters["source_ids"]
    for label in ["collection", "tag"]:
        for index, value in enumerate(filters[label + "_ids"]):
            key = f"{label}_{index}"
            extra += (
                f" AND EXISTS (SELECT 1 FROM {kind}_{label}s m "
                f"WHERE m.workspace_id=p.workspace_id AND m.{kind}_id=p.id "
                f"AND m.{label}_id=:{key})"
            )
            params[key] = value
    statement = text(
        LEGACY.format(
            parent=parent,
            table=table,
            parent_key=parent_key,
            version_key=version_key,
            pointer=pointer,
            extra=extra,
        )
    )
    return [dict(row) | {"target_type": kind} for row in conn.execute(statement, params).mappings()]


def test_optimized_candidates_preserve_exact_ranks_filters_and_order() -> None:
    suite = load_stress_suite()
    with sandbox() as (admin, settings):
        engine = create_engine(settings.database_url, hide_parameters=True)
        try:
            seed(admin, engine, LocalBlobStore(settings.blob_root), suite)
            workspace = suite.corpus.documents[0].workspace_id
            # Witnesses distinguish body+title matches, title-only matches and
            # body matches after ordinal zero. UNION ALL must not duplicate either.
            with engine.begin() as conn:
                both = write_note(
                    conn, workspace, owner(workspace), "Needle title", "Needle body", key="both"
                )
                title_only = write_note(
                    conn, workspace, owner(workspace), "Needle title", "Other body", key="title"
                )
                later = write_note(
                    conn,
                    workspace,
                    owner(workspace),
                    "Other title",
                    "x" * 4100 + " needle later",
                    key="later",
                )
                for note in [both, title_only, later]:
                    publish_index(
                        conn,
                        "note",
                        workspace,
                        note["id"],
                        note["revision_id"],
                        note["markdown_body"],
                    )
            empty = {
                "types": ["source", "note"],
                "source_ids": [],
                "collection_ids": [],
                "tag_ids": [],
            }
            cases = [(case.workspace_id, case.query, case.filters()) for case in suite.cases]
            cases.extend(
                (workspace, query, empty)
                for query in [
                    "needle",
                    '"needle title"',
                    "needle OR evidence",
                    "-needle",
                    "Café 学習",
                    "' )( :*",
                    "",
                ]
            )
            with engine.begin() as conn:
                for space, query, filters in cases:
                    for kind in ["source", "note"]:
                        actual = candidates(conn, space, query, filters, kind)
                        expected = legacy(conn, space, query, filters, kind)
                        assert actual == expected
                        assert len({item["id"] for item in actual}) == len(actual)
                hits = candidates(conn, workspace, "needle", empty, "note")
                assert {item["parent_id"] for item in hits} == {
                    both["id"],
                    title_only["id"],
                    later["id"],
                }
                assert (
                    next(h for h in hits if h["parent_id"] == title_only["id"])["body_match"]
                    is False
                )
                assert any(h["parent_id"] == later["id"] and h["ordinal"] > 0 for h in hits)
        finally:
            engine.dispose()
