"""Offline verification of the complete manually reviewed Groq tuning benchmark."""

import argparse
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from fieldnotes.config import Settings
from fieldnotes.providers import groq_answers as groq
from fieldnotes.providers.answers import validate_output
from fieldnotes.retrieval.answer_evaluation import digest, load_corpus, packet_for
from fieldnotes.retrieval.answer_review import CaseReview, Reviewer, measures

FOLDER = Path(__file__).resolve().parent
RULES = {
    "validated_output": "integrity_rate",
    "supported_claims": "supported_claim_rate",
    "supported_factual_statements": "supported_claim_rate",
    "correct_abstention": "correct_abstention_rate",
    "responsive_answer": "responsive_answer_rate",
    "disagreement_preserved": "disagreement_rate",
}


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def assess(
    folder: Path = FOLDER, *, expected_version: str = "groq-evidence-draft-v1"
) -> dict[str, Any]:
    if not __debug__:
        raise ValueError("Integrity verification requires assertions enabled")
    run = json.loads((folder / "run.json").read_text())
    review = json.loads((folder / "review.json").read_text())
    corpus = load_corpus()
    cases = [case for case in corpus.cases if case.split == "tuning"]
    assert run["finished"] and len(run["cases"]) == len(cases) == 20
    assert review["run_sha256"] == sha(folder / "run.json")
    assert len(review["cases"]) == len(cases)
    reviewer = Reviewer.model_validate(review["reviewer"])
    assert reviewer.kind == "agent" and not reviewer.independent
    assert not review["m4_acceptance"] and not review["fresh_holdout_used"]
    config = Settings(_env_file=None, answer_backend="groq")
    version = run["prompt_version"]
    assert run["provider_id"] == groq.identity(config, version=version)
    assert run["model_name"] == groq.MODEL and run["model_digest"] is None
    assert version == expected_version
    assert run["endpoint"] == groq.ENDPOINT and run["schema"] == groq.output_schema(
        version
    )
    assert run["output_limit"] == config.answer_max_output_tokens == 768
    assert run["timeout_seconds"] == config.answer_timeout_seconds == 60
    assert run["repair_enabled"] is False
    labels = [CaseReview.model_validate(row) for row in review["cases"]]
    for case, row, label in zip(cases, run["cases"], labels, strict=True):
        assert case.id == row["case_id"] == label.case_id
        packet = packet_for(corpus, case)
        assert packet == row["packet"] and digest(packet) == row["packet_sha256"]
        request = groq.payload(packet, config.answer_max_output_tokens, version=version)
        assert row["request"] == request
        wire = json.dumps(request, ensure_ascii=False, sort_keys=True).encode()
        assert row["request_sha256"] == hashlib.sha256(wire).hexdigest()
        assert (
            row["reserved_tokens"]
            == groq.input_bound(packet, version=version) + 768
            <= 8192
        )
        assert type(row["input_tokens"]) is int and 0 < row[
            "input_tokens"
        ] <= groq.input_bound(packet, version=version)
        assert type(row["output_tokens"]) is int and 0 < row["output_tokens"] <= 768
        assert row["used_tokens"] == row["input_tokens"] + row["output_tokens"]
        assert not row["usage_estimated"]
        if row["state"] != "validated":
            assert row.get("output") is None and label.responsiveness == "invalid"
            assert not label.statements and not label.facets_complete
            continue
        output = validate_output(row["output"], packet)
        if groq.context_fields(version):
            assert groq.assemble(row["provider_output"], version) == output
        assert digest(output) == row["output_sha256"] == label.output_sha256
        assert (output["status"] == "insufficient_evidence") == (
            label.responsiveness == "abstained"
        )
        assert case.disagreement != (label.disagreement == "not_applicable")
        expected = {("claim", i) for i in range(len(output["claims"]))} | {
            ("limitation", i) for i in range(len(output["limitations"]))
        }
        assert len(label.statements) == len(expected)
        assert {(s.field, s.index) for s in label.statements} == expected
        for statement in label.statements:
            item = (
                output["claims"][statement.index]
                if statement.field == "claim"
                else output["limitations"][statement.index]
            )
            text = item["text"] if statement.field == "claim" else item
            assert digest(text) == statement.text_sha256
            if statement.field == "claim":
                assert statement.verdict != "nonfactual"
                assert (item["exact_quote"] is None) == (
                    statement.quote_alignment == "not_applicable"
                )
            if statement.verdict == "nonfactual":
                assert (
                    statement.field == "limitation" and statement.basis == "nonfactual"
                )
                assert not statement.anchors
            if statement.verdict == "supported":
                assert statement.basis in {"cited_text", "packet_absence"}
                assert statement.basis != "cited_text" or statement.anchors
            for anchor in statement.anchors:
                passage = next(
                    p
                    for p in packet["evidence"]
                    if p["citation_id"] == anchor.citation_id
                )
                assert 0 <= anchor.start < anchor.end <= len(passage["text"])
                if statement.field == "claim":
                    assert anchor.citation_id in item["evidence_ids"]
    assert (
        sum(row["reserved_tokens"] for row in run["cases"])
        == run["reserved_tokens"]
        <= run["maximum_reserved_tokens"]
        == 180000
    )
    summary = measures(
        cases,
        SimpleNamespace(
            observations=[
                SimpleNamespace(
                    case_id=row["case_id"],
                    output=row.get("output"),
                    outcome="valid" if row["state"] == "validated" else "invalid",
                )
                for row in run["cases"]
            ]
        ),
        SimpleNamespace(cases=labels),
    )
    criteria = {
        name: {
            "minimum": corpus.rubric[rule],
            "passed": summary[name]["rate"] is not None
            and summary[name]["rate"] >= corpus.rubric[rule],
        }
        for name, rule in RULES.items()
    }
    return {
        "schema_version": "fieldnotes.groq-tuning-measurement.v1",
        "run_sha256": sha(folder / "run.json"),
        "review_sha256": sha(folder / "review.json"),
        "summary": summary,
        "criteria": criteria,
        "meets_local_replacement_check": all(
            item["passed"] for item in criteria.values()
        ),
        "m4_acceptance": False,
        "fresh_holdout_used": False,
        "local_models_removed": False,
        "private_beta_approved": False,
        "usage": {
            "calls": len(run["cases"]),
            "reserved_tokens": run["reserved_tokens"],
            "charged_tokens": sum(row["used_tokens"] for row in run["cases"]),
            "estimated_calls": sum(row["usage_estimated"] for row in run["cases"]),
            "elapsed_seconds_sum": round(
                sum(row["elapsed_seconds"] for row in run["cases"]), 3
            ),
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--gate", action="store_true")
    args = parser.parse_args()
    result = assess()
    path = FOLDER / "measurement.json"
    if args.write:
        with path.open("x") as stream:
            json.dump(result, stream, indent=2)
            stream.write("\n")
    else:
        assert json.loads(path.read_text()) == result
    print(
        "Groq tuning replacement check:",
        "PASS" if result["meets_local_replacement_check"] else "FAIL",
    )
    if args.gate and not result["meets_local_replacement_check"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
