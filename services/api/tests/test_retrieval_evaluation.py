import copy
import json
import shutil
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import create_engine, text, update

from fieldnotes.persistence.schema import source_chunks
from fieldnotes.retrieval import evaluation_runner as runner
from fieldnotes.retrieval.evaluation import (
    ROOT,
    EvaluationError,
    Suite,
    aggregate,
    check_baseline,
    load_suite,
    quality_report,
    score_case,
)


def hit(suite: Suite, document: str, **changes: Any) -> dict[str, Any]:
    return {
        "document_id": document,
        "kind": suite.documents[document].kind,
        "start_char": 0,
        "end_char": len(suite.bodies[document]),
        "text_sha256": suite.documents[document].sha256,
        **changes,
    }


def test_exact_span_scoring_distinguishes_partial_recall_and_first_relevant_rank() -> None:
    suite = load_suite()
    case = next(case for case in suite.cases if case.id == "Q46")
    results = [hit(suite, "cache-notes"), hit(suite, "queue-notes")]
    results += [hit(suite, "hostile-document", text_sha256=str(index)) for index in range(3)]
    results += [hit(suite, "delivery-memo")]
    row = score_case(case, results, suite)
    assert row["recall"] == {"5": 0.5, "10": 1.0, "20": 1.0}
    assert row["reciprocal_rank"] == 0.5
    assert set(row["covered_span_ids"]) == set(case.expected_span_ids)
    # Returning a relevant source ID without its exact gold range is insufficient.
    partial = hit(suite, "queue-notes", end_char=suite.spans["queue-notes:retry"][1].end_char - 1)
    assert score_case(case, [partial], suite)["recall"]["20"] == 0


def test_no_answer_cases_do_not_inflate_recall_or_claim_answer_abstention() -> None:
    suite = load_suite()
    negative = next(case for case in suite.cases if case.id == "Q07")
    positive = next(case for case in suite.cases if case.id == "Q15")
    miss = score_case(positive, [], suite)
    unsupported_candidates = score_case(negative, [hit(suite, "cache-notes")], suite)
    assert unsupported_candidates["recall"]["10"] is None
    assert unsupported_candidates["reciprocal_rank"] is None
    summary = aggregate([miss, unsupported_candidates])
    assert summary["recall"]["10"] == 0 and summary["mrr"] == 0
    assert summary["no_answer_cases_with_candidates"] == 1
    assert aggregate([unsupported_candidates])["recall"]["10"] is None


def test_duplicate_burden_counts_overlapping_ranges_and_identical_passages() -> None:
    suite = load_suite()
    case = suite.cases[0]
    row = score_case(
        case,
        [
            hit(suite, "queue-notes"),
            hit(suite, "queue-notes"),
            hit(suite, "cache-notes", text_sha256=suite.documents["queue-notes"].sha256),
        ],
        suite,
    )
    assert row["duplicate_burden"] == 2 / 3


def copied_suite(tmp_path: Path) -> Path:
    for folder in ["examples", "evals"]:
        shutil.copytree(ROOT / folder, tmp_path / folder)
    return tmp_path


@pytest.mark.parametrize("problem", ["hash", "range", "path", "scope", "duplicate", "cross-label"])
def test_fixture_integrity_and_gold_scope_fail_closed(tmp_path: Path, problem: str) -> None:
    root = copied_suite(tmp_path)
    catalog_path, cases_path = root / "evals/corpus.json", root / "evals/cases.json"
    catalog = json.loads(catalog_path.read_text())
    cases = json.loads(cases_path.read_text())
    if problem == "hash":
        catalog["documents"][0]["sha256"] = "0" * 64
    elif problem == "range":
        catalog["documents"][0]["spans"][0]["end_char"] -= 1
    elif problem == "path":
        catalog["documents"][0]["path"] = "../../private-document.md"
    elif problem == "scope":
        cases["cases"][0]["source_ids"] = ["cache-notes"]
    elif problem == "duplicate":
        cases["cases"][1]["id"] = cases["cases"][0]["id"]
    else:
        catalog["collections"]["ops"].append("other-workspace")
    catalog_path.write_text(json.dumps(catalog))
    cases_path.write_text(json.dumps(cases))
    with pytest.raises(EvaluationError):
        load_suite(root)


def test_regression_gate_requires_matching_fixture_identity_and_per_case_quality() -> None:
    suite = load_suite()
    case = next(case for case in suite.cases if case.id == "Q17")
    row = score_case(case, [hit(suite, "queue-notes")], suite)
    baseline = quality_report(suite, [row], "old-retriever", "test-chunker")
    improved = copy.deepcopy(baseline)
    improved["retriever_version"] = "new-retriever"
    check_baseline(improved, baseline)
    regressed = copy.deepcopy(improved)
    regressed["cases"][0]["recall"]["10"] = 0
    with pytest.raises(EvaluationError, match="Q17"):
        check_baseline(regressed, baseline)
    regressed = copy.deepcopy(improved)
    regressed["scope_violations"] = 1
    with pytest.raises(EvaluationError, match="scope"):
        check_baseline(regressed, baseline)
    regressed = copy.deepcopy(improved)
    regressed["cases_sha256"] = "changed-labels"
    with pytest.raises(EvaluationError, match="identity"):
        check_baseline(regressed, baseline)


