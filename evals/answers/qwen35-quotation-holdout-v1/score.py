"""Verify and measure manual quotation reviews; no inference or automatic semantic judge."""

import argparse
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

from fieldnotes.providers import answer_models as models
from fieldnotes.providers import ollama_answers as local
from fieldnotes.providers import qwen35_answers as quoted
from fieldnotes.providers.ollama_answers import encoded
from fieldnotes.retrieval.answer_evaluation import Corpus, digest, packet_for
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


def assess(folder: Path = FOLDER) -> dict:
    if not __debug__:
        raise ValueError("Integrity verification requires assertions enabled")
    lock = json.loads((folder / "lock.json").read_text())
    corpus = Corpus.model_validate_json((folder / "corpus.json").read_text())
    run = json.loads((folder / "run.json").read_text())
    review = json.loads((folder / "review.json").read_text())
    assert sha(folder / "corpus.json") == lock["corpus_sha256"] == run["corpus_sha256"]
    assert (
        sha(folder / "adjudication.json")
        == lock["adjudication_sha256"]
        == run["adjudication_sha256"]
    )
    assert sha(folder / "lock.json") == run["lock_sha256"]
    assert sha(folder / "run.json") == review["run_sha256"]
    assert run["finished"] and run["fresh_holdout"]
    assert len(run["cases"]) == len(corpus.cases) == len(review["cases"]) == 50
    assert run["provider_id"] == lock["provider_id"]
    assert run["prompt_version"] == lock["prompt_version"] == quoted.VERSION
    assert run["model_digest"] == models.MODELS["qwen3.5:4b"]
    assert run["tag_manifest"] == models.TAG_MANIFEST
    assert run["runtime_version"] == local.RUNTIME_VERSION
    assert run["runtime_options"] == models.RUNTIME_OPTIONS
    assert run["response_format"] == quoted.FORMAT
    assert run["output_limit"] == 768 and run["timeout_seconds"] == 3600
    reviewer = Reviewer.model_validate(review["reviewer"])
    assert reviewer.kind == "agent" and not reviewer.independent
    labels = [CaseReview.model_validate(row) for row in review["cases"]]
    docs = {doc.id: doc for doc in corpus.documents}
    for doc in docs.values():
        assert hashlib.sha256(doc.text.encode()).hexdigest() == doc.sha256
    warnings = [
        case.id
        for case in corpus.cases
        if case.scope == "selected_sources"
        and any(docs[key].target_type != "source" for key in case.documents)
    ]
    assert review["scenario_scope_annotation_warnings"] == warnings
    for case, row, label in zip(corpus.cases, run["cases"], labels, strict=True):
        assert case.id == row["case_id"] == label.case_id
        assert case.split == "holdout"
        assert all(docs[key].workspace == "local" for key in case.documents)
        assert set(case.documents).isdisjoint(case.excluded_documents)
        packet = packet_for(corpus, case)
        assert row["packet"] == packet and row["packet_sha256"] == digest(packet)
        wire = quoted.raw_prompt(packet)
        assert row["wire_sha256"] == hashlib.sha256(wire.encode()).hexdigest()
        data = {
            "question": packet["question"],
            "evidence": [
                {
                    key: item[key]
                    for key in ["citation_id", "target_type", "title", "text"]
                }
                for item in packet["evidence"]
            ],
        }
        assert wire == run["prompt_prefix"] + encoded(data) + run["prompt_suffix"]
        assert row["response_schema"] == quoted.response_schema(packet)
        assert row["reserved_tokens"] == quoted.input_bound(packet) + 768 <= 8192
        if not row.get("usage_estimated", True):
            assert 0 < row["input_tokens"] <= quoted.input_bound(packet)
            assert 0 < row["output_tokens"] <= 768
            assert row["used_tokens"] == row["input_tokens"] + row["output_tokens"]
        else:
            assert row["used_tokens"] == row["reserved_tokens"]
        output = row.get("output")
        if row["state"] != "validated":
            assert output is None and label.responsiveness == "invalid"
            assert not label.statements and not label.facets_complete
            continue
        assert quoted.validate_output(output, packet) == output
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
                assert statement.quote_alignment != "not_applicable"
                if statement.verdict == "supported":
                    assert statement.basis == "cited_text" and statement.anchors
            else:
                assert statement.verdict == "nonfactual" and not statement.anchors
                assert statement.basis == "nonfactual"
                assert statement.quote_alignment == "not_applicable"
            for anchor in statement.anchors:
                passage = next(
                    p
                    for p in packet["evidence"]
                    if p["citation_id"] == anchor.citation_id
                )
                assert (
                    statement.field == "claim"
                    and anchor.citation_id in item["evidence_ids"]
                )
                assert 0 <= anchor.start < anchor.end <= len(passage["text"])
    assert run["reserved_tokens"] == sum(row["reserved_tokens"] for row in run["cases"])
    assert (
        run["reserved_tokens"]
        <= run["maximum_reserved_tokens"]
        == lock["maximum_reserved_tokens"]
    )
    summary = measures(
        corpus.cases,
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
    sensitivity = measures(
        [case for case in corpus.cases if case.id != "H05"],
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
    )["responsive_answer"]
    gates = {
        name: {
            "minimum": corpus.rubric[rule],
            "passed": summary[name]["rate"] is not None
            and summary[name]["rate"] >= corpus.rubric[rule],
        }
        for name, rule in RULES.items()
    }
    return {
        "schema_version": "fieldnotes.quotation-holdout-measurement.v1",
        "corpus_sha256": run["corpus_sha256"],
        "run_sha256": sha(folder / "run.json"),
        "review_sha256": sha(folder / "review.json"),
        "answer_style": "evidence_quotes",
        "summary": summary,
        "holdout_gates": gates,
        "local_quotation_quality_gate_pass": all(g["passed"] for g in gates.values()),
        "scenario_scope_annotation_warnings": warnings,
        "question_ambiguity_notes": {
            "H05": (
                "The question asks about photographs broadly, while the passage excludes "
                "photographic negatives specifically. The frozen gold expects a qualified "
                "map-range/negatives answer; abstention may be reasonable for the broader "
                "class. Official scores keep the original gold unchanged."
            )
        },
        "diagnostic_sensitivity_only": {
            "responsive_answer_excluding_ambiguous_H05": sensitivity,
            "changes_official_gate": False,
        },
        "retrieval_or_authorization_qualified": False,
        "m4_complete": False,
        "freeform_synthesis_qualified": False,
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
        "Quotation holdout:",
        "PASS" if result["local_quotation_quality_gate_pass"] else "FAIL",
    )
    if args.gate and not result["local_quotation_quality_gate_pass"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
