"""Run versioned retrieval suites in a disposable local PostgreSQL database."""

import argparse
import base64
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import replace
from datetime import timedelta
from pathlib import Path
from typing import Any
from uuid import NAMESPACE_URL, uuid4, uuid5

from fastapi.testclient import TestClient
from itsdangerous import TimestampSigner
from pydantic import ValidationError
from sqlalchemy import Engine, create_engine, insert, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import SQLAlchemyError

from fieldnotes.api.main import create_app
from fieldnotes.config import Settings
from fieldnotes.domain.access import DomainError, authorize
from fieldnotes.domain.search import RETRIEVER, candidates, relaxed_candidates, validate_filters
from fieldnotes.ingestion.text import NORMALIZATION, PIPELINE
from fieldnotes.persistence.schema import (
    collections,
    memberships,
    note_collections,
    note_tags,
    notes,
    now,
    revisions,
    sessions,
    source_collections,
    source_generations,
    source_jobs,
    source_revisions,
    source_tags,
    sources,
    tags,
    users,
    workspaces,
)
from fieldnotes.providers.blobs import LocalBlobStore
from fieldnotes.providers.embeddings import EmbeddingUnavailable
from fieldnotes.retrieval.chunks import VERSION, split_chunks
from fieldnotes.retrieval.evaluation import (
    ROOT,
    Case,
    EvaluationError,
    Suite,
    allows,
    check_baseline,
    load_suite,
    quality_report,
    score_case,
)
from fieldnotes.retrieval.indexing import publish_index
from fieldnotes.retrieval.semantic import RETRIEVER as SEMANTIC_RETRIEVER

SECRET = "synthetic-retrieval-evaluation-session-not-for-hosting"
APP_URL = "postgresql+psycopg://fieldnotes:local-app-only@127.0.0.1:55432/postgres"
ADMIN_URL = "postgresql+psycopg://postgres:local-migration-only@127.0.0.1:55432/postgres"


def owner(workspace: str) -> str:
    return "retrieval-eval-owner-" + workspace


def cookie(workspace: str) -> str:
    payload = base64.b64encode(json.dumps({"sid": "eval-session-" + workspace}).encode())
    return TimestampSigner(SECRET).sign(payload).decode()


@contextmanager
def sandbox() -> Iterator[tuple[Engine, Settings]]:
    """Only generated database names on loopback; never reset an existing database."""
    admin_url = make_url(os.environ.get("FIELDNOTES_EVAL_ADMIN_URL", ADMIN_URL))
    app_url = make_url(os.environ.get("FIELDNOTES_EVAL_APP_URL", APP_URL))
    if any(
        url.drivername != "postgresql+psycopg"
        or url.host not in {"127.0.0.1", "localhost", "::1"}
        or bool(url.query)
        for url in [admin_url, app_url]
    ):
        raise EvaluationError("Retrieval evaluation requires loopback PostgreSQL URLs")
    if (
        (admin_url.host, admin_url.port) != (app_url.host, app_url.port)
        or app_url.username != "fieldnotes"
        or admin_url.username == app_url.username
    ):
        raise EvaluationError(
            "Evaluation roles must use the same local cluster and application role"
        )
    # Explicit addresses prevent libpq PGHOSTADDR/service defaults from redirecting a
    # loopback URL. Incoming URL query overrides are rejected above.
    admin_url = admin_url.update_query_dict(
        {
            "hostaddr": "127.0.0.1" if admin_url.host == "localhost" else str(admin_url.host),
            "connect_timeout": "5",
        }
    )
    app_url = app_url.update_query_dict(
        {
            "hostaddr": "127.0.0.1" if app_url.host == "localhost" else str(app_url.host),
            "connect_timeout": "5",
        }
    )
    name = "fieldnotes_eval_" + uuid4().hex
    controller = create_engine(
        admin_url.set(database="postgres"), isolation_level="AUTOCOMMIT", hide_parameters=True
    )
    created = False
    admin: Engine | None = None
    try:
        with controller.connect() as conn:
            conn.execute(text('CREATE DATABASE "' + name + '"'))
        created = True
        admin = create_engine(admin_url.set(database=name), hide_parameters=True)
        with admin.begin() as conn:
            conn.execute(text("CREATE EXTENSION vector"))
        env = {
            **os.environ,
            "FIELDNOTES_MIGRATION_URL": admin_url.set(database=name).render_as_string(
                hide_password=False
            ),
        }
        migrated = subprocess.run(
            [sys.executable, "-m", "alembic", "upgrade", "head"],
            cwd=ROOT / "services/api",
            env=env,
            capture_output=True,
            timeout=60,
        )
        if migrated.returncode:
            raise EvaluationError("Disposable evaluation database migration failed")
        with tempfile.TemporaryDirectory(prefix="fieldnotes-retrieval-eval-") as temporary:
            settings = Settings(
                environment="test",
                database_url=app_url.set(database=name).render_as_string(hide_password=False),
                session_secret=SECRET,
                origin="http://127.0.0.1:5180",
                blob_root=Path(temporary),
            )
            yield admin, settings
    finally:
        if admin is not None:
            admin.dispose()
        if created:
            with controller.connect() as conn:
                # Connections belong only to this generated, disposable database.
                conn.execute(text('DROP DATABASE "' + name + '" WITH (FORCE)'))
        controller.dispose()


