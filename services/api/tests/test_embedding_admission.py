"""Bounded query waiting, subprocess limits, failure recovery and live access fences."""

import json
import subprocess
from concurrent.futures import ThreadPoolExecutor
from threading import BoundedSemaphore, Condition, Event, Lock
from typing import Any

import pytest
from sqlalchemy import func, select, text, update

from fieldnotes.persistence.schema import memberships, search_snapshots
from fieldnotes.providers import embeddings
from fieldnotes.providers.embeddings import Embedder, EmbeddingUnavailable
from fieldnotes.retrieval.indexing import index_one
from tests.test_search import find, new_note


class ObservedSlots(BoundedSemaphore):
    """Observe arrival at real blocking acquisition without relying on sleeps."""

    def __init__(self) -> None:
        super().__init__(2)
        self.arrivals = 0
        self.condition = Condition()

    def acquire(self, *args: Any, **kwargs: Any) -> bool:
        with self.condition:
            self.arrivals += 1
            self.condition.notify_all()
        return super().acquire(*args, **kwargs)

    def wait_for(self, count: int) -> None:
        with self.condition:
            assert self.condition.wait_for(lambda: self.arrivals >= count, timeout=5)


@pytest.fixture
def adapter(monkeypatch: Any) -> tuple[Embedder, ObservedSlots]:
    slots = ObservedSlots()
    monkeypatch.setattr(embeddings, "_INFERENCE_SLOTS", slots)
    monkeypatch.setattr(embeddings, "_QUERY_ADMISSIONS", BoundedSemaphore(6))

    def infer(*args: Any, **kwargs: Any) -> Any:
        texts = json.loads(kwargs["input"])["texts"]
        return subprocess.CompletedProcess(args, 0, json.dumps([[1.0] * 384 for _ in texts]))

    monkeypatch.setattr(embeddings.subprocess, "run", infer)
    # Exercise the real bounded subprocess adapter without model assets/downloads.
    return Embedder({"provider": "admission-test"}), slots


def test_three_queries_share_two_process_slots_and_waiter_succeeds(
    adapter: Any, monkeypatch: Any
) -> None:
    provider, slots = adapter
    release = Event()
    both_running = Event()
    lock = Lock()
    active = peak = 0
    infer = embeddings.subprocess.run

    def blocked(*args: Any, **kwargs: Any) -> Any:
        nonlocal active, peak
        with lock:
            active += 1
            peak = max(active, peak)
            if active == 2:
                both_running.set()
        try:
            assert release.wait(5)
            return infer(*args, **kwargs)
        finally:
            with lock:
                active -= 1

    monkeypatch.setattr(embeddings.subprocess, "run", blocked)
    with ThreadPoolExecutor(max_workers=3) as pool:
        futures = [
            pool.submit(Embedder(dict(provider.descriptor)).embed, ["private query"], query=True)
            for _ in range(3)
        ]
        try:
            slots.wait_for(3)
            assert both_running.wait(5)
            assert not any(future.done() for future in futures)
            with lock:
                assert active == peak == 2
        finally:
            release.set()
        assert all(len(future.result(timeout=5)[0]) == 384 for future in futures)
    assert peak == 2


def test_outstanding_query_bound_rejects_excess_and_worker_never_waits(adapter: Any) -> None:
    provider, slots = adapter
    # Occupy both subprocess slots to keep all six admitted queries waiting.
    assert slots.acquire(False) and slots.acquire(False)
    with ThreadPoolExecutor(max_workers=6) as pool:
        futures = [pool.submit(provider.embed, ["private query"], query=True) for _ in range(6)]
        try:
            slots.wait_for(8)
            with pytest.raises(EmbeddingUnavailable):
                provider.embed(["excess query"], query=True)
            with pytest.raises(EmbeddingUnavailable):
                provider.embed(["background text"])
        finally:
            slots.release()
            slots.release()
        assert all(future.result(timeout=5) for future in futures)


def test_queue_expiry_recovers_all_admission_permits(adapter: Any, monkeypatch: Any) -> None:
    provider, slots = adapter
    monkeypatch.setattr(embeddings, "_QUERY_WAIT_SECONDS", 0.01)
    assert slots.acquire(False) and slots.acquire(False)
    try:
        for _ in range(7):
            with pytest.raises(EmbeddingUnavailable):
                provider.embed(["saturated"], query=True)
    finally:
        slots.release()
        slots.release()
    assert provider.embed(["recovered"], query=True)


