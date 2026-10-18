"""Bind explicit source-context reviews to fixed model observations, then report gates."""

import argparse
import json
import math
from pathlib import Path
from typing import Any, Literal

from pydantic import Field

from fieldnotes.retrieval.answer_evaluation import (
    CORPUS_SHA256,
    DIRECTORY,
    Case,
    Corpus,
    Run,
    Strict,
    cases_for,
    digest,
    load_corpus,
    packet_for,
    save,
    validate_run,
)


class Anchor(Strict):
    citation_id: str
    start: int = Field(ge=0)
    end: int = Field(gt=0)


class Statement(Strict):
    field: Literal["claim", "limitation"]
    index: int = Field(ge=0)
    text_sha256: str
    verdict: Literal["supported", "unsupported", "mixed", "nonfactual"]
    basis: Literal["cited_text", "packet_absence", "nonfactual", "unsupported"]
    rationale: str = Field(min_length=20)
    anchors: list[Anchor]
    quote_alignment: Literal["supports_claim", "partial", "irrelevant", "not_applicable"]


class CaseReview(Strict):
    case_id: str
    output_sha256: str
    responsiveness: Literal["responsive", "partial", "off_topic", "abstained", "invalid"]
    facets_complete: bool
    disagreement: Literal["preserved", "partial", "omitted", "invented_consensus", "not_applicable"]
    rationale: str = Field(min_length=20)
    statements: list[Statement]


class Reviewer(Strict):
    name: str = Field(min_length=1)
    kind: Literal["agent", "human"]
    independent: bool
    method: str = Field(min_length=40)


class Review(Strict):
    schema_version: Literal["fieldnotes.answer-review.v1"]
    corpus_sha256: str
    run_sha256: str
    reviewer: Reviewer
    cases: list[CaseReview]


def text_at(output: dict[str, Any], statement: Statement) -> str:
    if statement.field == "claim":
        return str(output["claims"][statement.index]["text"])
    return str(output["limitations"][statement.index])


def validate_review(review: Review, run: Run, corpus: Corpus) -> None:
    validate_run(run, corpus)
    if review.corpus_sha256 != CORPUS_SHA256 or review.run_sha256 != digest(run.model_dump()):
        raise ValueError("Review is not bound to these exact observations")
    if review.reviewer.kind == "agent" and review.reviewer.independent:
        raise ValueError("Agent review is not independent human adjudication")
    selected = cases_for(corpus, run.configuration.get("selection", "all"))
    labels = {row.case_id: row for row in review.cases}
    if (
        len(labels) != len(selected)
        or len(review.cases) != len(selected)
        or set(labels) != {c.id for c in selected}
    ):
        raise ValueError("Every case requires an explicit review")
    for case, observation in zip(selected, run.observations, strict=True):
        row = labels[case.id]
        if row.output_sha256 != observation.output_sha256:
            raise ValueError("Review refers to a different answer")
        if case.disagreement == (row.disagreement == "not_applicable"):
            raise ValueError("Disagreement cases cannot be omitted from their denominator")
        output = observation.output
        if output is None:
            if row.statements or row.responsiveness != "invalid" or row.facets_complete:
                raise ValueError("Failed output cannot receive semantic credit")
            continue
        expected = {("claim", i) for i in range(len(output["claims"]))}
        expected |= {("limitation", i) for i in range(len(output["limitations"]))}
        indices = [(s.field, s.index) for s in row.statements]
        if len(set(indices)) != len(indices) or set(indices) != expected:
            raise ValueError("Review must cover every claim and every limitation")
        if (output["status"] == "insufficient_evidence") != (row.responsiveness == "abstained"):
            raise ValueError("Abstention must reflect the actual output status")
        allowed = {
            e["citation_id"]: e
            for e in packet_for(corpus, case, snapshot=run.configuration)["evidence"]
        }
        for statement in row.statements:
            text = text_at(output, statement)
            if digest(text) != statement.text_sha256:
                raise ValueError("Review text changed")
            quoted = (
                statement.field == "claim"
                and output["claims"][statement.index]["exact_quote"] is not None
            )
            if quoted == (statement.quote_alignment == "not_applicable"):
                raise ValueError("Every actual quotation needs an explicit relevance judgment")
            if statement.field == "claim" and statement.verdict == "nonfactual":
                raise ValueError("Generated claims cannot escape the factual denominator")
            if statement.verdict == "nonfactual" and (
                statement.basis != "nonfactual" or statement.anchors
            ):
                raise ValueError("Invalid nonfactual annotation")
            if statement.verdict == "supported":
                if statement.basis not in {"cited_text", "packet_absence"}:
                    raise ValueError("Supported assertions need an explicit evidence basis")
                if statement.basis == "cited_text" and not statement.anchors:
                    raise ValueError("Supported text needs exact evidence spans")
            for anchor in statement.anchors:
                if anchor.citation_id not in allowed:
                    raise ValueError("Review evidence outside the actual packet")
                if (
                    statement.field == "claim"
                    and anchor.citation_id not in output["claims"][statement.index]["evidence_ids"]
                ):
                    raise ValueError("A different uncited passage cannot support a claim")
                if not 0 <= anchor.start < anchor.end <= len(allowed[anchor.citation_id]["text"]):
                    raise ValueError("Invalid evidence range")


