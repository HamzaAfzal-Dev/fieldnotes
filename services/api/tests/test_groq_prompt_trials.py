"""Offline retained prompt trials: coverage gains never hide unsupported context."""

import json
import runpy
import sys
from typing import Any

import pytest

from fieldnotes.providers import answer_process
from fieldnotes.providers import groq_answers as groq
from fieldnotes.retrieval.answer_evaluation import ROOT


@pytest.mark.parametrize("version", [2, 3, 4])
def test_trial_preserves_original_packets_rubric_and_rejected_decision(version: int) -> None:
    folder = ROOT / f"evals/answers/groq-v{version}-tuning"
    result = runpy.run_path(str(folder / "score.py"))["assess"]()
    assert result == json.loads((folder / "measurement.json").read_text())
    baseline = json.loads((folder.parent / "groq-tuning/run.json").read_text())
    trial = json.loads((folder / "run.json").read_text())
    for old, new in zip(baseline["cases"], trial["cases"], strict=True):
        assert old["case_id"] == new["case_id"]
        assert old["packet"] == new["packet"]
    assert result["summary"]["validated_output"]["numerator"] == 20
    assert result["summary"]["correct_abstention"]["numerator"] == 6
    assert result["criteria"]["supported_claims"]["minimum"] == 0.9
    assert result["criteria"]["responsive_answer"]["minimum"] == 0.9
    assert result["criteria"]["disagreement_preserved"]["minimum"] == 1.0
    assert not result["meets_local_replacement_check"]
    assert not result["m4_acceptance"] and not result["fresh_holdout_used"]
    assert not result["local_models_removed"]
    assert not result["private_beta_approved"]
    assert result["usage"]["estimated_calls"] == 0


@pytest.mark.parametrize("version", [2, 3, 4])
def test_trial_refuses_existing_observation_before_external_inference(
    monkeypatch: Any, version: int
) -> None:
    folder = ROOT / f"evals/answers/groq-v{version}-tuning"
    module = runpy.run_path(str(folder / "probe.py"))
    monkeypatch.setattr(groq, "available", lambda config: True)
    monkeypatch.setattr(answer_process, "generate", lambda *a, **kw: pytest.fail("No replay"))
    monkeypatch.setattr(sys, "argv", ["probe.py", "--output", str(folder / "run.json")])
    with pytest.raises(FileExistsError):
        module["main"]()


def test_contextual_claims_cannot_hide_invented_adoption_behind_correct_numbers() -> None:
    folder = ROOT / "evals/answers/groq-v4-tuning"
    run = json.loads((folder / "run.json").read_text())
    review = json.loads((folder / "review.json").read_text())
    row = next(row for row in run["cases"] if row["case_id"] == "Q29")
    label = next(row for row in review["cases"] if row["case_id"] == "Q29")
    assert row["provider_output"]["claims"][0]["adoption_status"] == "adopted"
    assert "adopted" in row["output"]["claims"][0]["text"]
    assert label["statements"][0]["verdict"] == "mixed"
    assert not label["facets_complete"]
    result = runpy.run_path(str(folder / "score.py"))["assess"]()
    assert result["summary"]["responsive_answer"]["numerator"] == 13
    assert result["summary"]["disagreement_preserved"]["numerator"] == 3
    assert not result["criteria"]["supported_claims"]["passed"]
    assert groq.VERSION == "groq-evidence-draft-v1"
