"""Opt-in loopback HTTP/inference diagnostic on a disposable licensed public corpus."""

import argparse
import json
import multiprocessing
import platform
import socket
import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import contextmanager
from pathlib import Path
from threading import Barrier, Thread
from typing import Any

import httpx
import uvicorn
from sqlalchemy import create_engine, text

from fieldnotes.api.main import create_app
from fieldnotes.config import Settings
from fieldnotes.local_deployment import ROOT, available_port, build_fingerprint, built_gateway
from fieldnotes.providers.embeddings import get_embedder
from fieldnotes.retrieval.capacity import distribution
from fieldnotes.retrieval.evaluation import EvaluationError, load_suite
from fieldnotes.retrieval.evaluation_runner import cookie, sandbox, seed
from fieldnotes.retrieval.indexing import index_one
from fieldnotes.retrieval.semantic import embed_one

WORKSPACE = "public-research"
PATH = "/api/v1/workspaces/" + WORKSPACE
QUERY = "dependency injection"


@contextmanager
def serving(app: Any) -> Iterator[str]:
    """An ephemeral listening socket avoids port races and existing developer servers."""
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        server = uvicorn.Server(
            uvicorn.Config(app, log_level="critical", access_log=False, lifespan="off")
        )
        thread = Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            deadline = time.monotonic() + 15
            while not server.started:
                if not thread.is_alive() or time.monotonic() > deadline:
                    raise EvaluationError("Diagnostic HTTP server did not start")
                thread.join(0.01)
            yield "http://127.0.0.1:" + str(sock.getsockname()[1])
        finally:
            server.should_exit = True
            thread.join(20)
            if thread.is_alive():
                raise EvaluationError("Diagnostic HTTP server did not stop")


def indexing_worker(config: dict[str, Any], stop: Any, ready: Any, output: Any) -> None:
    """Separate process: production queue/domain services, independent inference slots."""
    settings = Settings.model_validate(config)
    engine = create_engine(settings.database_url, hide_parameters=True)
    result: dict[str, Any] = {"lexical_attempts": 0, "embedding_attempts": 0, "intervals": []}
    try:
        provider = get_embedder(settings)
        assert provider is not None
        deadline = time.monotonic() + 180
        while not stop.is_set() and time.monotonic() < deadline:
            worked = index_one(engine, "note", WORKSPACE)
            result["lexical_attempts"] += int(worked)
            started = time.monotonic()
            ready.set()
            embedded = embed_one(engine, provider, "note", WORKSPACE)
            if embedded:
                result["embedding_attempts"] += 1
                result["intervals"].append([started, time.monotonic()])
            if not worked and not embedded:
                stop.wait(0.05)
        output.put(result)
    except Exception:
        output.put({"failed": True})
    finally:
        engine.dispose()


def run(
    *, backend: str = "local", rounds: int = 6, readers: int = 3, built: bool = False
) -> dict[str, Any]:
    if backend not in {"local", "fake"} or not 2 <= rounds <= 20 or not 1 <= readers <= 6:
        raise EvaluationError("Use local/fake backend, 2–20 rounds and 1–6 readers")
    suite = load_suite(dataset="public")
    bodies = dict(suite.bodies)
    suite_docs = suite.documents
    with sandbox() as (admin, original):
        settings = original.model_copy(update={"embedding_backend": backend})
        if built:
            settings = settings.model_copy(
                update={"origin": f"http://localhost:{available_port()}"}
            )
        provider = get_embedder(settings)
        if provider is None:
            raise EvaluationError("Embedding model is unavailable; run make semantic-setup")
        app = create_app(settings)
        engine = app.state.engine
        try:
            seed(admin, engine, app.state.blobstore, suite)
            start = time.monotonic()
            for workspace in sorted({d.workspace_id for d in suite.corpus.documents}):
                while embed_one(engine, provider, "source", workspace):
                    pass
            indexing_seconds = time.monotonic() - start
            with serving(app) as base:
                if built:
                    with built_gateway(base, settings.origin) as gateway:
                        measured = measure(gateway, settings, rounds, readers, bodies, suite_docs)
                else:
                    measured = measure(base, settings, rounds, readers, bodies, suite_docs)
                return measured | {
                    "http_boundary": "caddy-built-node" if built else "direct-uvicorn",
                    "frontend_sha256": build_fingerprint(ROOT / "apps/web/build")
                    if built
                    else None,
                    "backend": provider.descriptor["provider"],
                    "profile_id": provider.profile_id,
                    "corpus_sha256": suite.corpus_sha256,
                    "source_records": len(suite.corpus.documents),
                    "environment": {
                        "platform": platform.platform(),
                        "machine": platform.machine(),
                        "python": platform.python_version(),
                    },
                    "initial_embedding_seconds": round(indexing_seconds, 3),
                    "limitations": (
                        "Loopback HTTP, one Uvicorn process, a separate indexing process and "
                        "licensed public technical documents. No browser or TLS, "
                        "hosted region or deployment capacity claim. First query is API-cold "
                        "after corpus indexing; subsequent requests use warm OS/DB caches. "
                        "The current adapter reloads the model subprocess for every inference; "
                        "there is no resident-model warm measurement. Closed-loop bursts; "
                        "barrier waits excluded. Background attempts may be superseded by saves."
                    ),
                }
        finally:
            engine.dispose()