def seed(admin: Engine, engine: Engine, store: LocalBlobStore, suite: Suite) -> None:
    """Freeze canonical fixtures; ingestion/parser quality is not under measurement."""
    with admin.begin() as conn:
        for workspace in sorted({d.workspace_id for d in suite.corpus.documents}):
            actor = owner(workspace)
            conn.execute(
                insert(users).values(
                    id=actor,
                    issuer="retrieval-eval",
                    subject=actor,
                    display_name="Synthetic evaluation owner",
                )
            )
            conn.execute(
                insert(workspaces).values(
                    id=workspace, owner_user_id=actor, name="Synthetic evaluation workspace"
                )
            )
            conn.execute(insert(memberships).values(workspace_id=workspace, user_id=actor))
            conn.execute(
                insert(sessions).values(
                    id="eval-session-" + workspace,
                    user_id=actor,
                    expires_at=now() + timedelta(hours=1),
                )
            )
    with engine.begin() as conn:
        for document in suite.corpus.documents:
            workspace, actor, body = (
                document.workspace_id,
                owner(document.workspace_id),
                suite.bodies[document.id],
            )
            authorize(conn, actor, workspace)
            common = {
                "workspace_id": workspace,
                "id": document.id,
                "title": document.title,
                "metadata_revision": document.id + "-metadata",
                "created_at": now(),
                "updated_at": now(),
            }
            if document.kind == "source":
                job = document.id + "-ingest"
                blob = str(uuid5(NAMESPACE_URL, "fieldnotes-eval/" + document.id))
                store.put(workspace, blob, body.encode())
                conn.execute(
                    insert(sources).values(
                        **common,
                        kind="markdown",
                        current_revision_id=document.revision_id,
                        active_generation_id=document.generation_id,
                        current_job_id=job,
                        processing_state="ready",
                    )
                )
                conn.execute(
                    insert(source_revisions).values(
                        workspace_id=workspace,
                        source_id=document.id,
                        id=document.revision_id,
                        original_blob_id=blob,
                        original_sha256=document.sha256,
                        byte_count=len(body.encode()),
                        filename=Path(document.path).name,
                        media_type="text/markdown",
                        created_by=actor,
                        captured_at=now(),
                    )
                )
                conn.execute(
                    insert(source_jobs).values(
                        workspace_id=workspace,
                        id=job,
                        source_id=document.id,
                        revision_id=document.revision_id,
                        cutoff_revision_id=document.revision_id,
                        actor_id=actor,
                        kind="ingest",
                        status="succeeded",
                        next_attempt_at=now(),
                        created_at=now(),
                        completed_at=now(),
                    )
                )
                conn.execute(
                    insert(source_generations).values(
                        workspace_id=workspace,
                        source_id=document.id,
                        id=document.generation_id,
                        revision_id=document.revision_id,
                        pipeline_version=PIPELINE,
                        normalization_version=NORMALIZATION,
                        canonical_text=body,
                        canonical_sha256=document.sha256,
                        canonical_length=len(body),
                        published_at=now(),
                    )
                )
            else:
                conn.execute(
                    insert(notes).values(
                        **common, current_revision_id=document.revision_id, revision_number=1
                    )
                )
                conn.execute(
                    insert(revisions).values(
                        workspace_id=workspace,
                        note_id=document.id,
                        id=document.revision_id,
                        revision_number=1,
                        title=document.title,
                        markdown_body=body,
                        body_sha256=document.sha256,
                        created_by=actor,
                        created_at=now(),
                    )
                )
            publish_index(
                conn,
                document.kind,
                workspace,
                document.id,
                document.generation_id or document.revision_id,
                body,
            )
        for label_table, memberships_by_label, source_table, note_table, key in [
            (
                collections,
                suite.corpus.collections,
                source_collections,
                note_collections,
                "collection_id",
            ),
            (tags, suite.corpus.tags, source_tags, note_tags, "tag_id"),
        ]:
            for label, members in memberships_by_label.items():
                workspace = suite.documents[members[0]].workspace_id
                conn.execute(
                    insert(label_table).values(
                        workspace_id=workspace,
                        id=label,
                        name=label,
                        normalized_name=label,
                        revision_id=label + "-revision",
                    )
                )
                for member in members:
                    kind = suite.documents[member].kind
                    table = source_table if kind == "source" else note_table
                    conn.execute(
                        insert(table).values(
                            **{"workspace_id": workspace, kind + "_id": member, key: label}
                        )
                    )


