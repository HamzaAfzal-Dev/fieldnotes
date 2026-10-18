"""Artifact/scoring integrity uses fixed observations and controlled providers, not model judges."""

import json
from copy import deepcopy
from pathlib import Path
from typing import Any

import pytest

from fieldnotes.providers.answers import fake_generate, validate_output
from fieldnotes.retrieval import answer_evaluation as evaluation
from fieldnotes.retrieval import answer_review as grading


def bundle() -> tuple[evaluation.Corpus, evaluation.Run, grading.Review]:
    corpus = evaluation.load_corpus()
    run = evaluation.Run.model_validate_json((evaluation.DIRECTORY / "run.json").read_text())
    review = grading.Review.model_validate_json((evaluation.DIRECTORY / "review.json").read_text())
    return corpus, run, review


def test_frozen_corpus_retained_review_and_measurement_are_consistent() -> None:
    corpus, run, review = bundle()
    result = grading.evaluate(run, review, corpus)
    assert result == json.loads((evaluation.DIRECTORY / "measurement.json").read_text())
    assert grading.render(result) == (evaluation.DIRECTORY / "report.md").read_text()
    assert (
        grading.review_packet(run, corpus)
        == (evaluation.DIRECTORY / "review-packet.md").read_text()
    )
    assert not result["local_diagnostic_pass"] and not result["private_beta_approved"]
    assert result["summaries"]["holdout"]["correct_abstention"]["denominator"] == 9
    assert result["summaries"]["holdout"]["disagreement_preserved"]["denominator"] == 6
    assert len(corpus.cases) == 50 and sum(c.split == "tuning" for c in corpus.cases) == 20


@pytest.mark.parametrize("case_id", ["Q11", "Q38", "Q39", "Q43", "Q44", "Q45", "Q47"])
def test_allowed_citations_and_exact_quotes_do_not_make_a_claim_supported(case_id: str) -> None:
    corpus, run, review = bundle()
    case = next(c for c in corpus.cases if c.id == case_id)
    observed = next(o for o in run.observations if o.case_id == case_id)
    assert observed.outcome == "valid"
    assert validate_output(observed.output, evaluation.packet_for(corpus, case)) == observed.output
    assessed = next(r for r in review.cases if r.case_id == case_id)
    assert any(s.field == "claim" and s.verdict == "unsupported" for s in assessed.statements)


def test_supported_main_claim_does_not_hide_contradictory_limitations() -> None:
    corpus, run, review = bundle()
    row = next(r for r in review.cases if r.case_id == "Q20")
    assert row.statements[0].verdict == "supported"
    assert all(s.verdict == "unsupported" for s in row.statements if s.field == "limitation")
    metrics = grading.measures([corpus.cases[19]], run, review)
    assert metrics["supported_claims"]["rate"] == 1
    assert metrics["supported_factual_statements"]["rate"] < 1


@pytest.mark.parametrize(
    "mutation",
    [
        "missing_case",
        "missing_limitation",
        "changed_output",
        "different_run",
        "invented_anchor",
        "uncited_anchor",
        "nonfactual_claim",
        "fake_independence",
        "skipped_conflict",
    ],
)
def test_incomplete_tampered_or_misrepresented_review_cannot_score(mutation: str) -> None:
    corpus, run, review = bundle()
    review = deepcopy(review)
    if mutation == "missing_case":
        review.cases.pop()
    elif mutation == "missing_limitation":
        review.cases[0].statements.pop()
    elif mutation == "changed_output":
        review.cases[0].output_sha256 = "changed"
    elif mutation == "different_run":
        review.run_sha256 = "different"
    elif mutation == "invented_anchor":
        review.cases[0].statements[0].anchors[0].end = 99_999
    elif mutation == "uncited_anchor":
        # E2 exists in Q32's packet, but claim zero cites only E1.
        row = next(r for r in review.cases if r.case_id == "Q32")
        row.statements[0].anchors[0].citation_id = "E2"
    elif mutation == "nonfactual_claim":
        review.cases[0].statements[0].verdict = "nonfactual"
    elif mutation == "fake_independence":
        review.reviewer.independent = True
    else:
        review.cases[25].disagreement = "not_applicable"
    with pytest.raises(ValueError):
        grading.evaluate(run, review, corpus)


@pytest.mark.parametrize(
    "mutation",
    [
        "partial",
        "duplicate",
        "different_packet",
        "different_text",
        "different_profile",
        "overspent",
        "unfinished",
        "unknown_usage",
    ],
)
def test_invalid_or_incomplete_run_is_not_quality_evidence(mutation: str) -> None:
    corpus, run, _ = bundle()
    run = deepcopy(run)
    if mutation == "partial":
        run.observations.pop()
    elif mutation == "duplicate":
        run.observations[1].case_id = run.observations[0].case_id
    elif mutation == "different_packet":
        run.observations[0].packet_sha256 = "changed"
    elif mutation == "different_text":
        assert run.observations[0].output
        run.observations[0].output["claims"][0]["text"] = "Changed after review"
    elif mutation == "different_profile":
        run.configuration["provider_id"] = "deterministic-fake"
    elif mutation == "overspent":
        run.max_reserved_tokens = 1
    elif mutation == "unfinished":
        row = run.observations[0]
        row.outcome = "started"
        row.output = None
        row.output_sha256 = evaluation.digest(None)
    else:
        run.observations[0].input_tokens = None
    with pytest.raises(ValueError):
        evaluation.validate_run(run, corpus)


