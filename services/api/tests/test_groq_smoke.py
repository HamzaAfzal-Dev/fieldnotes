"""Retained real Groq observations are checked offline without another API call."""

import hashlib
import json

from fieldnotes.config import Settings
from fieldnotes.providers import groq_answers as groq
from fieldnotes.providers.answers import validate_output
from fieldnotes.retrieval.answer_evaluation import ROOT, digest, load_corpus, packet_for

FOLDER = ROOT / "evals/answers/groq-smoke"


def test_groq_smoke_retains_actual_usage_evidence_and_comparison_gap() -> None:
    run = json.loads((FOLDER / "run.json").read_text())
    review = json.loads((FOLDER / "review.json").read_text())
    assert run["finished"] and len(run["cases"]) == len(review["cases"]) == 3
    assert review["run_sha256"] == hashlib.sha256((FOLDER / "run.json").read_bytes()).hexdigest()
    assert not review["independent"] and not review["quality_qualified"]
    assert not review["fresh_holdout_used"] and not review["m4_acceptance"]
    config = Settings(_env_file=None, answer_backend="groq")
    version = run["prompt_version"]
    assert run["provider_id"] == groq.identity(config, version=version)
    assert run["model_name"] == groq.MODEL and run["model_digest"] is None
    assert run["schema"] == groq.SCHEMA and run["endpoint"] == groq.ENDPOINT
    corpus = load_corpus()
    cases = [case for case in corpus.cases if case.id in {"Q01", "Q27", "Q36"}]
    for case, row, label in zip(cases, run["cases"], review["cases"], strict=True):
        assert row["case_id"] == label["case_id"] == case.id
        assert label["rationale"] and row["state"] == "validated"
        assert row["packet"] == packet_for(corpus, case)
        assert row["packet_sha256"] == digest(row["packet"])
        sent = groq.payload(row["packet"], config.answer_max_output_tokens, version=version)
        encoded = json.dumps(sent, ensure_ascii=False, sort_keys=True).encode()
        assert row["request_sha256"] == hashlib.sha256(encoded).hexdigest()
        assert (
            row["reserved_tokens"] == groq.input_bound(row["packet"], version=version) + 768 <= 8192
        )
        assert 0 < row["input_tokens"] <= groq.input_bound(row["packet"], version=version)
        assert 0 < row["output_tokens"] <= 768
        assert row["used_tokens"] == row["input_tokens"] + row["output_tokens"]
        assert not row["usage_estimated"]
        assert validate_output(row["output"], row["packet"]) == row["output"]
        assert row["output_sha256"] == digest(row["output"])
    assert (
        sum(row["reserved_tokens"] for row in run["cases"])
        == run["reserved_tokens"]
        <= run["maximum_reserved_tokens"]
    )
    assert review["cases"][1]["facets_complete"] is False
    assert review["cases"][2]["responsiveness"] == "correct_abstention"


def test_real_lifecycle_record_keeps_abstention_and_does_not_claim_acceptance() -> None:
    row = json.loads((FOLDER / "lifecycle.json").read_text())
    assert row["model_name"] == groq.MODEL and row["model_digest"] is None
    for name in [
        "explicit_recovery",
        "immutable_evidence",
        "durable_reread",
        "deletion_redaction",
        "measured_usage",
    ]:
        assert row[name] == "passed"
    assert row["actual_answer_status"] == row["output"]["status"] == "insufficient_evidence"
    assert not row["semantic_acceptance"] and not row["application_quota_reset"]
    assert row["prior_attempt"] and row["previous_call_upper_bound_tokens"] <= 8192
    assert row["input_tokens"] == 564 and row["output_tokens"] == 78
    assert (
        hashlib.sha256(json.dumps(row["output"], sort_keys=True).encode()).hexdigest()
        == row["output_sha256"]
    )
