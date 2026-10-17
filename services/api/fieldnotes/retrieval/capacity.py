"""Opt-in synthetic exact-search capacity probe; fake vectors measure no semantic quality."""

import argparse
import hashlib
import json
import math
import platform
import sys
import time
from pathlib import Path
from typing import Any, Literal

from fastapi.testclient import TestClient
from sqlalchemy import insert, text

from fieldnotes.api.main import create_app
from fieldnotes.domain.access import authorize
from fieldnotes.domain.search import candidates
from fieldnotes.persistence.schema import embedding_profiles, now
from fieldnotes.providers.embeddings import get_embedder
from fieldnotes.retrieval.evaluation import Corpus, Document, EvaluationError, Suite
from fieldnotes.retrieval.evaluation_runner import cookie, owner, sandbox, seed

CHUNKS_PER_DOCUMENT = 50
BODY_LENGTH = 4000 + (CHUNKS_PER_DOCUMENT - 1) * 3400
RESCUE_QUERY = "How does durable publication reject duplicate messages?"


def synthetic_body(identifier: str) -> str:
    sentence = f"Synthetic capacity record {identifier}. Durable publication and evidence. "
    return (sentence * (BODY_LENGTH // len(sentence) + 1))[:BODY_LENGTH]


def fixture(workspace: str, documents: int) -> Suite:
    items = []
    bodies = {}
    for number in range(documents):
        identifier = f"{workspace}-document-{number:04}"
        # Fixed length, varied identifiers and common terms produce exact 4,000-char
        # chunks with the production splitter, including overlap. No input files.
        body = synthetic_body(identifier)
        bodies[identifier] = body
        kind: Literal["source", "note"] = "source" if number % 2 == 0 else "note"
        items.append(
            Document(
                id=identifier,
                kind=kind,
                workspace_id=workspace,
                title=f"Synthetic capacity document {number}",
                path=identifier + ".md",
                revision_id=identifier + "-revision",
                generation_id=identifier + "-generation" if kind == "source" else None,
                sha256=hashlib.sha256(body.encode()).hexdigest(),
                spans=[],
            )
        )
    return Suite(
        Corpus(
            schema_version="fieldnotes.retrieval-corpus.v1",
            synthetic=True,
            documents=items,
            collections={},
            tags={},
        ),
        [],
        bodies,
        "generated-capacity-v1",
        "no-quality-labels",
    )


def distribution(samples: list[float]) -> dict[str, Any]:
    ordered = sorted(samples)
    return {
        "samples": len(ordered),
        "p50_ms": round(ordered[math.ceil(len(ordered) * 0.5) - 1], 2),
        "p95_ms": round(ordered[math.ceil(len(ordered) * 0.95) - 1], 2),
    }


def run(
    workspaces: int,
    documents: int,
    samples: int,
    *,
    users: int = 0,
    rounds: int = 8,
    plans: bool = False,
) -> dict[str, Any]:
    if not 2 <= workspaces <= 10 or not 2 <= documents <= 200 or not 2 <= samples <= 100:
        raise EvaluationError(
            "Use 2–10 workspaces, 2–200 documents per workspace and 2–100 samples"
        )
    if users and (not 2 <= users <= 8 or not 2 <= rounds <= 50):
        raise EvaluationError("Mixed load requires 2–8 users and 2–50 rounds")
    with sandbox() as (admin, original):
        settings = original.model_copy(update={"embedding_backend": "fake"})
        app = create_app(settings)
        engine = app.state.engine
        provider = get_embedder(settings)
        assert provider is not None
        try:
            started = time.perf_counter()
            with engine.begin() as conn:
                conn.execute(
                    insert(embedding_profiles).values(
                        id=provider.profile_id,
                        descriptor=provider.descriptor,
                        created_at=now(),
                    )
                )
            for number in range(workspaces):
                workspace = f"capacity-{number:02}"
                suite = fixture(workspace, documents)
                seed(admin, engine, app.state.blobstore, suite)
                # Bulk completion avoids measuring 100,000 fake embedding job claims.
                # These normalized 384-dimensional vectors are only transport fixtures;
                # all production constraints and chunk/input-hash guards remain enabled.
                vector = json.dumps(provider.embed([workspace])[0])
                with engine.begin() as conn:
                    for kind in ["source", "note"]:
                        conn.execute(
                            text(f"""
                            INSERT INTO {kind}_embeddings
                              (workspace_id, chunk_id, profile_id, input_sha256,
                               vector, next_attempt_at)
                            SELECT workspace_id,id,:profile,text_sha256,
                              CAST(:vector AS vector),now()
                            FROM {kind}_chunks WHERE workspace_id=:workspace
                        """),
                            {
                                "profile": provider.profile_id,
                                "vector": vector,
                                "workspace": workspace,
                            },
                        )
                print(
                    f"Seeded synthetic workspace {number + 1}/{workspaces}",
                    file=sys.stderr,
                    flush=True,
                )
            seed_seconds = round(time.perf_counter() - started, 2)
            with admin.begin() as conn:
                for table in [
                    "source_chunks",
                    "note_chunks",
                    "source_embeddings",
                    "note_embeddings",
                    "sources",
                    "notes",
                    "source_lexical_indexes",
                    "note_lexical_indexes",
                ]:
                    conn.execute(text(f"ANALYZE {table}"))
                postgres = conn.scalar(text("SHOW server_version"))
                chunks = conn.scalar(
                    text(
                        "SELECT (SELECT count(*) FROM source_chunks) + "
                        "(SELECT count(*) FROM note_chunks)"
                    )
                )
            expected = workspaces * documents * CHUNKS_PER_DOCUMENT
            if chunks != expected:
                raise EvaluationError("Synthetic chunk count differs from requested capacity")
            timings: dict[str, Any] = {}
            audited_evidence = set()
            with engine.begin() as conn:
                authorize(conn, owner("capacity-00"), "capacity-00")
                filters = {
                    "types": ["source", "note"],
                    "source_ids": [],
                    "tag_ids": [],
                    "collection_ids": [],
                }
                if any(
                    candidates(conn, "capacity-00", RESCUE_QUERY, filters, kind)
                    for kind in ["source", "note"]
                ):
                    raise EvaluationError("Rescue capacity fixture unexpectedly has strict matches")
            with TestClient(app, headers={"Origin": settings.origin}) as client:
                client.cookies.set("fieldnotes_session", cookie("capacity-00"))
                path = "/api/v1/workspaces/capacity-00"
                # One warm-up per route/mode excluded; sequential warm-cache requests.
                for scenario in ["keyword", "semantic", "hybrid", "hybrid_rescue"]:
                    mode = "hybrid" if scenario == "hybrid_rescue" else scenario
                    durations = []
                    for number in range(samples + 1):
                        filters = (
                            {"source_ids": ["capacity-00-document-0000"]} if number % 2 else {}
                        )
                        before = time.perf_counter()
                        response = client.post(
                            path + "/search",
                            json={
                                "query": RESCUE_QUERY
                                if scenario == "hybrid_rescue"
                                else "durable publication",
                                "mode": mode,
                                "filters": filters,
                            },
                        )
                        elapsed = (time.perf_counter() - before) * 1000
                        if response.status_code != 200:
                            raise EvaluationError("Capacity search failed in " + mode)
                        result = response.json()
                        if result["effective_mode"] != mode or not result["items"]:
                            raise EvaluationError(
                                "Capacity search degraded or returned no evidence"
                            )
                        if mode != "keyword" and not result["semantic_is_fake"]:
                            raise EvaluationError("Capacity probe must label test embeddings")
                        if number:
                            durations.append(elapsed)
                        for hit in result["items"]:
                            identifier = hit["target_id"]
                            if (
                                not identifier.startswith("capacity-00-document-")
                                or filters
                                and identifier != filters["source_ids"][0]
                            ):
                                raise EvaluationError(
                                    "Capacity query leaked workspace or source scope"
                                )
                            key = (hit["target_type"], hit["evidence_id"])
                            if key not in audited_evidence:
                                proof = client.get(path + "/evidence/" + key[0] + "/" + key[1])
                                if proof.status_code != 200:
                                    raise EvaluationError("Capacity evidence lookup failed")
                                evidence = proof.json()
                                body = synthetic_body(identifier)
                                if (
                                    evidence["text"]
                                    != body[evidence["start_char"] : evidence["end_char"]]
                                ):
                                    raise EvaluationError(
                                        "Capacity evidence did not match its immutable range"
                                    )
                                audited_evidence.add(key)
                    timings[scenario] = distribution(durations)
                for route in ["indexing", "sources"]:
                    durations = []
                    for number in range(samples + 1):
                        before = time.perf_counter()
                        response = client.get(path + "/" + route)
                        elapsed = (time.perf_counter() - before) * 1000
                        if response.status_code != 200:
                            raise EvaluationError("Capacity metadata lookup failed")
                        result = response.json()
                        if route == "indexing" and (
                            result["ready_documents"] != documents or result["pending_chunks"] != 0
                        ):
                            raise EvaluationError("Capacity index status is incomplete")
                        if route == "sources" and not all(
                            item["semantic_ready"] for item in result["items"]
                        ):
                            raise EvaluationError("Capacity source readiness is incomplete")
                        if number:
                            durations.append(elapsed)
                    timings[route] = distribution(durations)
                for suffix in ["/indexing", "/sources"]:
                    if client.get("/api/v1/workspaces/capacity-01" + suffix).status_code != 404:
                        raise EvaluationError("Capacity read crossed workspace boundary")
                forbidden = client.post(
                    path + "/search",
                    json={
                        "query": "durable",
                        "mode": "hybrid",
                        "filters": {"source_ids": ["capacity-01-document-0000"]},
                    },
                )
                if forbidden.status_code != 404:
                    raise EvaluationError("Capacity filter crossed workspace boundary")
            concurrent = None
            if users:
                from fieldnotes.retrieval.load import mixed_load

                print("Running concurrent reader/editor phases", file=sys.stderr, flush=True)
                concurrent = mixed_load(app, users, rounds, workspaces)
            diagnostics = None
            if plans:
                from fieldnotes.retrieval.query_plans import keyword_plans

                with engine.begin() as conn:
                    conn.exec_driver_sql("SET TRANSACTION READ ONLY")
                    diagnostics = keyword_plans(conn, "capacity-00")
            return {
                "schema": "fieldnotes.synthetic-capacity.v1",
                "keyword_plans": diagnostics,
                "concurrent_load": concurrent,
                "synthetic": True,
                "backend": "deterministic-fake",
                "dimensions": 384,
                "workspaces": workspaces,
                "documents_per_workspace": documents,
                "chunks_per_workspace": documents * CHUNKS_PER_DOCUMENT,
                "total_chunks": chunks,
                "canonical_chars": workspaces * documents * BODY_LENGTH,
                "seed_seconds": seed_seconds,
                "python": platform.python_version(),
                "platform": platform.system(),
                "machine": platform.machine(),
                "postgres": postgres,
                "timings": timings,
                "audited_evidence_ranges": len(audited_evidence),
                "scope_checks_passed": True,
                "rescue_query_has_no_strict_matches": True,
                "limitations": (
                    "Sequential timing section: warm-cache in-process HTTP. "
                    "Alternating broad/source-scoped queries. "
                    "See concurrent_load for optional reader/editor burst measurements. "
                    "Repetitive synthetic text and per-workspace tied fake vectors; no inference, "
                    "semantic-quality, cold-cache or deployment claim."
                ),
            }
        finally:
            engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspaces", type=int, default=10)
    parser.add_argument("--documents", type=int, default=200)
    parser.add_argument("--samples", type=int, default=12)
    parser.add_argument("--users", type=int, default=0, help="2–8 concurrent reader/editor tabs")
    parser.add_argument("--rounds", type=int, default=8, help="2–50 bursts per concurrent phase")
    parser.add_argument("--plans", action="store_true", help="Sanitized synthetic keyword plans")
    parser.add_argument("--output", type=Path, default=Path(".data/evals/capacity-latest.json"))
    args = parser.parse_args()
    try:
        report = run(
            args.workspaces,
            args.documents,
            args.samples,
            users=args.users,
            rounds=args.rounds,
            plans=args.plans,
        )
    except EvaluationError as exc:
        print("Capacity probe failed: " + str(exc), file=sys.stderr)
        raise SystemExit(1) from None
    except Exception:
        print(
            "Capacity probe failed; no source text or connection credentials logged.",
            file=sys.stderr,
        )
        raise SystemExit(1) from None
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