@pytest.mark.parametrize(
    "variable,value",
    [
        (
            "FIELDNOTES_EVAL_ADMIN_URL",
            "postgresql+psycopg://owner:synthetic@remote.invalid/postgres",
        ),
        (
            "FIELDNOTES_EVAL_APP_URL",
            "postgresql+psycopg://postgres:synthetic@127.0.0.1:55432/fieldnotes",
        ),
        (
            "FIELDNOTES_EVAL_ADMIN_URL",
            "postgresql+psycopg://fieldnotes:synthetic@127.0.0.1:55432/postgres",
        ),
        (
            "FIELDNOTES_EVAL_ADMIN_URL",
            "postgresql+psycopg://postgres:synthetic@127.0.0.1:55432/postgres?hostaddr=192.0.2.1",
        ),
    ],
)
def test_sandbox_rejects_remote_cluster_or_owner_application_role(
    monkeypatch: pytest.MonkeyPatch, variable: str, value: str
) -> None:
    monkeypatch.setenv(variable, value)
    with pytest.raises(EvaluationError), runner.sandbox():
        pytest.fail("Unsafe database configuration was accepted")


def test_scoped_database_evaluation_and_cleanup(monkeypatch: pytest.MonkeyPatch) -> None:
    # libpq defaults must not override the explicitly selected loopback address.
    monkeypatch.setenv("PGHOSTADDR", "127.0.0.2")
    loaded = load_suite()
    selected = [
        case for case in loaded.cases if case.id in {"Q15", "Q20", "Q21", "Q32", "Q35", "Q45"}
    ]
    suite = Suite(loaded.corpus, selected, loaded.bodies, loaded.corpus_sha256, loaded.cases_sha256)
    with runner.sandbox() as (admin, settings):
        database = admin.url.database
        report = runner.evaluate(admin, settings, suite)
    assert len(report["cases"]) == 6 and report["summary"]["answerable_cases"] == 5
    assert report["runtime"]["samples"] == 6
    assert {row["split"] for row in report["cases"]} == {"tuning", "holdout"}
    alpha = next(row for row in report["cases"] if row["id"] == "Q20")
    beta = next(row for row in report["cases"] if row["id"] == "Q21")
    assert alpha["ranking"] == []
    assert beta["ranking"][0]["document_id"] == "other-workspace"
    # Reports contain stable fixture handles/ranges, never a query, quote or source body.
    assert all(
        set(item) == {"document_id", "kind", "start_char", "end_char", "text_sha256"}
        for row in report["cases"]
        for item in row["ranking"]
    )
    controller = create_engine(admin.url.set(database="postgres"), hide_parameters=True)
    try:
        with controller.connect() as conn:
            assert not conn.scalar(
                text("SELECT 1 FROM pg_database WHERE datname=:name"), {"name": database}
            )
    finally:
        controller.dispose()


def test_candidate_audit_detects_leak_before_safe_final_results_and_drops_failed_run(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    suite = load_suite()
    production_candidates = runner.candidates

    def leaking(*args: Any, **kwargs: Any) -> list[dict[str, Any]]:
        return production_candidates(*args, **kwargs) + [{"parent_id": "other-workspace"}]

    monkeypatch.setattr(runner, "candidates", leaking)
    with (
        pytest.raises(EvaluationError, match="Candidate scope violation"),
        runner.sandbox() as (admin, settings),
    ):
        runner.evaluate(admin, settings, suite)


def test_provenance_audit_rejects_consistent_hash_of_tampered_published_text(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    suite = load_suite()
    seed = runner.seed

    def tampered(admin: Any, engine: Any, store: Any, suite: Suite) -> None:
        import hashlib

        seed(admin, engine, store, suite)
        # The owner simulates persisted corruption; the app role cannot mutate published chunks.
        with admin.begin() as conn:
            body = "X" + suite.bodies["queue-notes"][1:]
            conn.execute(
                update(source_chunks)
                .where(source_chunks.c.source_id == "queue-notes")
                .values(text=body, text_sha256=hashlib.sha256(body.encode()).hexdigest())
            )

    monkeypatch.setattr(runner, "seed", tampered)
    with pytest.raises(EvaluationError, match="provenance"), runner.sandbox() as (admin, settings):
        runner.evaluate(admin, settings, suite)


def test_stress_suite_preserves_frozen_labels_and_exercises_real_candidate_limits() -> None:
    from collections import Counter

    from fieldnotes.retrieval.chunks import split_chunks
    from fieldnotes.retrieval.stress_corpus import load_stress_suite

    starter, stress = load_suite(), load_stress_suite()
    again = load_stress_suite()
    assert stress.corpus_sha256 == again.corpus_sha256
    assert stress.cases_sha256 == again.cases_sha256
    assert stress.cases[: len(starter.cases)] == starter.cases
    assert all(stress.bodies[key] == body for key, body in starter.bodies.items())
    sizes = Counter((doc.workspace_id, doc.kind) for doc in stress.corpus.documents)
    assert sizes[("ws_alpha", "source")] > 50
    assert sum(count for (workspace, _), count in sizes.items() if workspace == "ws_beta") > 10
    long_evidence = 0
    for identifier, span in stress.spans.values():
        pieces = split_chunks(stress.bodies[identifier])
        assert any(p.start_char <= span.start_char and p.end_char >= span.end_char for p in pieces)
        if span.start_char > 4000:
            long_evidence += 1
    assert long_evidence >= 8
    assert {case.split for case in stress.cases[len(starter.cases) :]} == {"tuning", "holdout"}
