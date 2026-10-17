"""Exercise real sockets, worker process, persistence and audit failure cleanup in CI."""

from typing import Any

import pytest

from fieldnotes.retrieval.evaluation import EvaluationError
from fieldnotes.retrieval.http_load import run


def test_http_load_preserves_scope_durable_saves_and_background_publication() -> None:
    report = run(backend="fake", rounds=2, readers=2)
    assert report["backend"] == "deterministic-fake"
    assert report["source_records"] == 12
    assert report["unexpected_errors"] == 0
    assert report["scope_denials"] == 6
    assert report["stale_save_conflicts"] == 1
    assert report["concurrent_timings"]["note_save"]["samples"] == 2
    assert report["concurrent_timings"]["keyword"]["samples"] == 2
    assert report["concurrent_timings"]["hybrid"]["samples"] == 2
    assert report["background"]["lexical_attempts"] >= 1
    assert report["background"]["persisted_vectors"] >= 1
    assert report["background"]["exhausted_rows"] == 0


def test_http_load_bounds_precede_database_allocation(monkeypatch: Any) -> None:
    def forbidden() -> Any:
        raise AssertionError("Invalid load must not allocate a database")

    monkeypatch.setattr("fieldnotes.retrieval.http_load.sandbox", forbidden)
    with pytest.raises(EvaluationError, match="1–6 readers"):
        run(readers=7)


def test_http_evidence_audit_failure_stops_server_and_drops_sandbox(monkeypatch: Any) -> None:
    import multiprocessing

    from fieldnotes.retrieval.evaluation import load_suite

    suite = load_suite(dataset="public")
    existing_children = {child.pid for child in multiprocessing.active_children()}

    class CorruptAfterWarmup(dict[str, str]):
        reads = 0

        def __getitem__(self, key: str) -> str:
            self.reads += 1
            return super().__getitem__(key) if self.reads <= 3 else "wrong evidence"

    # Change the independent oracle only; seed still receives the correct bodies.
    from fieldnotes.retrieval.http_load import measure as real_measure

    def corrupted(*args: Any, **kwargs: Any) -> Any:
        values = list(args)
        values[4] = CorruptAfterWarmup(suite.bodies)
        return real_measure(*values, **kwargs)

    monkeypatch.setattr("fieldnotes.retrieval.http_load.measure", corrupted)
    with pytest.raises(EvaluationError, match="HTTP evidence integrity failed"):
        run(backend="fake", rounds=2, readers=1)
    assert {child.pid for child in multiprocessing.active_children()} == existing_children