def measure(
    base: str,
    settings: Settings,
    rounds: int,
    readers: int,
    bodies: dict[str, str],
    documents: dict[str, Any],
) -> dict[str, Any]:
    def client() -> httpx.Client:
        result = httpx.Client(
            base_url=base, headers={"Origin": settings.origin}, timeout=70, trust_env=False
        )
        result.cookies.set("fieldnotes_session", cookie(WORKSPACE))
        return result

    def checked(response: httpx.Response, status: int = 200) -> dict[str, Any]:
        if response.status_code != status:
            raise EvaluationError("HTTP diagnostic request failed")
        return dict(response.json())

    def search(http: httpx.Client, mode: str) -> tuple[dict[str, Any], float]:
        started = time.monotonic()
        data = checked(
            http.post(
                PATH + "/search",
                json={"query": QUERY, "mode": mode, "filters": {"types": ["source"]}},
            )
        )
        elapsed = (time.monotonic() - started) * 1000
        if not data["items"]:
            raise EvaluationError("HTTP search returned no fixture evidence")
        for item in data["items"]:
            doc = documents.get(item["target_id"])
            if doc is None or doc.workspace_id != WORKSPACE:
                raise EvaluationError("HTTP search violated workspace scope")
        hit = data["items"][0]
        proof = checked(http.get(PATH + "/evidence/source/" + hit["evidence_id"]))
        doc = documents[hit["target_id"]]
        body = bodies[hit["target_id"]]
        if (
            proof["target_id"] != doc.id
            or proof["generation_id"] != doc.generation_id
            or proof["revision_id"] != doc.revision_id
            or not 0 <= proof["start_char"] < proof["end_char"] <= len(body)
            or proof["text"] != body[proof["start_char"] : proof["end_char"]]
        ):
            raise EvaluationError("HTTP evidence integrity failed")
        return data, elapsed

    with client() as http:
        cold, cold_ms = search(http, "hybrid")
        if cold["effective_mode"] != "hybrid":
            raise EvaluationError("Initial model/index was not ready")
        warm = [search(http, "hybrid")[1] for _ in range(2)]
        saved = checked(
            http.post(
                PATH + "/notes",
                headers={"Idempotency-Key": "http-load-editor"},
                json={"title": "HTTP load editor", "markdown_body": "Initial synthetic draft."},
            ),
            201,
        )
        # A separate, larger note keeps real background inference present while
        # the small editor note changes. Neither can match the search query.
        checked(
            http.post(
                PATH + "/notes",
                headers={"Idempotency-Key": "http-load-background"},
                json={"title": "Background fixture", "markdown_body": "Indexing fixture. " * 2000},
            ),
            201,
        )
    context = multiprocessing.get_context("spawn")
    stop, ready, output = context.Event(), context.Event(), context.Queue()
    worker = context.Process(
        target=indexing_worker, args=(settings.model_dump(mode="json"), stop, ready, output)
    )
    barrier = Barrier(readers + 1)

    def participant(slot: int) -> dict[str, Any]:
        samples: dict[str, list[float]] = {}
        modes: dict[str, int] = {}
        intervals = []
        current = saved
        note_path = PATH + "/notes/" + saved["id"]
        try:
            with client() as http:
                for number in range(rounds):
                    barrier.wait(timeout=90)
                    started = time.monotonic()
                    if slot == 0:
                        previous = current["revision_id"]
                        body = f"Saved draft {number}. Café 学習."
                        response = http.put(
                            note_path,
                            headers={"If-Match": '"' + previous + '"'},
                            json={"title": "HTTP load editor", "markdown_body": body},
                        )
                        elapsed = (time.monotonic() - started) * 1000
                        current = checked(response)
                        durable = checked(http.get(note_path))
                        if (
                            current["revision_id"] == previous
                            or response.headers.get("etag") != '"' + current["revision_id"] + '"'
                            or durable["revision_id"] != current["revision_id"]
                            or durable["markdown_body"] != body
                        ):
                            raise EvaluationError("HTTP save durability/revision audit failed")
                        operation = "note_save"
                    else:
                        mode = "hybrid" if number % 2 == 0 else "keyword"
                        data, elapsed = search(http, mode)
                        effective = data["effective_mode"]
                        reason = data["degraded_reason"] or "none"
                        key = mode + "->" + effective + ":" + reason
                        modes[key] = modes.get(key, 0) + 1
                        operation = mode + ("_fallback" if effective != mode else "")
                    intervals.append([started, time.monotonic()])
                    samples.setdefault(operation, []).append(elapsed)
                if slot == 0:
                    rejected = http.put(
                        note_path,
                        headers={"If-Match": '"' + previous + '"'},
                        json={"title": "Stale draft", "markdown_body": "Must not persist."},
                    )
                    if rejected.status_code != 412:
                        raise EvaluationError("HTTP stale edit was accepted")
                    if checked(http.get(note_path))["revision_id"] != current["revision_id"]:
                        raise EvaluationError("HTTP stale edit overwrote durable revision")
                forbidden = http.get("/api/v1/workspaces/public-isolated/indexing")
                if forbidden.status_code != 404:
                    raise EvaluationError("HTTP foreign workspace was visible")
                foreign = next(d.id for d in documents.values() if d.workspace_id != WORKSPACE)
                forbidden = http.post(
                    PATH + "/search",
                    json={"query": QUERY, "filters": {"source_ids": [foreign]}},
                )
                if forbidden.status_code != 404:
                    raise EvaluationError("HTTP foreign source filter was accepted")
            return {"samples": samples, "modes": modes, "intervals": intervals}
        except BaseException:
            barrier.abort()
            raise

    worker.start()
    try:
        if not ready.wait(30):
            raise EvaluationError("Background indexer did not start")
        with ThreadPoolExecutor(max_workers=readers + 1) as pool:
            results = []
            failures = []
            futures = [pool.submit(participant, slot) for slot in range(readers + 1)]
            for future in as_completed(futures):
                try:
                    results.append(future.result())
                except Exception as exc:
                    failures.append(exc)
            if failures:
                raise next(
                    (exc for exc in failures if isinstance(exc, EvaluationError)), failures[0]
                )
        stop.set()
        worker.join(75)
        if worker.is_alive() or worker.exitcode != 0:
            raise EvaluationError("Background indexer did not finish")
        background = output.get(timeout=5)
        if background.get("failed"):
            raise EvaluationError("Background indexer failed")
    finally:
        stop.set()
        # Let the bounded inference subprocess finish even after an audit fails;
        # killing its parent immediately could leave that model process orphaned.
        worker.join(60)
        if worker.is_alive():
            worker.join(10)
        if worker.is_alive():
            worker.terminate()
            worker.join(5)
        output.close()
        output.join_thread()
    combined: dict[str, list[float]] = {}
    modes: dict[str, int] = {}
    for result in results:
        for key, values in result["samples"].items():
            combined.setdefault(key, []).extend(values)
        for key, count in result["modes"].items():
            modes[key] = modes.get(key, 0) + count
    overlaps = sum(
        any(a < end and b > start for start, end in background["intervals"])
        for result in results
        for a, b in result["intervals"]
    )
    # Inspect persisted final state, rather than treating a claimed job as publication.
    engine = create_engine(settings.database_url, hide_parameters=True)
    try:
        with engine.connect() as conn:
            completed = conn.scalar(
                text("SELECT count(*) FROM note_embeddings WHERE vector IS NOT NULL")
            )
            failed = conn.scalar(
                text("SELECT count(*) FROM note_embeddings WHERE vector IS NULL AND attempts >= 3")
            )
            chunks = conn.scalar(text("SELECT count(*) FROM source_chunks"))
            postgres = conn.scalar(text("SHOW server_version"))
    finally:
        engine.dispose()
    if not completed or not background["lexical_attempts"]:
        raise EvaluationError("Background indexing made no durable progress")
    return {
        "readers": readers,
        "editor_tabs": 1,
        "rounds": rounds,
        "first_api_query_ms": round(cold_ms, 2),
        "subsequent_serial_hybrid": distribution(warm),
        "concurrent_timings": {key: distribution(values) for key, values in combined.items()},
        "search_modes": modes,
        "background": {
            "lexical_attempts": background["lexical_attempts"],
            "embedding_attempts": background["embedding_attempts"],
            "persisted_vectors": completed,
            "exhausted_rows": failed,
            "operations_overlapping_embedding_attempts": overlaps,
        },
        "source_chunks": chunks,
        "postgres": postgres,
        "scope_denials": (readers + 1) * 2,
        "stale_save_conflicts": 1,
        "unexpected_errors": 0,
        "observed_targets": {
            key: key in combined
            and distribution(combined[key])["p95_ms"] < budget
            and (key != "hybrid" or "hybrid_fallback" not in combined)
            for key, budget in [("keyword", 750), ("hybrid", 1500), ("note_save", 500)]
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rounds", type=int, default=6)
    parser.add_argument("--readers", type=int, default=3)
    parser.add_argument("--built-gateway", action="store_true")
    parser.add_argument("--output", type=Path, default=Path(".data/evals/http-load-latest.json"))
    args = parser.parse_args()
    try:
        report = run(rounds=args.rounds, readers=args.readers, built=args.built_gateway)
    except Exception:
        raise SystemExit("HTTP/inference diagnostic failed; no report published.") from None
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