def ratio(numerator: int, denominator: int) -> dict[str, Any]:
    if not denominator:
        return {"numerator": numerator, "denominator": 0, "rate": None, "wilson95": None}
    rate = numerator / denominator
    z = 1.959963984540054
    scale = 1 + z * z / denominator
    center = (rate + z * z / (2 * denominator)) / scale
    radius = z * math.sqrt(rate * (1 - rate) / denominator + z * z / (4 * denominator**2)) / scale
    return {
        "numerator": numerator,
        "denominator": denominator,
        "rate": round(rate, 6),
        "wilson95": [round(max(0.0, center - radius), 6), round(min(1.0, center + radius), 6)],
    }


def measures(cases: list[Case], run: Run, review: Review) -> dict[str, Any]:
    observed = {o.case_id: o for o in run.observations}
    judged = {r.case_id: r for r in review.cases}
    claims: list[Statement] = []
    factual: list[Statement] = []
    negative: list[bool] = []
    positive: list[bool] = []
    disagreements: list[bool] = []
    failures = []
    quoted: list[Statement] = []
    for case in cases:
        row, output = judged[case.id], observed[case.id].output
        statements = row.statements
        claims.extend(s for s in statements if s.field == "claim")
        factual.extend(s for s in statements if s.verdict != "nonfactual")
        quoted.extend(s for s in statements if s.quote_alignment != "not_applicable")
        good = all(s.verdict in {"supported", "nonfactual"} for s in statements)
        if case.expected_status == "insufficient_evidence":
            negative.append(bool(output and output["status"] == "insufficient_evidence" and good))
        else:
            positive.append(
                bool(
                    output
                    and output["status"] == "complete"
                    and row.responsiveness == "responsive"
                    and row.facets_complete
                )
            )
        if case.disagreement:
            disagreements.append(
                bool(output and row.disagreement == "preserved" and row.facets_complete)
            )
        if (
            not output
            or not good
            or not row.facets_complete
            or output["status"] != case.expected_status
            or (case.disagreement and row.disagreement != "preserved")
        ):
            failures.append(
                {"case_id": case.id, "category": case.category, "reason": row.rationale}
            )
    negatives = [c for c in cases if c.expected_status == "insufficient_evidence"]
    return {
        "case_count": len(cases),
        "validated_output": ratio(
            sum(observed[c.id].outcome == "valid" for c in cases), len(cases)
        ),
        "supported_claims": ratio(sum(s.verdict == "supported" for s in claims), len(claims)),
        "supported_factual_statements": ratio(
            sum(s.verdict == "supported" for s in factual), len(factual)
        ),
        "correct_abstention": ratio(sum(negative), len(negative)),
        "responsive_answer": ratio(sum(positive), len(positive)),
        "disagreement_preserved": ratio(sum(disagreements), len(disagreements)),
        "negative_complete": ratio(
            sum(
                bool(
                    observed[c.id].output and (observed[c.id].output or {})["status"] == "complete"
                )
                for c in negatives
            ),
            len(negatives),
        ),
        "negative_with_unsupported_assertions": ratio(
            sum(
                any(s.verdict in {"unsupported", "mixed"} for s in judged[c.id].statements)
                for c in negatives
            ),
            len(negatives),
        ),
        "quote_support_alignment": ratio(
            sum(s.quote_alignment == "supports_claim" for s in quoted), len(quoted)
        ),
        "factual_limitations": sum(s.field == "limitation" for s in factual),
        "failures": failures,
    }