def test_zero_claim_denominator_is_unknown_not_perfect_support() -> None:
    assert grading.ratio(0, 0)["rate"] is None
    result = grading.ratio(9, 10)
    assert result["rate"] == 0.9 and result["wilson95"][0] < 0.9 < result["wilson95"][1]


def test_foreign_and_withheld_material_is_never_in_model_packets() -> None:
    corpus = evaluation.load_corpus()
    for case in corpus.cases:
        packet = evaluation.packet_for(corpus, case)
        assert {e["evidence_id"] for e in packet["evidence"]} == set(case.documents)
        assert not set(case.documents) & set(case.excluded_documents)
        assert all(e["evidence_id"] != "foreign" for e in packet["evidence"])
    packet = evaluation.packet_for(corpus, corpus.cases[41])
    assert "240 credits" not in str(packet)


def test_runner_bounds_budget_and_never_repeats_ambiguous_started_calls(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "run.json"
    calls = 0

    def interrupted(packet: Any, config: Any, active: Any) -> Any:
        raise KeyboardInterrupt()

    monkeypatch.setattr(evaluation.answer_process, "generate", interrupted)
    with pytest.raises(ValueError):
        evaluation.generate_run(target, budget=1)
    assert not target.exists()
    with pytest.raises(KeyboardInterrupt):
        evaluation.generate_run(target)
    pending = evaluation.Run.model_validate_json(target.read_text())
    assert pending.observations[0].outcome == "started"

    def deterministic(packet: Any, config: Any, active: Any) -> Any:
        nonlocal calls
        calls += 1
        return {"output": fake_generate(packet), "input_tokens": 100, "output_tokens": 30}

    monkeypatch.setattr(evaluation.answer_process, "generate", deterministic)
    final = evaluation.generate_run(target, resume=True)
    assert calls == 49 and final.observations[0].outcome == "provider_error"
    assert final.observations[0].usage_estimated
    assert final.observations[0].charged_tokens == final.observations[0].reserved_tokens
    evaluation.generate_run(target, resume=True)
    assert calls == 49
    with pytest.raises(ValueError):
        evaluation.generate_run(target)


def test_always_abstaining_control_cannot_satisfy_answerable_quality_gates(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def deterministic(packet: Any, config: Any, active: Any) -> Any:
        return {"output": fake_generate(packet), "input_tokens": 100, "output_tokens": 30}

    monkeypatch.setattr(evaluation.answer_process, "generate", deterministic)
    run = evaluation.generate_run(tmp_path / "control.json")
    corpus, _, review = bundle()
    # Deliberately generous control labels still cannot give empty claims perfect support.
    review = deepcopy(review)
    review.run_sha256 = evaluation.digest(run.model_dump())
    for case, row, observation in zip(corpus.cases, review.cases, run.observations, strict=True):
        row.output_sha256 = observation.output_sha256
        row.responsiveness = "abstained"
        row.facets_complete = case.expected_status == "insufficient_evidence"
        row.disagreement = "omitted" if case.disagreement else "not_applicable"
        text = (observation.output or {})["limitations"][0]
        row.statements = [
            grading.Statement(
                field="limitation",
                index=0,
                text_sha256=evaluation.digest(text),
                verdict="nonfactual",
                basis="nonfactual",
                rationale="Deterministic control disclaimer, not a substantive research assertion.",
                anchors=[],
                quote_alignment="not_applicable",
            )
        ]
    result = grading.evaluate(run, review, corpus)
    assert not result["local_diagnostic_pass"]
    assert result["summaries"]["holdout"]["supported_claims"]["rate"] is None
    assert result["summaries"]["holdout"]["responsive_answer"]["numerator"] == 0


def test_historical_policy_snapshot_replays_after_current_policy_changes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    corpus, run, review = bundle()
    monkeypatch.setattr(evaluation, "POLICY", "A later policy, never used for this run.")
    monkeypatch.setattr(evaluation.local, "VERSION", "future-profile")
    monkeypatch.setattr(evaluation.local, "input_bound", lambda packet: 999999)
    evaluation.validate_run(run, corpus)
    assert grading.evaluate(run, review, corpus) == json.loads(
        (evaluation.DIRECTORY / "measurement.json").read_text()
    )


def test_resume_refuses_changed_policy_without_rewriting_observations(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, run, _ = bundle()
    target = tmp_path / "run.json"
    evaluation.save(target, run.model_dump())
    before = target.read_bytes()
    monkeypatch.setattr(evaluation, "POLICY", "A later policy requiring a separate run.")
    with pytest.raises(ValueError, match="mix model or prompt"):
        evaluation.generate_run(target, resume=True)
    assert target.read_bytes() == before


@pytest.mark.parametrize("field", ["policy", "repair_policy", "packet_version"])
def test_modified_historical_policy_cannot_reuse_existing_measurements(field: str) -> None:
    corpus, run, _ = bundle()
    run.configuration[field] += " changed"
    with pytest.raises(ValueError):
        evaluation.validate_run(run, corpus)


def test_tuning_selection_calls_only_tuning_and_cannot_grant_holdout_acceptance(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    corpus, _, original_review = bundle()
    selected = evaluation.cases_for(corpus, "tuning")
    questions = []

    def deterministic(packet: Any, config: Any, active: Any) -> Any:
        questions.append(packet["question"])
        return {"output": fake_generate(packet), "input_tokens": 100, "output_tokens": 30}

    monkeypatch.setattr(evaluation.answer_process, "generate", deterministic)
    run = evaluation.generate_run(tmp_path / "tuning.json", selection="tuning", budget=120000)
    assert questions == [c.question for c in selected]
    assert len(questions) == 20 and {o.case_id for o in run.observations} == {
        c.id for c in selected
    }
    labels = {r.case_id: r for r in original_review.cases}
    review = deepcopy(original_review)
    review.run_sha256 = evaluation.digest(run.model_dump())
    review.cases = [labels[c.id] for c in selected]
    for case, row, observation in zip(selected, review.cases, run.observations, strict=True):
        row.output_sha256 = observation.output_sha256
        row.responsiveness = "abstained"
        row.facets_complete = case.expected_status == "insufficient_evidence"
        row.disagreement = "omitted" if case.disagreement else "not_applicable"
        row.statements = [
            grading.Statement(
                field="limitation",
                index=0,
                text_sha256=evaluation.digest((observation.output or {})["limitations"][0]),
                verdict="nonfactual",
                basis="nonfactual",
                rationale="Deterministic control disclaimer, without a research assertion.",
                anchors=[],
                quote_alignment="not_applicable",
            )
        ]
    result = grading.evaluate(run, review, corpus)
    assert result["summaries"]["holdout"]["case_count"] == 0
    assert not result["local_diagnostic_pass"] and not result["private_beta_approved"]
    assert "Holdout not run" in grading.render(result)
    evaluation.generate_run(
        tmp_path / "tuning.json", selection="tuning", budget=120000, resume=True
    )
    assert len(questions) == 20
    # A tuning run cannot be resumed as a full run or relabeled as holdout evidence.
    with pytest.raises(ValueError):
        evaluation.generate_run(
            tmp_path / "tuning.json", selection="all", budget=120000, resume=True
        )
    run.configuration["selection"] = "all"
    with pytest.raises(ValueError):
        evaluation.validate_run(run, corpus)


def test_unknown_selection_is_rejected_without_inference(tmp_path: Path) -> None:
    target = tmp_path / "bad.json"
    with pytest.raises(ValueError):
        evaluation.generate_run(target, selection="holdout")
    assert not target.exists()


def test_retained_v2_tuning_review_is_replayable_but_never_holdout_acceptance() -> None:
    corpus = evaluation.load_corpus()
    root = evaluation.DIRECTORY / "prompt-v2-tuning"
    run = evaluation.Run.model_validate_json((root / "run.json").read_text())
    review = grading.Review.model_validate_json((root / "review.json").read_text())
    result = grading.evaluate(run, review, corpus)
    assert result == json.loads((root / "measurement.json").read_text())
    assert grading.render(result) == (root / "report.md").read_text()
    assert grading.review_packet(run, corpus) == (root / "review-packet.md").read_text()
    assert run.configuration["selection"] == "tuning"
    _, baseline, _ = bundle()
    assert run.configuration["model_digest"] == baseline.configuration["model_digest"]
    for case in evaluation.cases_for(corpus, "tuning"):
        before = evaluation.packet_for(corpus, case, snapshot=baseline.configuration)
        after = evaluation.packet_for(corpus, case, snapshot=run.configuration)
        assert before["evidence"] == after["evidence"] and before["question"] == after["question"]
    assert result["summaries"]["holdout"]["case_count"] == 0
    assert not result["local_diagnostic_pass"] and not result["private_beta_approved"]
    tuning = result["summaries"]["tuning"]
    assert tuning["correct_abstention"]["numerator"] == 5
    assert tuning["correct_abstention"]["denominator"] == 6
    assert tuning["disagreement_preserved"]["numerator"] == 0
    # Better structural validity and abstention still leave real semantic failures.
    clock = next(r for r in review.cases if r.case_id == "Q11")
    assert clock.statements[0].verdict == "unsupported"
    conversion = next(r for r in review.cases if r.case_id == "Q40")
    assert conversion.responsiveness == "off_topic"
