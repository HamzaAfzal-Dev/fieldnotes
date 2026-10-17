"""Synchronized synthetic reader/editor load against the real authenticated app."""

import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from threading import Barrier, Lock
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient

from fieldnotes.retrieval.capacity import distribution, synthetic_body
from fieldnotes.retrieval.evaluation import EvaluationError
from fieldnotes.retrieval.evaluation_runner import cookie


def mixed_load(app: FastAPI, users: int, rounds: int, workspaces: int) -> dict[str, Any]:
    if not 2 <= users <= 8 or not 2 <= rounds <= 50:
        raise EvaluationError("Mixed load requires 2–8 users and 2–50 rounds")
    return {
        "users": users,
        "reader_tabs": users - 1,
        "editor_tabs": 1,
        "rounds": rounds,
        "phases": {
            scope: _phase(app, users, rounds, workspaces, scope)
            for scope in ["same_workspace", "spread_workspaces"]
        },
        "limitations": (
            "Synchronized closed-loop bursts; no think time, barrier waits excluded. "
            "Session/configuration warm-up excluded; first measured search per tab retained. "
            "In-process HTTP and deterministic vectors; no model inference, network, "
            "browser rendering, background indexing or production-capacity claim. "
            "Targets are reported diagnostics, not hardware-independent CI thresholds."
        ),
    }


