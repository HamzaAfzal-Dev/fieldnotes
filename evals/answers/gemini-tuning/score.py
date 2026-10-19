"""Offline integrity and unchanged semantic rubric for explicit Gemini candidates."""

import argparse
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from fieldnotes.providers import gemini_candidate as gemini
from fieldnotes.providers.answers import validate_output
from fieldnotes.retrieval.answer_evaluation import (
    CORPUS_SHA256,
    digest,
    load_corpus,
    packet_for,
)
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


def assess(folder: Path = FOLDER) -> dict[str, Any]:
    if not __debug__:
        raise ValueError("Assertions required for artifact verification")
    run = json.loads((folder / "run.json").read_text())
    corpus = load_corpus()
    cases = [case for case in corpus.cases if case.split == "tuning"]
    model = run["model_name"]
    assert run["provider_id"] == gemini.identity(model)
    assert run["endpoint"] == gemini.endpoint(model)
    assert run["corpus_sha256"] == CORPUS_SHA256
    assert run["prompt_version"] == gemini.VERSION and run["model_digest"] is None
    assert run["output_limit"] == gemini.MAXIMUM == 1500
    assert run["timeout_seconds"] == gemini.TIMEOUT == 180
    assert run["context_limit"] == gemini.CONTEXT == 8192
    assert run["repair_enabled"] is False
    assert run["minimum_seconds_between_call_starts"] == 12
    assert len(run["cases"]) <= len(cases) == 20
    assert (
        run["reserved_tokens"]
        == sum(
            gemini.input_bound(packet_for(corpus, case)) + gemini.MAXIMUM
            for case in cases
        )
        <= run["maximum_reserved_tokens"]
        == 180000
    )
    for case, row in zip(cases, run["cases"], strict=False):
        packet = packet_for(corpus, case)
        assert case.id == row["case_id"]
        assert row["packet"] == packet and row["packet_sha256"] == digest(packet)
        assert row["request"] == gemini.payload(packet)
        assert row["request_sha256"] == digest(row["request"])
        assert row["reserved_tokens"] == gemini.input_bound(packet) + 1500 <= 8192
        if row["usage_estimated"]:
            assert row["used_tokens"] == row["reserved_tokens"]
            assert row["state"] == "provider_error"
            assert row.get("output") is None
            assert row == run["cases"][-1]  # Stop immediately after uncertain work.
            continue
        assert type(row["input_tokens"]) is int and 0 < row[
            "input_tokens"
        ] <= gemini.input_bound(packet)
        assert type(row["output_tokens"]) is int and 0 < row["output_tokens"] <= 1500
        assert row["output_tokens"] == row["visible_tokens"] + row["thinking_tokens"]
        assert row["used_tokens"] == row["input_tokens"] + row["output_tokens"]
        assert row["model_version"] == model or row["model_version"].startswith(
            model + "-"
        )
        assert row["output_sha256"] == digest(row["output"])
        assert row["state"] in {"validated", "invalid_output"}
        if row["state"] == "validated":
            assert validate_output(row["output"], packet) == row["output"]
        else:
            assert row["output"] is None
    complete = len(run["cases"]) == len(cases)
    assert run["finished"] == (
        complete and all(r["state"] == "validated" for r in run["cases"])
    )
    result: dict[str, Any] = {
        "schema_version": "fieldnotes.gemini-tuning-measurement.v1",
        "run_sha256": sha(folder / "run.json"),
        "complete_benchmark": complete,
        "meets_local_replacement_check": False,
        "m4_acceptance": False,
        "fresh_holdout_used": False,
        "private_beta_approved": False,
        "local_models_removed": False,
        "usage": {
            "calls": len(run["cases"]),
            "reserved_tokens_for_planned_run": run["reserved_tokens"],
            "attempted_reservations": sum(r["reserved_tokens"] for r in run["cases"]),
            "charged_tokens": sum(r["used_tokens"] for r in run["cases"]),
            "estimated_calls": sum(r["usage_estimated"] for r in run["cases"]),
            "elapsed_seconds_sum": round(
                sum(r["elapsed_seconds"] for r in run["cases"]), 3
            ),
        },
    }
    if not complete:
        assert run["cases"] and run["cases"][-1]["state"] == "provider_error"
        result["stopped_error"] = run["cases"][-1]["error_code"]
        return result
    review = json.loads((folder / "review.json").read_text())
    assert review["run_sha256"] == sha(folder / "run.json")
    reviewer = Reviewer.model_validate(review["reviewer"])
    assert reviewer.kind == "agent" and not reviewer.independent
    assert not review["m4_acceptance"] and not review["fresh_holdout_used"]
    labels = [CaseReview.model_validate(r) for r in review["cases"]]
    assert len(labels) == 20
    for case, row, label in zip(cases, run["cases"], labels, strict=True):
        assert case.id == label.case_id
        output = row.get("output")
        assert label.output_sha256 == digest(output)
        if output is None:
            assert label.responsiveness == "invalid" and not label.facets_complete
            assert not label.statements
            continue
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
            claim = (
                output["claims"][statement.index]
                if statement.field == "claim"
                else None
            )
            text = (
                claim["text"]
                if claim is not None
                else output["limitations"][statement.index]
            )
            assert statement.text_sha256 == digest(text)
            if claim is not None:
                assert statement.verdict != "nonfactual"
                assert (claim["exact_quote"] is None) == (
                    statement.quote_alignment == "not_applicable"
                )
            if statement.verdict == "supported":
                assert statement.basis in {"cited_text", "packet_absence"}
                assert statement.basis != "cited_text" or statement.anchors
            if statement.verdict == "nonfactual":
                assert (
                    claim is None
                    and statement.basis == "nonfactual"
                    and not statement.anchors
                )
            for anchor in statement.anchors:
                passage = next(
                    p
                    for p in row["packet"]["evidence"]
                    if p["citation_id"] == anchor.citation_id
                )
                assert 0 <= anchor.start < anchor.end <= len(passage["text"])
                assert claim is None or anchor.citation_id in claim["evidence_ids"]
    result["review_sha256"] = sha(folder / "review.json")
    summary = measures(
        cases,
        SimpleNamespace(
            observations=[
                SimpleNamespace(
                    case_id=r["case_id"],
                    output=r.get("output"),
                    outcome="valid" if r["state"] == "validated" else "invalid",
                )
                for r in run["cases"]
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
    result.update(
        summary=summary,
        criteria=criteria,
        meets_local_replacement_check=all(c["passed"] for c in criteria.values()),
    )
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder", type=Path, default=FOLDER)
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--gate", action="store_true")
    args = parser.parse_args()
    result = assess(args.folder)
    path = args.folder / "measurement.json"
    if args.write:
        with path.open("x") as stream:
            json.dump(result, stream, indent=2)
            stream.write("\n")
    else:
        assert json.loads(path.read_text()) == result
    print(
        "Gemini tuning:",
        "PASS" if result["meets_local_replacement_check"] else "NOT QUALIFIED",
    )
    if args.gate and not result["meets_local_replacement_check"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
