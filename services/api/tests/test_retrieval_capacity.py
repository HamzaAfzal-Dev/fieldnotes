"""Run the actual capacity harness cheaply in ordinary CI, including isolation audits."""

from fieldnotes.retrieval.capacity import run


def test_capacity_probe_uses_real_scoped_search_and_exact_evidence() -> None:
    report = run(workspaces=2, documents=2, samples=2)
    assert report["total_chunks"] == 200 and report["scope_checks_passed"]
    assert report["audited_evidence_ranges"] >= 4
    assert report["backend"] == "deterministic-fake"
    assert set(report["timings"]) == {"keyword", "semantic", "hybrid", "indexing", "sources"}
