"""Retained full tuning review and replacement decision; ordinary CI runs no Groq calls."""

import json
import runpy
import sys
from typing import Any

import pytest

from fieldnotes.providers import answer_process
from fieldnotes.providers import groq_answers as groq
from fieldnotes.retrieval.answer_evaluation import ROOT

FOLDER = ROOT / "evals/answers/groq-tuning"


def read(name: str) -> Any:
    return json.loads((FOLDER / name).read_text())


def test_full_groq_tuning_is_bound_to_sources_usage_review_and_unchanged_rubric() -> None:
    module = runpy.run_path(str(FOLDER / "score.py"))
    result = module["assess"]()
    assert result == read("measurement.json")
    assert result["summary"]["case_count"] == 20
    assert result["summary"]["responsive_answer"]["denominator"] == 14
    assert result["summary"]["correct_abstention"]["denominator"] == 6
    assert result["summary"]["disagreement_preserved"]["denominator"] == 4
    assert result["criteria"]["disagreement_preserved"]["minimum"] == 1.0
    for name in [
        "supported_claims",
        "supported_factual_statements",
        "responsive_answer",
        "correct_abstention",
    ]:
        assert result["criteria"][name]["minimum"] == 0.9
    assert not result["m4_acceptance"] and not result["fresh_holdout_used"]
    assert not result["local_models_removed"] and not result["private_beta_approved"]
    assert result["meets_local_replacement_check"] == all(
        item["passed"] for item in result["criteria"].values()
    )
    old = json.loads((ROOT / "evals/answers/model-qwen35-tuning/run.json").read_text())
    for current, previous in zip(read("run.json")["cases"], old["cases"], strict=True):
        assert current["case_id"] == previous["case_id"]
        assert current["packet"]["question"] == previous["packet"]["question"]
        assert current["packet"]["evidence"] == previous["packet"]["evidence"]


def test_existing_benchmark_cannot_be_automatically_repeated(monkeypatch: Any) -> None:
    module = runpy.run_path(str(FOLDER / "probe.py"))
    monkeypatch.setattr(groq, "available", lambda config: True)
    monkeypatch.setattr(answer_process, "generate", lambda *args, **kw: pytest.fail("No replay"))
    monkeypatch.setattr(sys, "argv", ["probe.py", "--output", str(FOLDER / "run.json")])
    with pytest.raises(FileExistsError):
        module["main"]()


def test_truthful_comparison_omissions_do_not_become_a_replacement_pass() -> None:
    result = read("measurement.json")
    assert result["summary"]["supported_claims"]["numerator"] == 19
    assert result["summary"]["supported_factual_statements"]["numerator"] == 25
    assert result["summary"]["correct_abstention"]["numerator"] == 6
    assert result["summary"]["responsive_answer"]["numerator"] == 11
    assert result["summary"]["disagreement_preserved"]["numerator"] == 1
    assert {row["case_id"] for row in result["summary"]["failures"]} == {"Q27", "Q28", "Q29"}
    assert not result["meets_local_replacement_check"]
    assert result["criteria"]["responsive_answer"] == {"minimum": 0.9, "passed": False}
    assert result["criteria"]["disagreement_preserved"] == {"minimum": 1.0, "passed": False}
