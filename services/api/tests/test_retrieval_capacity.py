"""Run the actual capacity harness cheaply in ordinary CI, including isolation audits."""

from typing import Any

import pytest

from fieldnotes.retrieval.capacity import run
from fieldnotes.retrieval.evaluation import EvaluationError


def test_capacity_probe_uses_real_scoped_search_and_exact_evidence() -> None:
    report = run(workspaces=2, documents=2, samples=2, users=4, rounds=4, plans=True)
    assert report["total_chunks"] == 200 and report["scope_checks_passed"]
    assert report["audited_evidence_ranges"] >= 4
    assert report["backend"] == "deterministic-fake"
    assert set(report["timings"]) == {
        "keyword",
        "semantic",
        "hybrid",
        "hybrid_rescue",
        "indexing",
        "sources",
    }
    assert report["rescue_query_has_no_strict_matches"]

    assert set(report["keyword_plans"]) == {"source", "note"}
    assert all(value["nodes"] for value in report["keyword_plans"].values())
    concurrent = report["concurrent_load"]
    assert concurrent["reader_tabs"] == 3 and concurrent["editor_tabs"] == 1
    for scope in ["same_workspace", "spread_workspaces"]:
        phase = concurrent["phases"][scope]
        assert phase["unexpected_errors"] == 0
        assert 2 <= phase["peak_inflight_requests"] <= 4
        assert phase["expected_scope_denials"] == 8
        assert phase["expected_conflicts"] == 1
        assert phase["integrity_audits"] == 28
        assert phase["measured_requests"] == 44
        assert phase["timings"]["note_save"]["samples"] == 4
        assert phase["timings"]["hybrid"]["samples"] == 6


def test_load_audit_failure_aborts_peers_instead_of_reporting_success(monkeypatch: Any) -> None:
    # Corrupt the independent evidence oracle, leaving the real API/DB untouched.
    # All peers must exit and the disposable database must close on this error.
    monkeypatch.setattr("fieldnotes.retrieval.load.synthetic_body", lambda _: "wrong evidence")
    with pytest.raises(EvaluationError, match="Mixed-load evidence integrity failed"):
        run(workspaces=2, documents=2, samples=2, users=4, rounds=4)


def test_load_bounds_are_checked_before_database_creation(monkeypatch: Any) -> None:
    def forbidden() -> Any:
        raise AssertionError("Invalid load must not allocate a database")

    monkeypatch.setattr("fieldnotes.retrieval.capacity.sandbox", forbidden)
    with pytest.raises(EvaluationError, match="2–8 users"):
        run(workspaces=2, documents=2, samples=2, users=9)


def test_query_plan_summary_excludes_private_expressions() -> None:
    import json

    from fieldnotes.retrieval.query_plans import summarize

    private = "private input sentinel"
    summary = summarize(
        {
            "Planning Time": 1.0,
            "Execution Time": 2.0,
            "Query Text": private,
            "Plan": {
                "Node Type": "Sort",
                "Output": [private],
                "Sort Key": [private],
                "Plans": [
                    {
                        "Node Type": "Index Scan",
                        "Relation Name": "source_chunks",
                        "Actual Rows": 3,
                        "Actual Loops": 7,
                        "Filter": private,
                        "Index Cond": private,
                    }
                ],
            },
        }
    )
    assert private not in json.dumps(summary)
    assert summary["nodes"][1]["rows"] == 3 and summary["nodes"][1]["loops"] == 7
