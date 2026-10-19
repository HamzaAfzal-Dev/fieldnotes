"""Preserve the single-use holdout and manual review; ordinary CI never runs inference."""

import hashlib
import json
import runpy
import sys
from collections import Counter
from typing import Any

import pytest

from fieldnotes.providers import answer_process
from fieldnotes.retrieval.answer_evaluation import ROOT

FOLDER = ROOT / "evals/answers/qwen35-quotation-holdout-v1"
CORPUS_SHA256 = "7262a358065bb36eddaf8bc5f810fd02229c05e2c2edad0db1acb3ed0c489616"


def read(name: str) -> Any:
    return json.loads((FOLDER / name).read_text())


def test_corpus_is_frozen_new_and_not_sent_as_gold_answers() -> None:
    assert hashlib.sha256((FOLDER / "corpus.json").read_bytes()).hexdigest() == CORPUS_SHA256
    corpus, lock, run = read("corpus.json"), read("lock.json"), read("run.json")
    assert lock["corpus_sha256"] == run["corpus_sha256"] == CORPUS_SHA256
    assert run["freeze_git_revision"] == "79ffaa6" or run["freeze_git_revision"].startswith(
        "79ffaa6"
    )
    assert {case["id"] for case in corpus["cases"]} == {f"H{i:02}" for i in range(1, 51)}
    assert Counter(case["category"] for case in corpus["cases"]) == {
        "direct": 10,
        "paraphrase": 10,
        "identifier": 5,
        "disagreement": 10,
        "negative": 15,
    }
    assert all(case["split"] == "holdout" for case in corpus["cases"])
    previous = json.loads((ROOT / "evals/answers/corpus.json").read_text())
    diagnostic = json.loads((ROOT / "evals/answers/model-qwen35-replacement/run.json").read_text())
    old_questions = {case["question"] for case in previous["cases"]}
    old_questions |= {case["question"] for case in diagnostic["cases_frozen_before_inference"]}
    assert not old_questions & {case["question"] for case in corpus["cases"]}
    assert not {doc["sha256"] for doc in previous["documents"]} & {
        doc["sha256"] for doc in corpus["documents"]
    }
    assert all(
        set(row["packet"]) == {"version", "policy", "question", "evidence"} for row in run["cases"]
    )
    assert all(
        "facets" not in row["packet"] and "expected_status" not in row["packet"]
        for row in run["cases"]
    )


def test_manual_review_recomputes_quality_without_certifying_other_modes() -> None:
    module = runpy.run_path(str(FOLDER / "score.py"))
    assert module["assess"]() == read("measurement.json")
    result = read("measurement.json")
    assert not result["freeform_synthesis_qualified"]
    assert not result["retrieval_or_authorization_qualified"]
    assert not result["private_beta_approved"]
    assert not result["m4_complete"]
    assert result["scenario_scope_annotation_warnings"] == [
        "H03",
        "H09",
        "H15",
        "H21",
        "H27",
        "H33",
        "H39",
        "H45",
    ]
    assert result["summary"]["case_count"] == 50
    assert result["summary"]["correct_abstention"]["denominator"] == 15
    assert result["summary"]["responsive_answer"]["denominator"] == 35
    assert result["summary"]["disagreement_preserved"]["denominator"] == 10


@pytest.mark.parametrize("regression", [False, True])
def test_holdout_cannot_be_overwritten_or_silently_repeated(
    monkeypatch: Any, regression: bool
) -> None:
    module = runpy.run_path(str(FOLDER / "probe.py"))
    monkeypatch.setattr(answer_process, "generate", lambda *a, **kw: pytest.fail("No replay call"))
    monkeypatch.setattr(
        sys,
        "argv",
        ["probe.py"] + (["--regression-output", str(FOLDER / "run.json")] if regression else []),
    )
    with pytest.raises(ValueError if regression else FileExistsError):
        module["main"]()


def test_failed_quality_gate_remains_failed_despite_exact_quotations() -> None:
    result = read("measurement.json")
    assert not result["local_quotation_quality_gate_pass"]
    assert result["summary"]["validated_output"]["numerator"] == 50
    assert result["summary"]["supported_claims"]["numerator"] == 44
    assert result["summary"]["quote_support_alignment"]["numerator"] == 42
    assert result["summary"]["responsive_answer"]["numerator"] == 31
    assert result["summary"]["correct_abstention"]["numerator"] == 13
    assert result["summary"]["negative_complete"]["numerator"] == 2
    assert {row["case_id"] for row in result["summary"]["failures"]} == {
        "H05",
        "H11",
        "H13",
        "H19",
        "H44",
        "H49",
    }
    for name in ["responsive_answer", "correct_abstention"]:
        assert result["holdout_gates"][name] == {"minimum": 0.9, "passed": False}
    sensitivity = result["diagnostic_sensitivity_only"]
    assert sensitivity["responsive_answer_excluding_ambiguous_H05"]["numerator"] == 31
    assert sensitivity["responsive_answer_excluding_ambiguous_H05"]["denominator"] == 34
    assert not sensitivity["changes_official_gate"]