@pytest.mark.parametrize("failure", ["timeout", "malformed", "crash"])
def test_subprocess_failure_releases_both_budgets(
    adapter: Any, monkeypatch: Any, failure: str
) -> None:
    provider, _ = adapter
    original = embeddings.subprocess.run

    def failed(*args: Any, **kwargs: Any) -> Any:
        if failure == "timeout":
            raise subprocess.TimeoutExpired("local inference", kwargs["timeout"])
        return subprocess.CompletedProcess(args, 1 if failure == "crash" else 0, "invalid")

    monkeypatch.setattr(embeddings.subprocess, "run", failed)
    for _ in range(7):
        with pytest.raises(EmbeddingUnavailable):
            provider.embed(["private query"], query=True)
    monkeypatch.setattr(embeddings.subprocess, "run", original)
    assert provider.embed(["recovered"], query=True)


def test_queue_wait_uses_the_existing_total_query_deadline(adapter: Any, monkeypatch: Any) -> None:
    provider, _ = adapter
    clock = iter([100.0, 100.75])
    # Replace this module's clock reference, not the process-wide time module.
    from types import SimpleNamespace

    monkeypatch.setattr(embeddings, "time", SimpleNamespace(monotonic=lambda: next(clock)))
    original = embeddings.subprocess.run

    def infer(*args: Any, **kwargs: Any) -> Any:
        assert kwargs["timeout"] == 14.25
        return original(*args, **kwargs)

    monkeypatch.setattr(embeddings.subprocess, "run", infer)
    assert provider.embed(["deadline"], query=True)


def test_expired_total_deadline_does_not_start_a_process_and_recovers(
    adapter: Any, monkeypatch: Any
) -> None:
    from types import SimpleNamespace

    provider, _ = adapter
    clock = iter([100.0, 115.0])
    original_time = embeddings.time
    original_run = embeddings.subprocess.run
    monkeypatch.setattr(embeddings, "time", SimpleNamespace(monotonic=lambda: next(clock)))

    def forbidden(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("Expired inference must not start a subprocess")

    monkeypatch.setattr(embeddings.subprocess, "run", forbidden)
    with pytest.raises(EmbeddingUnavailable):
        provider.embed(["expired"], query=True)
    monkeypatch.setattr(embeddings, "time", original_time)
    monkeypatch.setattr(embeddings.subprocess, "run", original_run)
    assert provider.embed(["recovered"], query=True)


@pytest.mark.parametrize("change", ["save", "membership", "expiry"])
def test_queued_inference_holds_no_workspace_lock_and_rechecks_live_state(
    tenant: Any, adapter: Any, monkeypatch: Any, change: str
) -> None:
    provider, slots = adapter
    monkeypatch.setattr("fieldnotes.api.search.get_embedder", lambda _: provider)
    note = new_note(tenant, "Evidence", "durable original evidence")
    assert index_one(tenant["engine"], "note", tenant["workspace"])
    assert slots.acquire(False) and slots.acquire(False)
    with ThreadPoolExecutor(max_workers=1) as pool:
        searching = pool.submit(find, tenant, "durable", mode="hybrid")
        try:
            slots.wait_for(3)
            if change == "save":
                response = tenant["client"].put(
                    f"/api/v1/workspaces/{tenant['workspace']}/notes/{note['id']}",
                    headers={"If-Match": '"' + note["revision_id"] + '"'},
                    json={"title": "New draft", "markdown_body": "Replacement content."},
                )
                assert response.status_code == 200
            elif change == "membership":
                with tenant["admin"].begin() as conn:
                    conn.execute(text("SET LOCAL lock_timeout = '500ms'"))
                    conn.execute(
                        update(memberships)
                        .where(memberships.c.workspace_id == tenant["workspace"])
                        .values(status="revoked")
                    )
            else:
                # Keep inference occupied until the bounded query queue expires.
                response = searching.result(timeout=5)
                assert response.status_code == 200
                assert response.json()["degraded_reason"] == "embedding_unavailable"
                assert response.json()["items"][0]["target_id"] == note["id"]
        finally:
            slots.release()
            slots.release()
        response = searching.result(timeout=5)
    if change == "membership":
        assert response.status_code == 404
        with tenant["engine"].connect() as conn:
            assert (
                conn.scalar(
                    select(func.count())
                    .select_from(search_snapshots)
                    .where(search_snapshots.c.workspace_id == tenant["workspace"])
                )
                == 0
            )
    elif change == "save":
        assert response.status_code == 200 and response.json()["items"] == []
