"""Retained source-reviewed tuning evidence; ordinary CI never invokes a model."""

import hashlib
import json
from types import SimpleNamespace
from typing import Any

from fieldnotes.providers.answers import validate_output
from fieldnotes.providers.ollama_answers import encoded
from fieldnotes.retrieval.answer_evaluation import ROOT, digest, load_corpus, packet_for
from fieldnotes.retrieval.answer_review import CaseReview, Reviewer, measures

FOLDER = ROOT / "evals/answers/model-qwen35-tuning"


def read(name: str) -> Any:
    return json.loads((FOLDER / name).read_text())


def sha(name: str) -> str:
    return hashlib.sha256((FOLDER / name).read_bytes()).hexdigest()


def test_twenty_tuning_packets_usage_wire_protocol_and_every_statement_are_bound() -> None:
    run, protocol, review = read("run.json"), read("protocol.json"), read("review.json")
    corpus = load_corpus()
    cases = [case for case in corpus.cases if case.split == "tuning"]
    assert run["finished"] is True and len(run["cases"]) == 20
    assert [row["case_id"] for row in run["cases"]] == [case.id for case in cases]
    assert review["run_sha256"] == sha("run.json")
    assert review["protocol_sha256"] == sha("protocol.json")
    assert review["corpus_sha256"] == run["corpus_sha256"]
    reviewer = Reviewer.model_validate(review["reviewer"])
    assert reviewer.kind == "agent" and not reviewer.independent
    assert review["m4_acceptance"] is False and review["fresh_holdout_used"] is False
    material = protocol["profile_material"]
    assert (
        run["provider_id"]
        == "local-choice-" + hashlib.sha256(encoded(material).encode()).hexdigest()[:40]
    )
    empty = (
        protocol["prompt_prefix"]
        + encoded({"question": "", "evidence": []})
        + protocol["prompt_suffix"]
    )
    assert material[5] == hashlib.sha256(empty.encode()).hexdigest()
    assert material[:3] == [run["model_name"], run["model_digest"], run["tag_manifest"]]
    assert material[6:9] == [8192, run["output_limit"], run["timeout_seconds"]]
    assert material[10] == run["configured_runtime_options"]
    assert material[11:] == ["json", "llamacpp"]
    assert (
        sum(row["reserved_tokens"] for row in run["cases"])
        == run["reserved_tokens"]
        <= run["maximum_reserved_tokens"]
    )
    assert len(review["cases"]) == len(cases)
    for case, row, raw_label in zip(cases, run["cases"], review["cases"], strict=True):
        label = CaseReview.model_validate(raw_label)
        assert label.case_id == case.id
        packet = row["packet"]
        assert packet == packet_for(
            corpus, case, snapshot={"policy": packet["policy"], "packet_version": packet["version"]}
        )
        assert row["packet_sha256"] == digest(packet)
        assert row["state"] == "validated"
        output = validate_output(row["output"], packet)
        assert digest(output) == row["output_sha256"] == label.output_sha256
        data = {
            "question": packet["question"],
            "evidence": [
                {key: item[key] for key in ["citation_id", "target_type", "title", "text"]}
                for item in packet["evidence"]
            ],
        }
        wire = protocol["prompt_prefix"] + encoded(data) + protocol["prompt_suffix"]
        assert hashlib.sha256(wire.encode()).hexdigest() == protocol["wire_sha256"][case.id]
        assert len(wire.encode()) + 8 + run["output_limit"] == row["reserved_tokens"] <= 8192
        assert (
            type(row["input_tokens"]) is int and 0 < row["input_tokens"] <= len(wire.encode()) + 8
        )
        assert type(row["output_tokens"]) is int and 0 < row["output_tokens"] <= 768
        assert row["used_tokens"] == row["input_tokens"] + row["output_tokens"]
        assert not row["usage_estimated"]
        expected = {("claim", i) for i in range(len(output["claims"]))} | {
            ("limitation", i) for i in range(len(output["limitations"]))
        }
        assert {(s.field, s.index) for s in label.statements} == expected
        assert len(label.statements) == len(expected)
        for statement in label.statements:
            value = (
                output["claims"][statement.index]
                if statement.field == "claim"
                else output["limitations"][statement.index]
            )
            text = value["text"] if statement.field == "claim" else value
            assert digest(text) == statement.text_sha256
            assert statement.quote_alignment == "not_applicable"
            if statement.field == "claim":
                assert value["exact_quote"] is None and statement.anchors
            for anchor in statement.anchors:
                passage = next(
                    p for p in packet["evidence"] if p["citation_id"] == anchor.citation_id
                )
                assert 0 <= anchor.start < anchor.end <= len(passage["text"])
                assert statement.field == "claim" and anchor.citation_id in value["evidence_ids"]


def test_frozen_rubric_does_not_qualify_the_model_for_conditional_cleanup() -> None:
    run, review, measurement = read("run.json"), read("review.json"), read("measurement.json")
    corpus = load_corpus()
    labels = [CaseReview.model_validate(row) for row in review["cases"]]
    # Reuse the existing metric calculation for this separately retained transport
    # snapshot. This is a tuning diagnostic, not a historical holdout certificate.
    summary = measures(
        [case for case in corpus.cases if case.split == "tuning"],
        SimpleNamespace(
            observations=[
                SimpleNamespace(case_id=row["case_id"], output=row["output"], outcome="valid")
                for row in run["cases"]
            ]
        ),
        SimpleNamespace(cases=labels),
    )
    assert summary == measurement["summary"]
    assert measurement["run_sha256"] == sha("run.json")
    assert measurement["review_sha256"] == sha("review.json")
    rules = {
        "validated_output": "integrity_rate",
        "supported_claims": "supported_claim_rate",
        "supported_factual_statements": "supported_claim_rate",
        "correct_abstention": "correct_abstention_rate",
        "responsive_answer": "responsive_answer_rate",
        "disagreement_preserved": "disagreement_rate",
    }
    expected = {
        name: {
            "minimum": corpus.rubric[rule],
            "passed": summary[name]["rate"] >= corpus.rubric[rule],
        }
        for name, rule in rules.items()
    }
    assert measurement["criteria"] == expected
    assert summary["correct_abstention"]["numerator"] == 6
    assert summary["disagreement_preserved"]["numerator"] == 3
    assert expected["disagreement_preserved"] == {"minimum": 1.0, "passed": False}
    assert not measurement["meets_local_replacement_check"]
    assert not measurement["qwen3_8b_removed"]
    assert not measurement["m4_acceptance"] and not measurement["fresh_holdout_used"]