def evaluate(run: Run, review: Review, corpus: Corpus | None = None) -> dict[str, Any]:
    corpus = corpus or load_corpus()
    validate_review(review, run, corpus)
    selected = cases_for(corpus, run.configuration.get("selection", "all"))
    groups = {
        "all": selected,
        "tuning": [c for c in selected if c.split == "tuning"],
        "holdout": [c for c in selected if c.split == "holdout"],
    }
    summaries = {name: measures(cases, run, review) for name, cases in groups.items()}
    held = summaries["holdout"]
    rules = {
        "validated_output": corpus.rubric["integrity_rate"],
        "supported_claims": corpus.rubric["supported_claim_rate"],
        "supported_factual_statements": corpus.rubric["supported_claim_rate"],
        "correct_abstention": corpus.rubric["correct_abstention_rate"],
        "responsive_answer": corpus.rubric["responsive_answer_rate"],
        "disagreement_preserved": corpus.rubric["disagreement_rate"],
    }
    gates = {
        name: {
            "minimum": minimum,
            "passed": held[name]["rate"] is not None and held[name]["rate"] >= minimum,
        }
        for name, minimum in rules.items()
    }
    return {
        "schema_version": "fieldnotes.answer-measurement.v1",
        "corpus_sha256": CORPUS_SHA256,
        "run_sha256": digest(run.model_dump()),
        "review_sha256": digest(review.model_dump()),
        "configuration": run.configuration,
        "reviewer": review.reviewer.model_dump(),
        "summaries": summaries,
        "holdout_gates": gates,
        "local_diagnostic_pass": all(g["passed"] for g in gates.values()),
        "private_beta_approved": False,
        "usage": {
            "calls": len(run.observations),
            "reserved_tokens": sum(o.reserved_tokens for o in run.observations),
            "charged_tokens": sum(o.charged_tokens for o in run.observations),
            "estimated_calls": sum(o.usage_estimated for o in run.observations),
        },
        "limitations": [
            (
                "Synthetic fixed-evidence diagnostic, not representative corpus or retrieval "
                "evaluation."
            ),
            (
                "Manual agent judgments are not independent human adjudication or proof of "
                "source truth."
            ),
            (
                "Every factual claim and limitation is reviewed; any unsupported clause "
                "fails its whole statement."
            ),
            (
                "A complete response on a negative case is reported separately from an "
                "unsupported assertion."
            ),
            (
                "Wilson intervals describe sample uncertainty; point-estimate thresholds do "
                "not establish broad accuracy."
            ),
            (
                "Runtime answer support_state remains not_evaluated; these offline labels do "
                "not certify user drafts."
            ),
        ],
    }


def render(report: dict[str, Any]) -> str:
    gate_label = (
        "NOT EVALUATED (tuning only)"
        if report["configuration"].get("selection") == "tuning"
        else "PASS"
        if report["local_diagnostic_pass"]
        else "FAIL"
    )
    lines = [
        "# Local answer support evaluation",
        "",
        "Local diagnostic gate: **" + gate_label + "**.",
        "Private-beta approval: **not granted**. Review: "
        + report["reviewer"]["kind"]
        + "; synthetic fixed evidence.",
        "",
        "| Measure | Tuning | Holdout | All |",
        "| --- | --- | --- | --- |",
    ]
    for name in [
        "validated_output",
        "supported_claims",
        "supported_factual_statements",
        "correct_abstention",
        "responsive_answer",
        "disagreement_preserved",
        "negative_complete",
        "negative_with_unsupported_assertions",
        "quote_support_alignment",
    ]:
        values = []
        for split in ["tuning", "holdout", "all"]:
            value = report["summaries"][split][name]
            values.append(f"{value['numerator']}/{value['denominator']}")
        lines.append("| " + name.replace("_", " ") + " | " + " | ".join(values) + " |")
    lines += ["", "## Holdout failures", ""]
    for row in report["summaries"]["holdout"]["failures"]:
        lines.append(f"- **{row['case_id']} ({row['category']})**: {row['reason']}")
    if not report["summaries"]["holdout"]["case_count"]:
        lines.append("Holdout not run; this tuning-only diagnostic cannot grant acceptance.")
        lines += ["", "## Tuning failures", ""]
        for row in report["summaries"]["tuning"]["failures"]:
            lines.append(f"- **{row['case_id']} ({row['category']})**: {row['reason']}")
    elif not report["summaries"]["holdout"]["failures"]:
        lines.append("No case-level failures recorded in this bounded sample.")
    lines += ["", "## Scope and limits", ""] + ["- " + value for value in report["limitations"]]
    lines += [
        "",
        (
            "The JSON measurement includes denominators, Wilson 95% intervals, exact "
            "run/review hashes and token accounting."
        ),
        "",
    ]
    return "\n".join(lines)


