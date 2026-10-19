"""Retained Gemini qualification failures remain offline and distinguish availability."""

import json
import runpy
import sys
from typing import Any

import pytest

from fieldnotes.config import Settings
from fieldnotes.providers import gemini_candidate as gemini
from fieldnotes.retrieval.answer_evaluation import ROOT

FOLDER = ROOT / "evals/answers/gemini-tuning"


@pytest.mark.parametrize("name", ["gemini-tuning", "gemini-flashlite-tuning"])
def test_retained_candidate_hashes_requests_usage_and_source_reviews(name: str) -> None:
    folder = FOLDER.parent / name
    module = runpy.run_path(str(FOLDER / "score.py"))
    result = module["assess"](folder)
    assert result == json.loads((folder / "measurement.json").read_text())
    assert not result["meets_local_replacement_check"]
    assert not result["m4_acceptance"] and not result["fresh_holdout_used"]
    assert not result["private_beta_approved"] and not result["local_models_removed"]


def test_503_does_not_become_a_twenty_question_quality_claim_or_free_retry() -> None:
    result = json.loads((FOLDER / "measurement.json").read_text())
    assert result["stopped_error"] == "http_503"
    assert not result["complete_benchmark"] and "summary" not in result
    assert result["usage"]["calls"] == result["usage"]["estimated_calls"] == 1
    assert result["usage"]["charged_tokens"] == result["usage"]["attempted_reservations"]


@pytest.mark.parametrize(
    "name,model",
    [
        ("gemini-tuning", "gemini-3.8-flash"),
        ("gemini-flashlite-tuning", "gemini-3.5-flash-lite"),
    ],
)
def test_existing_output_is_refused_without_rereading_key_or_calling_provider(
    monkeypatch: Any, name: str, model: str
) -> None:
    module = runpy.run_path(str(FOLDER / "probe.py"))
    monkeypatch.setattr(gemini, "available", lambda: True)
    monkeypatch.setattr(gemini, "generate", lambda *a, **kw: pytest.fail("No replay"))
    monkeypatch.setattr(
        sys,
        "argv",
        ["probe.py", "--model", model, "--output", str(FOLDER.parent / name / "run.json")],
    )
    with pytest.raises(FileExistsError):
        module["main"]()


def test_exact_quotations_do_not_grant_missing_comparison_context() -> None:
    folder = FOLDER.parent / "gemini-flashlite-tuning"
    result = json.loads((folder / "measurement.json").read_text())
    assert result["complete_benchmark"]
    assert result["summary"]["validated_output"]["numerator"] == 19
    assert result["summary"]["quote_support_alignment"]["numerator"] == 16
    assert result["summary"]["supported_claims"]["numerator"] == 16
    assert result["summary"]["supported_claims"]["denominator"] == 18
    assert result["summary"]["responsive_answer"]["numerator"] == 10
    assert result["summary"]["disagreement_preserved"]["numerator"] == 1
    assert result["summary"]["correct_abstention"]["numerator"] == 6
    assert result["criteria"]["validated_output"]["minimum"] == 1
    assert result["criteria"]["disagreement_preserved"]["minimum"] == 1
    assert result["criteria"]["responsive_answer"]["minimum"] == 0.9
    assert not result["criteria"]["supported_claims"]["passed"]
    review = json.loads((folder / "review.json").read_text())
    mixed = next(row for row in review["cases"] if row["case_id"] == "Q26")
    assert all(statement["verdict"] == "mixed" for statement in mixed["statements"])
    invalid = next(row for row in review["cases"] if row["case_id"] == "Q12")
    assert invalid["responsiveness"] == "invalid" and not invalid["statements"]


def test_candidate_is_not_an_application_backend() -> None:
    with pytest.raises(ValueError):
        Settings(_env_file=None, answer_backend="gemini")
