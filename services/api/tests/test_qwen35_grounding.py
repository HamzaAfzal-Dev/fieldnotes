"""Bind the retained quotation experiment without invoking a model in CI."""

import hashlib
import json
from types import SimpleNamespace

from fieldnotes.providers import qwen35_answers as quoted
from fieldnotes.providers.ollama_answers import encoded
from fieldnotes.retrieval.answer_evaluation import ROOT, digest, load_corpus, packet_for
from fieldnotes.retrieval.answer_review import CaseReview, measures

FOLDER = ROOT / "evals/answers/model-qwen35-grounding"


def read(folder: str, name: str):
    return json.loads((FOLDER / folder / name).read_text())


def sha(folder: str, name: str) -> str:
    return hashlib.sha256((FOLDER / folder / name).read_bytes()).hexdigest()


def test_retained_quotation_packets_protocol_usage_and_source_fidelity() -> None:
    run = read("quotes-v4", "run.json")
    review = read("quotes-v4", "review.json")
    protocol = run["protocol"]
    corpus = load_corpus()
    cases = [case for case in corpus.cases if case.split == "tuning"]
    assert run["finished"] and len(run["cases"]) == len(cases) == 20
    assert review["run_sha256"] == sha("quotes-v4", "run.json")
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
    assert empty == quoted.raw_prompt({"question": "", "evidence": []})
    assert material[4] == run["prompt_version"] == quoted.VERSION
    assert material[11:] == [quoted.FORMAT, "llamacpp"]
    assert not review["reviewer"]["independent"]
    assert (
        sum(row["reserved_tokens"] for row in run["cases"])
        == run["reserved_tokens"]
        <= run["maximum_reserved_tokens"]
    )
    for case, row, raw_label in zip(cases, run["cases"], review["cases"], strict=True):
        label = CaseReview.model_validate(raw_label)
        assert row["case_id"] == label.case_id == case.id
        packet = row["packet"]
        assert packet == packet_for(
            corpus, case, snapshot={"policy": packet["policy"], "packet_version": packet["version"]}
        )
        assert row["packet_sha256"] == digest(packet)
        assert row["state"] == "validated"
        output = quoted.validate_output(row["output"], packet)
        assert output == quoted.quotations(row["selection"], packet)
        assert digest(output) == row["output_sha256"] == label.output_sha256
        wire = quoted.raw_prompt(packet)
        assert hashlib.sha256(wire.encode()).hexdigest() == protocol["wire_sha256"][case.id]
        assert protocol["response_schemas"][case.id] == quoted.response_schema(packet)
        assert len(wire.encode()) + 8 + run["output_limit"] == row["reserved_tokens"] <= 8192
        assert 0 < row["input_tokens"] <= len(wire.encode()) + 8
        assert 0 < row["output_tokens"] <= 768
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
            if statement.field == "claim":
                assert statement.quote_alignment == "supports_claim"
                assert len(statement.anchors) == 1
                anchor = statement.anchors[0]
                passage = next(
                    p for p in packet["evidence"] if p["citation_id"] == anchor.citation_id
                )
                assert (anchor.start, anchor.end) == (0, len(passage["text"]))
                assert text == value["exact_quote"] == passage["text"]
                assert value["evidence_ids"] == [anchor.citation_id]


def test_quotation_metrics_do_not_certify_freeform_synthesis_or_m4() -> None:
    run, review, measurement = [
        read("quotes-v4", name) for name in ["run.json", "review.json", "measurement.json"]
    ]
    corpus = load_corpus()
    summary = measures(
        [case for case in corpus.cases if case.split == "tuning"],
        SimpleNamespace(
            observations=[
                SimpleNamespace(case_id=row["case_id"], output=row["output"], outcome="valid")
                for row in run["cases"]
            ]
        ),
        SimpleNamespace(cases=[CaseReview.model_validate(row) for row in review["cases"]]),
    )
    assert summary == measurement["summary"]
    rules = {
        "validated_output": "integrity_rate",
        "supported_claims": "supported_claim_rate",
        "supported_factual_statements": "supported_claim_rate",
        "correct_abstention": "correct_abstention_rate",
        "responsive_answer": "responsive_answer_rate",
        "disagreement_preserved": "disagreement_rate",
    }
    assert measurement["criteria"] == {
        name: {
            "minimum": corpus.rubric[rule],
            "passed": summary[name]["rate"] >= corpus.rubric[rule],
        }
        for name, rule in rules.items()
    }
    assert measurement["run_sha256"] == sha("quotes-v4", "run.json")
    assert measurement["review_sha256"] == sha("quotes-v4", "review.json")
    assert summary["responsive_answer"]["numerator"] == 14
    assert summary["disagreement_preserved"]["numerator"] == 4
    assert summary["correct_abstention"]["numerator"] == 6
    assert summary["quote_support_alignment"]["numerator"] == 18
    assert measurement["answer_style"] == "evidence_quotes"
    assert measurement["tuning_criteria_passed"]
    assert not measurement["freeform_synthesis_qualified"]
    assert not measurement["qwen3_8b_removed"]
    for artifact in [measurement, review]:
        assert not artifact["m4_acceptance"] and not artifact["fresh_holdout_used"]


def test_rejected_freeform_experiments_remain_bound_and_unqualified() -> None:
    for folder in ["rejected-v2", "rejected-v3"]:
        run, review = read(folder, "run.json"), read(folder, "review.json")
        assert review["run_sha256"] == sha(folder, "run.json")
        assert not review["complete_twenty_case_review"]
        assert not review["m4_acceptance"] and not review["fresh_holdout_used"]
        assert review["cases"]
        assert run["prompt_version"] != quoted.VERSION
    assert len(read("rejected-v3", "run.json")["cases"]) == 20