def _phase(app: FastAPI, users: int, rounds: int, workspaces: int, scope: str) -> dict[str, Any]:
    barrier = Barrier(users)
    traffic = {"active": 0, "peak": 0}
    traffic_lock = Lock()

    def participant(slot: int) -> dict[str, Any]:
        workspace_number = slot % workspaces if scope == "spread_workspaces" else 0
        workspace = f"capacity-{workspace_number:02}"
        path = "/api/v1/workspaces/" + workspace
        source = workspace + "-document-0000"
        samples: dict[str, list[float]] = {}
        audits = 0
        rejected_conflicts = 0
        denials = 0
        inflight_start = inflight_end = 0.0
        try:
            # Each simulated tab has its own HTTP client/cookie jar/portal;
            # app/DB pool are shared exactly as concurrent requests would be.
            with TestClient(app, headers={"Origin": app.state.config.origin}) as client:
                client.cookies.set("fieldnotes_session", cookie(workspace))

                def request(kind: str, method: str, url: str, **kwargs: Any) -> Any:
                    started = time.perf_counter()
                    with traffic_lock:
                        traffic["active"] += 1
                        traffic["peak"] = max(traffic["peak"], traffic["active"])
                    try:
                        response = client.request(method, url, **kwargs)
                    finally:
                        with traffic_lock:
                            traffic["active"] -= 1
                    samples.setdefault(kind, []).append((time.perf_counter() - started) * 1000)
                    if response.status_code not in {200, 201}:
                        raise EvaluationError("Mixed-load request failed: " + kind)
                    return response

                # Warm database/session/configuration paths before the timed burst.
                if client.get(path + "/indexing").status_code != 200:
                    raise EvaluationError("Mixed-load warm-up failed")
                saved = None
                note_path = ""
                if slot == 0:
                    created = client.post(
                        path + "/notes",
                        headers={
                            "Idempotency-Key": "capacity-load-" + scope,
                        },
                        json={"title": "Concurrent editor", "markdown_body": "Initial draft."},
                    )
                    if created.status_code != 201:
                        raise EvaluationError("Mixed-load editor setup failed")
                    saved = created.json()
                    note_path = path + "/notes/" + saved["id"]
                for number in range(rounds):
                    # Keep the editor present in every reader burst. Barrier waits
                    # are excluded from endpoint latency; failures abort all peers.
                    barrier.wait(timeout=60)
                    if number == 0:
                        inflight_start = time.perf_counter()
                    if slot == 0:
                        assert saved is not None
                        previous = saved["revision_id"]
                        body = f"Authored load-test draft number {number}. Café 学習."
                        response = request(
                            "note_save",
                            "PUT",
                            note_path,
                            headers={"If-Match": '"' + previous + '"'},
                            json={"title": "Concurrent editor", "markdown_body": body},
                        )
                        saved = response.json()
                        if (
                            saved["revision_id"] == previous
                            or response.headers.get("etag") != '"' + saved["revision_id"] + '"'
                        ):
                            raise EvaluationError("Mixed-load revision acknowledgement failed")
                        durable = request("note_read", "GET", note_path).json()
                        if (
                            durable["revision_id"] != saved["revision_id"]
                            or durable["markdown_body"] != body
                        ):
                            raise EvaluationError("Mixed-load save was not durably readable")
                        audits += 1
                    else:
                        mode = "keyword" if number % 2 == 0 else "hybrid"
                        filters = {"source_ids": [source]} if number % 4 >= 2 else {}
                        result = request(
                            mode,
                            "POST",
                            path + "/search",
                            json={
                                "query": "durable publication",
                                "mode": mode,
                                "filters": filters,
                            },
                        ).json()
                        if result["effective_mode"] != mode or not result["items"]:
                            raise EvaluationError("Mixed-load search degraded or lost evidence")
                        if mode == "hybrid" and not result["semantic_is_fake"]:
                            raise EvaluationError("Mixed load must label synthetic vectors")
                        for hit in result["items"]:
                            if (
                                not hit["target_id"].startswith(workspace + "-document-")
                                or filters
                                and hit["target_id"] != source
                            ):
                                raise EvaluationError("Mixed-load search leaked scope")
                        hit = result["items"][0]
                        proof = request(
                            "evidence",
                            "GET",
                            path + "/evidence/" + hit["target_type"] + "/" + hit["evidence_id"],
                        ).json()
                        original = synthetic_body(hit["target_id"])
                        if (
                            proof["target_id"] != hit["target_id"]
                            or proof["text"] != original[proof["start_char"] : proof["end_char"]]
                        ):
                            raise EvaluationError("Mixed-load evidence integrity failed")
                        reader = request(
                            "reader", "GET", path + "/sources/" + source + "/text?limit=1000"
                        ).json()
                        if (
                            reader["generation_id"] != source + "-generation"
                            or reader["text"]
                            != synthetic_body(source)[reader["start_char"] : reader["end_char"]]
                        ):
                            raise EvaluationError("Mixed-load reader integrity failed")
                        audits += 2
                    inflight_end = time.perf_counter()
                if slot == 0:
                    # Losing tabs must remain unable to overwrite the durable winner.
                    assert saved is not None
                    conflict = client.put(
                        note_path,
                        headers={"If-Match": '"' + previous + '"'},
                        json={"title": "Losing draft", "markdown_body": "Must not overwrite."},
                    )
                    if conflict.status_code != 412:
                        raise EvaluationError("Mixed-load stale save was accepted")
                    if client.get(note_path).json()["revision_id"] != saved["revision_id"]:
                        raise EvaluationError("Mixed-load conflict changed the saved revision")
                    rejected_conflicts += 1
                foreign = f"capacity-{(workspace_number + 1) % workspaces:02}"
                forbidden = client.post(
                    path + "/search",
                    json={
                        "query": "durable",
                        "mode": "hybrid",
                        "filters": {"source_ids": [foreign + "-document-0000"]},
                    },
                )
                if forbidden.status_code != 404:
                    raise EvaluationError("Mixed-load foreign source filter was accepted")
                if client.get("/api/v1/workspaces/" + foreign + "/indexing").status_code != 404:
                    raise EvaluationError("Mixed-load foreign workspace was readable")
                denials += 2
        except BaseException:
            barrier.abort()
            raise
        return {
            "samples": samples,
            "audits": audits,
            "conflicts": rejected_conflicts,
            "denials": denials,
            "started": inflight_start,
            "finished": inflight_end,
        }

    results = []
    failures = []
    with ThreadPoolExecutor(max_workers=users) as pool:
        futures = [pool.submit(participant, slot) for slot in range(users)]
        for future in as_completed(futures):
            try:
                results.append(future.result())
            except Exception as exc:
                failures.append(exc)
    if failures:
        # Prefer the actual content-free audit error over a peer's aborted barrier.
        raise next((exc for exc in failures if isinstance(exc, EvaluationError)), failures[0])
    combined: dict[str, list[float]] = {}
    for result in results:
        for operation, values in result["samples"].items():
            combined.setdefault(operation, []).extend(values)
    duration = max(r["finished"] for r in results) - min(r["started"] for r in results)
    return {
        "active_workspaces": min(users, workspaces) if scope == "spread_workspaces" else 1,
        "peak_inflight_requests": traffic["peak"],
        "timings": {key: distribution(values) for key, values in combined.items()},
        "measured_requests": sum(len(values) for values in combined.values()),
        "burst_seconds": round(duration, 3),
        "integrity_audits": sum(r["audits"] for r in results),
        "expected_conflicts": sum(r["conflicts"] for r in results),
        "expected_scope_denials": sum(r["denials"] for r in results),
        "unexpected_errors": 0,
        "observed_targets": {
            operation: distribution(combined[operation])["p95_ms"] < budget
            for operation, budget in [("keyword", 750), ("hybrid", 1500), ("note_save", 500)]
        },
    }
