"""Check retained diagnostic integrity without invoking a model."""

import hashlib
import json

from fieldnotes.providers import candidate_answers as drafts
from fieldnotes.providers import qwen35_answers as quotes
from fieldnotes.providers.answers import validate_output
from fieldnotes.retrieval.answer_evaluation import ROOT

FOLDER = ROOT / "evals/answers/model-qwen35-replacement"


def test_replacement_diagnostic_preserves_packets_usage_and_review() -> None:
    run = json.loads((FOLDER / "run.json").read_text())
    review = json.loads((FOLDER / "review.json").read_text())
    assert review["run_sha256"] == hashlib.sha256((FOLDER / "run.json").read_bytes()).hexdigest()
    assert run["finished"] and len(run["observations"]) == 8
    assert not run["m4_acceptance"] and not run["models_removed"]
    cases = {case["id"]: case for case in run["cases_frozen_before_inference"]}
    assert len(cases) == 4
    assert len(review["observations"]) == 8
    assert run["reserved_tokens"] == sum(row["reserved_tokens"] for row in run["observations"])
    assert run["reserved_tokens"] <= run["maximum_reserved_tokens"] == 60000
    for row, label in zip(run["observations"], review["observations"], strict=True):
        assert (row["case_id"], row["mode"]) == (label["case_id"], label["mode"])
        assert label["rationale"]
        case = cases[row["case_id"]]
        packet = row["packet"]
        assert packet["question"] == case["question"]
        assert [item["text"] for item in packet["evidence"]] == case["passages"]
        wire = (drafts.raw_prompt if row["mode"] == "draft" else quotes.raw_prompt)(packet)
        assert row["wire_sha256"] == hashlib.sha256(wire.encode()).hexdigest()
        assert row["reserved_tokens"] == len(wire.encode()) + 8 + 768 <= 8192
        assert 0 < row["input_tokens"] <= len(wire.encode()) + 8
        assert 0 < row["output_tokens"] <= 768
        assert not row["usage_estimated"] and row["state"] == "validated"
        validate = quotes.validate_output if row["mode"] == "quotes" else validate_output
        assert validate(row["output"], packet) == row["output"]
    assert review["replacement_qualified"] is False
    assert review["independent"] is False
