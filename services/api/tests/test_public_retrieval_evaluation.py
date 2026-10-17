import json
import shutil
from pathlib import Path

import pytest
from pydantic import ValidationError

from fieldnotes.retrieval import evaluation_runner as runner
from fieldnotes.retrieval.chunks import split_chunks
from fieldnotes.retrieval.evaluation import ROOT, EvaluationError, load_suite


def test_public_evidence_is_licensed_pinned_and_retrievable_without_network() -> None:
    suite = load_suite(dataset="public")
    assert not suite.corpus.synthetic
    assert len(suite.documents) == 12 and len(suite.cases) == 50
    assert sum(case.answerable for case in suite.cases) == 43
    assert {doc.workspace_id for doc in suite.documents.values()} == {
        "public-research",
        "public-isolated",
    }
    assert sum(len(split_chunks(body)) for body in suite.bodies.values()) == 59
    for document in suite.documents.values():
        assert document.origin is not None
        assert document.origin.license in {"MIT", "PostgreSQL"}
        for span in document.spans:
            assert any(
                chunk.start_char <= span.start_char and chunk.end_char >= span.end_char
                for chunk in split_chunks(suite.bodies[document.id])
            )
    # Evidence includes late passages, rather than only document introductions.
    assert sum(span.start_char > 10000 for _, span in suite.spans.values()) >= 5
    assert all("independent review pending" in case.adjudication for case in suite.cases)


@pytest.mark.parametrize(
    "problem",
    [
        "body",
        "license",
        "license-path",
        "source-path",
        "url",
        "revision",
        "missing",
        "kind",
        "schema",
        "synthetic",
        "scope",
    ],
)
def test_public_attribution_and_scope_fail_closed(tmp_path: Path, problem: str) -> None:
    shutil.copytree(ROOT / "evals/public", tmp_path / "evals/public")
    path = tmp_path / "evals/public/corpus.json"
    corpus = json.loads(path.read_text())
    document = corpus["documents"][0]
    if problem == "body":
        (tmp_path / document["path"]).write_text("altered published body")
    elif problem == "license":
        (tmp_path / document["origin"]["license_path"]).write_text("altered license")
    elif problem == "license-path":
        document["origin"]["license_path"] = "../../LICENSE"
    elif problem == "source-path":
        document["path"] = "../../private.md"
    elif problem == "url":
        document["origin"]["url"] = "https://github.com/fastapi/fastapi/blob/master/doc.md"
    elif problem == "revision":
        document["origin"]["license_url"] = (
            "https://github.com/fastapi/fastapi/blob/" + "0" * 40 + "/LICENSE"
        )
    elif problem == "missing":
        del document["origin"]
    elif problem == "kind":
        document["kind"] = "note"
    elif problem == "schema":
        corpus["schema_version"] = "fieldnotes.retrieval-corpus.v1"
    elif problem == "synthetic":
        corpus["synthetic"] = True
    else:
        cases_path = tmp_path / "evals/public/cases.json"
        cases = json.loads(cases_path.read_text())
        cases["cases"][0]["workspace_id"] = "public-isolated"
        cases_path.write_text(json.dumps(cases))
    path.write_text(json.dumps(corpus))
    with pytest.raises((EvaluationError, ValidationError)):
        load_suite(tmp_path, dataset="public")


def test_public_keyword_run_audits_real_scoped_queries_and_exact_evidence() -> None:
    suite = load_suite(dataset="public")
    with runner.sandbox() as (admin, settings):
        report = runner.evaluate(admin, settings, suite)
    assert report["summary"]["cases"] == 50
    assert report["scope_violations"] == report["provenance_errors"] == 0
    assert report["corpus_dimensions"]["chunks"] == 59
    assert report["corpus_kind"] == "public-technical-documents"
    for row in report["cases"]:
        assert set(row["candidate_gold_span_ids"]) == {"keyword", "vector"}
        assert row["candidate_gold_span_ids"]["vector"] == []
    matched = next(row for row in report["cases"] if row["id"] == "Q30")
    assert matched["candidate_gold_span_ids"]["keyword"] == ["middleware:span-2"]
    assert "independent review pending" in report["label_review"]
    assert "parser/rendered-document quality is not measured" in report["limitations"]
    assert not any(key in json.dumps(report) for key in ['"query":', '"quote":', '"url":'])


def test_public_cannot_overwrite_reviewed_synthetic_baseline(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr("sys.argv", ["eval", "--suite", "public", "--record-baseline"])
    with pytest.raises(SystemExit) as error:
        runner.main()
    assert error.value.code == 1
    assert "independent review" in capsys.readouterr().err


def test_partial_diagnostic_cannot_bypass_a_synthetic_regression_gate(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr("sys.argv", ["eval", "--suite", "stress", "--split", "tuning"])
    with pytest.raises(SystemExit) as error:
        runner.main()
    assert error.value.code == 1
    assert "only for the public sample" in capsys.readouterr().err
