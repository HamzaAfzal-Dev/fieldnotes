"""Opt-in real asset parity and local staged-profile cutover/rollback checks."""

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any, Literal

from fastapi.testclient import TestClient
from sqlalchemy import text

from fieldnotes.api.main import create_app
from fieldnotes.config import Settings
from fieldnotes.domain.deletions import cleanup_one
from fieldnotes.ingestion.jobs import process_one
from fieldnotes.providers.embeddings import Embedder, get_embedder
from fieldnotes.providers.local_embeddings import infer
from fieldnotes.retrieval.chunks import split_chunks
from fieldnotes.retrieval.evaluation import Corpus, Document, EvaluationError, Suite, load_suite
from fieldnotes.retrieval.evaluation_runner import cookie, sandbox, seed
from fieldnotes.retrieval.semantic import claim_batch, embed_one, finish_batch


def parity(provider: Embedder) -> dict[str, Any]:
    suite = load_suite(dataset="public")
    document_texts = [piece.text for body in suite.bodies.values() for piece in split_chunks(body)]
    document_texts += ["", "Café 学習 𝄞. " * 200, "token " * 660]
    maximum = 0.0
    count = 0
    for query, texts in [(False, document_texts), (True, [c.query for c in suite.cases])]:
        for offset in range(0, len(texts), 16):
            payload = {
                "root": str(provider.root),
                "profile": provider.profile_id,
                "texts": texts[offset : offset + 16],
                "query": query,
            }
            actual = infer(payload)
            reference = infer(payload, reference=True)
            difference = max(
                abs(a - b)
                for left, right in zip(actual, reference, strict=True)
                for a, b in zip(left, right, strict=True)
            )
            maximum = max(maximum, difference)
            count += len(actual)
    if maximum > 1e-7:
        raise EvaluationError("Direct runtime differs from the reference embedding space")
    return {
        "profile_id": provider.profile_id,
        "corpus_sha256": suite.corpus_sha256,
        "cases_sha256": suite.cases_sha256,
        "compared_vectors": count,
        "maximum_absolute_difference": maximum,
        "tolerance": 1e-7,
        "includes": "All public chunks/questions, empty input, Unicode and long token windows",
    }


def migration_fixture() -> Suite:
    documents = []
    bodies = {}
    kinds: list[Literal["source", "note"]] = ["source", "note"]
    for kind in kinds:
        for number in range(2):
            identifier = f"migration-{kind}-{number}"
            body = ("Durable migration evidence. Café 学習. " * 140)[:4500]
            bodies[identifier] = body
            documents.append(
                Document(
                    id=identifier,
                    kind=kind,
                    workspace_id="migration-primary",
                    title="Synthetic migration " + identifier,
                    path=identifier + ".md",
                    revision_id=identifier + "-revision",
                    generation_id=identifier + "-generation" if kind == "source" else None,
                    sha256=hashlib.sha256(body.encode()).hexdigest(),
                    spans=[],
                )
            )
    foreign = documents[0].model_copy(
        update={
            "id": "migration-isolated-source",
            "workspace_id": "migration-isolated",
            "revision_id": "migration-isolated-revision",
            "generation_id": "migration-isolated-generation",
        }
    )
    documents.append(foreign)
    bodies[foreign.id] = bodies[documents[0].id]
    return Suite(
        Corpus(
            schema_version="fieldnotes.retrieval-corpus.v1",
            synthetic=True,
            documents=documents,
            collections={},
            tags={},
        ),
        [],
        bodies,
        "generated-real-profile-migration-v1",
        "no-quality-labels",
    )