def candidate_gold(suite: Suite, case: Case, candidate: dict[str, Any]) -> set[str]:
    if suite.corpus.synthetic:
        return set()
    return {
        span_id
        for span_id in case.expected_span_ids
        if suite.spans[span_id][0] == candidate["parent_id"]
        and candidate["start_char"] <= suite.spans[span_id][1].start_char
        and candidate["end_char"] >= suite.spans[span_id][1].end_char
    }


def evaluate(
    admin: Engine, settings: Settings, suite: Suite, mode: str = "keyword"
) -> dict[str, Any]:
    app = create_app(settings)
    engine = app.state.engine
    latencies = []
    rows = []
    bounded_queries = 0
    try:
        seed(admin, engine, app.state.blobstore, suite)
        embedder = None
        if mode != "keyword":
            from fieldnotes.providers.embeddings import get_embedder
            from fieldnotes.retrieval.semantic import embed_one

            embedder = get_embedder(settings)
            if embedder is None or embedder.descriptor["provider"] != "fastembed-local":
                raise EvaluationError("Semantic quality evaluation requires the real local model")
            for workspace in sorted({d.workspace_id for d in suite.corpus.documents}):
                for kind in ["source", "note"]:
                    while embed_one(engine, embedder, kind, workspace):
                        pass
        with TestClient(app, headers={"Origin": settings.origin}) as client:
            for case in suite.cases:
                client.cookies.set("fieldnotes_session", cookie(case.workspace_id))
                path = "/api/v1/workspaces/" + case.workspace_id
                started = time.perf_counter()
                response = client.post(
                    path + "/search",
                    json={
                        "query": case.query,
                        "filters": case.filters(),
                        "limit": 20,
                        "mode": mode,
                    },
                )
                latencies.append((time.perf_counter() - started) * 1000)
                if response.status_code != 200:
                    raise EvaluationError("Search failed on case " + case.id)
                page = response.json()
                if (
                    page["effective_mode"] != mode
                    or page["degraded_reason"] is not None
                    or page["pending_sources"]
                    or page["pending_notes"]
                    or page["pending_embeddings"]
                    or len(page["items"]) > 20
                ):
                    raise EvaluationError(
                        "Evaluation must use a complete, ready fixture index without degradation"
                    )
                bounded_queries += bool(page["truncated"] or page["has_more"])
                # Recall/MRR cut off at twenty. Additional pages/candidate limits are
                # expected on larger corpora; audit the raw branches independently.
                # Inspect both production candidate branches before their diversity/dedup steps.
                # This separate pass is excluded from the HTTP query latency sample.
                branch_gold: dict[str, set[str]] = {"keyword": set(), "vector": set()}
                strict_count = 0

                with engine.begin() as conn:
                    authorize(conn, owner(case.workspace_id), case.workspace_id)
                    validate_filters(conn, case.workspace_id, case.filters())
                    for kind in ["source", "note"]:
                        for candidate in candidates(
                            conn, case.workspace_id, case.query, case.filters(), kind
                        ):
                            strict_count += 1
                            document = suite.documents.get(candidate["parent_id"])
                            if (
                                document is None
                                or document.kind != kind
                                or not allows(suite, case, document)
                            ):
                                raise EvaluationError(
                                    "Candidate scope violation on case " + case.id
                                )
                            branch_gold["keyword"].update(candidate_gold(suite, case, candidate))
                if embedder is not None:
                    from fieldnotes.retrieval.semantic import vector_candidates

                    vector = embedder.embed([case.query], query=True)[0]
                    with engine.begin() as conn:
                        authorize(conn, owner(case.workspace_id), case.workspace_id)
                        for kind in ["source", "note"]:
                            for candidate in vector_candidates(
                                conn,
                                case.workspace_id,
                                case.filters(),
                                kind,
                                embedder.profile_id,
                                vector,
                            ):
                                document = suite.documents.get(candidate["parent_id"])
                                if (
                                    document is None
                                    or document.kind != kind
                                    or not allows(suite, case, document)
                                ):
                                    raise EvaluationError(
                                        "Vector candidate scope violation on " + case.id
                                    )
                                branch_gold["vector"].update(candidate_gold(suite, case, candidate))
                if mode == "hybrid" and strict_count == 0:
                    branch_gold["relaxed_keyword"] = set()
                    with engine.begin() as conn:
                        authorize(conn, owner(case.workspace_id), case.workspace_id)
                        validate_filters(conn, case.workspace_id, case.filters())
                        for candidate in relaxed_candidates(
                            conn, case.workspace_id, case.query, case.filters()
                        ):
                            document = suite.documents.get(candidate["parent_id"])
                            if (
                                document is None
                                or candidate["target_type"] != document.kind
                                or not allows(suite, case, document)
                            ):
                                raise EvaluationError(
                                    "Relaxed candidate scope violation on " + case.id
                                )
                            branch_gold["relaxed_keyword"].update(
                                candidate_gold(suite, case, candidate)
                            )
                hits = []
                for hit in page["items"]:
                    document = suite.documents.get(hit["target_id"])
                    if (
                        document is None
                        or hit["target_type"] != document.kind
                        or not allows(suite, case, document)
                    ):
                        raise EvaluationError("Returned scope violation on case " + case.id)
                    proof = client.get(
                        path + "/evidence/" + document.kind + "/" + hit["evidence_id"]
                    )
                    if proof.status_code != 200:
                        raise EvaluationError("Evidence failed on case " + case.id)
                    evidence = proof.json()
                    start, end = evidence["start_char"], evidence["end_char"]
                    body = suite.bodies[document.id]
                    if (
                        any(
                            evidence[key] != hit[key]
                            for key in [
                                "evidence_id",
                                "target_id",
                                "target_type",
                                "revision_id",
                                "generation_id",
                                "start_char",
                                "end_char",
                                "text_sha256",
                            ]
                        )
                        or not hit["is_current"]
                        or not evidence["is_current"]
                        or evidence["revision_id"] != document.revision_id
                        or evidence["generation_id"] != document.generation_id
                        or not 0
                        <= start
                        <= hit["excerpt_start_char"]
                        <= hit["excerpt_end_char"]
                        <= end
                        <= len(body)
                        or body[start:end] != evidence["text"]
                        or hashlib.sha256(evidence["text"].encode()).hexdigest()
                        != evidence["text_sha256"]
                        or body[hit["excerpt_start_char"] : hit["excerpt_end_char"]]
                        != hit["excerpt"]
                    ):
                        raise EvaluationError("Exact provenance violation on case " + case.id)
                    hits.append(
                        {
                            "document_id": document.id,
                            "kind": document.kind,
                            "start_char": start,
                            "end_char": end,
                            "text_sha256": evidence["text_sha256"],
                        }
                    )
                row = score_case(case, hits, suite)
                if not suite.corpus.synthetic:
                    row["candidate_gold_span_ids"] = {
                        branch: sorted(spans) for branch, spans in branch_gold.items()
                    }
                rows.append(row)
        report = quality_report(
            suite,
            rows,
            RETRIEVER if mode == "keyword" else SEMANTIC_RETRIEVER + "/" + mode,
            VERSION,
        )
        report["mode"] = mode
        report["bounded_queries"] = bounded_queries
        report["corpus_dimensions"] = {
            "documents": len(suite.corpus.documents),
            "chunks": sum(len(split_chunks(body)) for body in suite.bodies.values()),
            "multi_chunk_documents": sum(
                len(split_chunks(body)) > 1 for body in suite.bodies.values()
            ),
            "workspaces": len({d.workspace_id for d in suite.corpus.documents}),
            "characters": sum(len(body) for body in suite.bodies.values()),
        }
        if embedder is not None:
            report["embedding_profile"] = embedder.descriptor
            report["embedding_profile_id"] = embedder.profile_id
            report["limitations"] = (
                "Synthetic fixtures do not establish representative-corpus quality. "
                "Use MRR/Recall@5 for diagnostics. Negative candidate counts are not "
                "answer abstention. "
                "Representative-corpus and semantic support acceptance remain open."
            )
        if not suite.corpus.synthetic:
            report["limitations"] = (
                "Public technical-document research sample; agent-authored labels need "
                "independent review. Pinned Markdown is seeded as canonical extraction; "
                "parser/rendered-document quality is not measured. Negative candidates "
                "do not measure answer abstention. No representative-user or production "
                "performance acceptance is established."
            )
        ordered = sorted(latencies)
        with engine.connect() as conn:
            database = conn.scalar(text("SHOW server_version"))
            vector = conn.scalar(text("SELECT extversion FROM pg_extension WHERE extname='vector'"))
        report["runtime"] = {
            "postgresql": database,
            "pgvector": vector,
            "samples": len(ordered),
            "query_p50_ms": ordered[(len(ordered) - 1) // 2],
            "query_p95_ms": ordered[(95 * len(ordered) + 99) // 100 - 1],
            "latency_scope": (
                "in-process authenticated HTTP search; excludes setup/evidence/candidate audit"
            ),
        }
        return report
    finally:
        engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--record-baseline",
        action="store_true",
        help="Write reviewed synthetic quality baseline instead of comparing",
    )
    parser.add_argument("--output", type=Path)
    parser.add_argument("--mode", choices=["keyword", "semantic", "hybrid"], default="keyword")
    parser.add_argument("--suite", choices=["starter", "stress", "public"], default="starter")
    parser.add_argument("--split", choices=["all", "tuning", "holdout"], default="all")
    args = parser.parse_args()
    try:
        if args.split != "all" and args.suite != "public":
            raise EvaluationError("Split diagnostics are supported only for the public sample")
        if args.record_baseline and args.mode != "keyword":
            raise EvaluationError("Only the reviewed lexical baseline can be recorded here")
        if args.record_baseline and args.suite == "public":
            raise EvaluationError("Public labels need independent review before baseline adoption")
        report_name = "lexical" if args.mode == "keyword" else args.mode
        report_name = (args.suite + "-" if args.suite != "starter" else "") + report_name
        if args.split != "all":
            report_name += "-" + args.split
        output = args.output or ROOT / f".data/evals/{report_name}-latest.json"
        if args.suite == "stress":
            from fieldnotes.retrieval.stress_corpus import load_stress_suite

            suite = load_stress_suite()
        elif args.suite == "public":
            suite = load_suite(dataset="public")
        else:
            suite = load_suite()
        if args.split != "all":
            suite = replace(suite, cases=[c for c in suite.cases if c.split == args.split])
        with sandbox() as (admin, settings):
            if args.mode != "keyword":
                settings = settings.model_copy(update={"embedding_backend": "local"})
            report = evaluate(admin, settings, suite, args.mode)
        if args.suite == "public":
            report["evaluated_split"] = args.split
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
        baseline_path = ROOT / (
            "evals/stress-lexical-baseline.json"
            if args.suite == "stress"
            else "evals/lexical-baseline.json"
        )
        if args.record_baseline:
            baseline = {key: value for key, value in report.items() if key != "runtime"}
            baseline_path.write_text(json.dumps(baseline, indent=2, sort_keys=True) + "\n")
        elif args.mode == "keyword" and args.suite != "public":
            check_baseline(report, json.loads(baseline_path.read_text()))
        summary = report["summary"]
        print(
            f"PASS: {summary['cases']} "
            f"{'synthetic' if suite.corpus.synthetic else 'public-document'} {args.mode} cases; "
            "zero scope/provenance violations."
        )
        print(f"Gold-span Recall@10 {summary['recall']['10']:.3f}; MRR@20 {summary['mrr']:.3f}.")
        if not suite.corpus.synthetic:
            print(
                "Public-document diagnostic only; "
                "see evals/public/agent-review.json for local review scope; "
                "independent human validation and hosted acceptance are not claimed."
            )
        print(
            (
                "No embeddings or answers evaluated. "
                if args.mode == "keyword"
                else "Real local embeddings evaluated; no answers evaluated. "
            )
            + "Latency is a small local diagnostic, "
            "not a production benchmark."
        )
    except EmbeddingUnavailable:
        print("FAIL: local embeddings unavailable; run make semantic-setup first.", file=sys.stderr)
        raise SystemExit(1) from None
    except EvaluationError as exc:
        print("FAIL: " + str(exc), file=sys.stderr)
        raise SystemExit(1) from None
    except (
        DomainError,
        ValidationError,
        SQLAlchemyError,
        OSError,
        subprocess.SubprocessError,
        KeyError,
        TypeError,
        ValueError,
    ):
        print(
            "FAIL: retrieval evaluation failed. Check local PostgreSQL roles/migrations, "
            "fixture labels and the reviewed baseline; no private payload was logged.",
            file=sys.stderr,
        )
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