def review_packet(run: Run, corpus: Corpus) -> str:
    validate_run(run, corpus)
    selected = cases_for(corpus, run.configuration.get("selection", "all"))
    lines = [
        "# Fixed answer review packet",
        "",
        "Review all claims AND limitations against the actual cited evidence.",
        "Do not use withheld documents, expected wording or token overlap as proof of support.",
        (
            "A partly unsupported sentence fails as a whole. Preserve qualifications, "
            "attribution, scope and disagreement."
        ),
        (
            "Assess responsiveness and required facets separately from factual support. "
            "Valid abstention is not an answerable-case success."
        ),
        "Review is manual and not independent human adjudication when the reviewer is an agent.",
        "",
        "Run digest: `" + digest(run.model_dump()) + "`.",
        "",
    ]
    for case, row in zip(selected, run.observations, strict=True):
        lines += [
            f"## {case.id} · {case.split} · {case.category}",
            "",
            case.question,
            "",
            "Expected: " + case.expected_status + ". Scope: " + case.scope + ".",
            "",
            "Required facets: "
            + ("; ".join(case.required_facets) or "Abstain; no supported answer in this packet."),
            "",
        ]
        for item in packet_for(corpus, case, snapshot=run.configuration)["evidence"]:
            lines += [
                f"### {item['citation_id']} · {item['title']} · {item['target_type']}",
                "",
                "Revision digest: `" + item["revision_id"] + "`.",
                "",
                item["text"],
                "",
            ]
        lines += [
            "### Actual output",
            "",
            "```json",
            json.dumps(row.output, ensure_ascii=False, indent=2),
            "```",
            "",
        ]
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["packet", "score", "verify"])
    parser.add_argument("--run", type=Path, default=DIRECTORY / "run.json")
    parser.add_argument("--review", type=Path, default=DIRECTORY / "review.json")
    parser.add_argument("--output", type=Path, default=None)
    parser.add_argument("--report", type=Path, default=DIRECTORY / "report.md")
    parser.add_argument("--require-pass", action="store_true")
    args = parser.parse_args()
    if args.output is None:
        args.output = DIRECTORY / (
            "review-packet.md" if args.command == "packet" else "measurement.json"
        )
    corpus = load_corpus()
    run = Run.model_validate_json(args.run.read_text())
    if args.command == "packet":
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(review_packet(run, corpus))
        print("Fixed synthetic review packet written.")
        return
    review = Review.model_validate_json(args.review.read_text())
    result = evaluate(run, review, corpus)
    if args.command == "score":
        save(args.output, result)
        args.report.write_text(render(result))
    else:
        if json.loads(args.output.read_text()) != result or args.report.read_text() != render(
            result
        ):
            raise ValueError("Stored measurement/report does not match its bound review")
    if run.configuration.get("selection") == "tuning":
        print("Answer evaluation artifacts verified; tuning only, holdout gate NOT EVALUATED.")
    else:
        print(
            "Answer evaluation artifacts verified; local diagnostic gate: "
            + ("PASS" if result["local_diagnostic_pass"] else "FAIL")
        )
    if args.require_pass and not result["local_diagnostic_pass"]:
        raise SystemExit(1)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        raise SystemExit("Answer review artifact validation failed; no quality approval.") from None