def migration(old: Embedder, new: Embedder) -> dict[str, Any]:
    if old.profile_id == new.profile_id:
        raise EvaluationError("Migration needs distinct profile identities")
    suite = migration_fixture()
    workspace = "migration-primary"
    path = "/api/v1/workspaces/" + workspace
    with sandbox() as (admin, settings):
        configs = [
            settings.model_copy(update={"embedding_backend": "local", "embedding_root": p.root})
            for p in [old, new]
        ]
        apps = [create_app(config) for config in configs]
        engine = apps[0].state.engine
        try:
            seed(admin, engine, apps[0].state.blobstore, suite)
            for kind in ["source", "note"]:
                while embed_one(engine, old, kind, workspace):
                    pass
            with TestClient(apps[0]) as original, TestClient(apps[1]) as staged:
                for client in [original, staged]:
                    client.headers["Origin"] = settings.origin
                    client.cookies.set("fieldnotes_session", cookie(workspace))

                def find(
                    client: TestClient, kind: str, cursor: str | None = None
                ) -> dict[str, Any]:
                    response = client.post(
                        path + "/search",
                        json={
                            "query": "durable",
                            "mode": "hybrid",
                            "filters": {"types": [kind]},
                            "limit": 1,
                            "cursor": cursor,
                        },
                    )
                    if response.status_code != 200:
                        raise EvaluationError("Profile migration search failed")
                    result = dict(response.json())
                    for hit in result["items"]:
                        document = suite.documents.get(hit["target_id"])
                        if (
                            document is None
                            or document.workspace_id != workspace
                            or document.kind != kind
                        ):
                            raise EvaluationError("Profile migration scope violation")
                        proof = client.get(path + "/evidence/" + kind + "/" + hit["evidence_id"])
                        if proof.status_code != 200:
                            raise EvaluationError("Profile migration evidence failed")
                        data = proof.json()
                        body = suite.bodies[document.id]
                        if (
                            data["target_id"] != document.id
                            or data["revision_id"] != document.revision_id
                            or data["generation_id"] != document.generation_id
                            or data["text"] != body[data["start_char"] : data["end_char"]]
                            or hashlib.sha256(data["text"].encode()).hexdigest()
                            != data["text_sha256"]
                        ):
                            raise EvaluationError("Profile migration evidence integrity failed")
                    return result

                def ready(page: dict[str, Any], profile: str) -> None:
                    if (
                        page["effective_mode"] != "hybrid"
                        or page["embedding_profile_id"] != profile
                    ):
                        raise EvaluationError("Profile switch selected the wrong embedding space")

                snapshots = {}
                batches = {}
                vectors = {}
                for kind in ["source", "note"]:
                    snapshots[kind] = find(original, kind)
                    ready(snapshots[kind], old.profile_id)
                    if not snapshots[kind]["next_cursor"]:
                        raise EvaluationError("Migration fixture needs stable pagination")
                    jobs = claim_batch(engine, new, kind, workspace)
                    jobs.sort(key=lambda job: job["parent_id"])
                    if len(jobs) < 4 or jobs[0]["parent_id"] != jobs[1]["parent_id"]:
                        raise EvaluationError("Migration fixture must have multi-chunk parents")
                    vectors[kind] = new.embed([job["text"] for job in jobs])
                    batches[kind] = jobs
                    finish_batch(engine, new, kind, jobs[:1], vectors[kind][:1])
                    incomplete = find(staged, kind)
                    if (
                        incomplete["effective_mode"] != "keyword"
                        or incomplete["degraded_reason"] != "semantic_index_not_ready"
                    ):
                        raise EvaluationError("Partial profile became searchable")
                    ready(find(original, kind), old.profile_id)
                for kind in ["source", "note"]:
                    finish_batch(engine, new, kind, batches[kind][1:], vectors[kind][1:])
                for kind in ["source", "note"]:
                    ready(find(staged, kind), new.profile_id)
                    ready(find(staged, kind, snapshots[kind]["next_cursor"]), old.profile_id)
                    ready(find(original, kind), old.profile_id)
                if staged.get("/api/v1/workspaces/migration-isolated/indexing").status_code != 404:
                    raise EvaluationError("Migration exposed a foreign workspace")
                foreign = staged.post(
                    path + "/search",
                    json={
                        "query": "durable",
                        "filters": {"source_ids": ["migration-isolated-source"]},
                    },
                )
                if foreign.status_code != 404:
                    raise EvaluationError("Migration accepted a foreign source filter")
                for document in suite.corpus.documents:
                    if document.workspace_id != workspace:
                        continue
                    route = path + "/" + ("sources" if document.kind == "source" else "notes")
                    version = document.revision_id
                    deleted = original.delete(
                        route + "/" + document.id, headers={"If-Match": '"' + version + '"'}
                    )
                    if deleted.status_code != 202:
                        raise EvaluationError("Profile migration deletion failed")
                for _ in range(10):
                    a = cleanup_one(engine, workspace)
                    b = process_one(engine, apps[0].state.blobstore, configs[0])
                    if not a and not b:
                        break
                for kind in ["source", "note"]:
                    # Completed old claims and an old cursor cannot restore erased evidence.
                    finish_batch(engine, new, kind, batches[kind], vectors[kind])
                    if find(staged, kind, snapshots[kind]["next_cursor"])["items"]:
                        raise EvaluationError("Deleted migration evidence remained visible")
                    with engine.connect() as conn:
                        count = conn.scalar(
                            text(f"SELECT count(*) FROM {kind}_embeddings WHERE workspace_id=:w"),
                            {"w": workspace},
                        )
                        if count:
                            raise EvaluationError("Profile migration left erased vectors")
                return {
                    "old_profile_id": old.profile_id,
                    "new_profile_id": new.profile_id,
                    "old_model_sha256": old.descriptor.get("files", {}).get("model_optimized.onnx"),
                    "new_model_sha256": new.descriptor.get("files", {}).get("model_optimized.onnx"),
                    "kinds": ["source", "note"],
                    "checks": [
                        "old-profile continuity during partial staging",
                        "partial-generation exclusion",
                        "completed-profile switch",
                        "old cursor profile/evidence pinning after switch",
                        "rollback to original profile",
                        "foreign workspace/source denial",
                        "all-profile erasure and late completion rejection",
                    ],
                    "unexpected_errors": 0,
                    "limitations": (
                        "Local PostgreSQL and in-process authenticated API with real model assets; "
                        "two configurations, not a hosted rollout. Same BGE family, distinct "
                        "quantized/FP32 weights and immutable asset profiles. No new-model quality "
                        "acceptance or representative production migration claim."
                    ),
                }
        finally:
            for app in apps:
                app.state.engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["parity", "migration"])
    parser.add_argument("--second-root", type=Path, default=Path(".data/embedding-model-fp32"))
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        original = get_embedder(Settings(embedding_backend="local"))
        if original is None:
            raise EvaluationError("Install the local model first")
        if args.mode == "parity":
            report = parity(original)
        else:
            second = get_embedder(
                Settings(embedding_backend="local", embedding_root=args.second_root)
            )
            if (
                second is None
                or original.descriptor["files"]["model_optimized.onnx"]
                == second.descriptor["files"]["model_optimized.onnx"]
            ):
                raise EvaluationError("Migration requires two distinct real model assets")
            report = migration(original, second)
    except Exception:
        raise SystemExit("Local model validation failed; no report published.") from None
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
