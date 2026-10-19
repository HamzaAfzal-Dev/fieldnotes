"""Candidate inference stays isolated from deployed model, consent and retained evidence."""

import hashlib
import json
from contextlib import nullcontext
from pathlib import Path
from typing import Any

import httpx
import pytest

from fieldnotes.providers import answer_process
from fieldnotes.providers import candidate_answers as candidate
from fieldnotes.providers import ollama_answers as local
from fieldnotes.retrieval import answer_evaluation as evaluation
from fieldnotes.retrieval import answer_review as grading
from tests.test_answers import setup, start
from tests.test_local_generation import output, packet, response


def mock_candidate(
    monkeypatch: Any, *, changed: bool = False, after: bool = False
) -> list[httpx.Request]:
    calls = []
    original = httpx.Client

    def handle(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        assert str(request.url).startswith(local.BASE)
        if request.url.path == "/api/version":
            return httpx.Response(200, json={"version": local.RUNTIME_VERSION})
        if request.url.path == "/api/tags":
            return httpx.Response(
                200,
                json={
                    "models": [
                        {"name": local.MODEL, "digest": local.MODEL_DIGEST},
                        {
                            "name": candidate.MODEL,
                            "digest": "changed"
                            if changed
                            and (not after or any(r.url.path == "/api/generate" for r in calls))
                            else candidate.MODEL_DIGEST,
                        },
                    ]
                },
            )
        assert request.url.path == "/api/generate"
        return httpx.Response(200, json=response(model=candidate.MODEL))

    monkeypatch.setattr(
        local.httpx, "Client", lambda **kw: original(transport=httpx.MockTransport(handle), **kw)
    )
    return calls


def test_candidate_transport_pins_8b_and_never_changes_deployed_identity(monkeypatch: Any) -> None:
    before = local.profile(768, 60)
    deployed = json.loads((evaluation.DIRECTORY / "prompt-v2-tuning/run.json").read_text())
    assert before == deployed["configuration"]["provider_id"]
    calls = mock_candidate(monkeypatch)
    assert candidate.infer(packet(), 768)["output"] == output()
    sent = json.loads(calls[2].content)
    assert calls[2].extensions["timeout"]["read"] == 3600
    assert sent["model"] == candidate.MODEL and candidate.MODEL != local.MODEL
    assert sent["raw"] is True and sent["think"] is False and "tools" not in sent
    assert sent["options"]["num_ctx"] == local.CONTEXT
    assert candidate.POLICY in sent["prompt"]
    assert "never-fetch.invalid" not in sent["prompt"]
    assert "\\u003c|im_end|\\u003e" in sent["prompt"]
    assert sent["prompt"].count("<|im_start|>user\n") == 1
    assert candidate.input_bound(packet()) >= len(sent["prompt"].encode())
    assert local.profile(768, 60) == before != candidate.profile(768, 60)


def test_candidate_json_format_keeps_the_prompt_and_evidence_checks(monkeypatch: Any) -> None:
    calls = mock_candidate(monkeypatch)
    incoming = packet()
    result = candidate.infer(incoming, 768, json_mode=True)
    sent = json.loads(calls[2].content)
    assert sent["format"] == "json"
    assert sent["prompt"] == candidate.raw_prompt(incoming)
    assert sent["model"] == candidate.MODEL
    assert result["output"] == output()
    assert evaluation.validate_output(result["output"], incoming) == output()
    result["output"]["claims"][0]["evidence_ids"] = ["FOREIGN"]
    with pytest.raises(ValueError):
        evaluation.validate_output(result["output"], incoming)


@pytest.mark.parametrize("after", [False, True])
def test_candidate_manifest_mismatch_is_rejected(monkeypatch: Any, after: bool) -> None:
    mock_candidate(monkeypatch, changed=True, after=after)
    with pytest.raises(local.GenerationUnavailable):
        candidate.infer(packet(), 768)


@pytest.mark.parametrize("changed", [False, True])
def test_candidate_stage_preserves_deployed_manifest(
    tmp_path: Path, monkeypatch: Any, changed: bool
) -> None:
    default = tmp_path / "profile.json"
    default.write_text(
        json.dumps({"model": local.MODEL, "digest": local.MODEL_DIGEST, "protocol": local.VERSION})
    )
    before = default.read_bytes()
    mock_candidate(monkeypatch, changed=changed)
    monkeypatch.setattr(local, "MODEL_ROOT", tmp_path)
    monkeypatch.setattr(local, "serving", lambda: nullcontext(None))
    monkeypatch.setattr(
        candidate.subprocess, "run", lambda *a, **kw: pytest.fail("Unneeded download")
    )
    if changed:
        with pytest.raises(local.GenerationUnavailable):
            candidate.setup()
        assert not (tmp_path / "candidate-profile.json").exists()
    else:
        candidate.setup()
        assert (
            json.loads((tmp_path / "candidate-profile.json").read_text())["digest"]
            == candidate.MODEL_DIGEST
        )
    assert default.read_bytes() == before


def test_server_cannot_select_candidate_with_client_provider_id(tenant: dict[str, Any]) -> None:
    _, handle = setup(tenant)
    tenant["settings"].answer_backend = "ollama"
    result = start(tenant, handle, provider_id=candidate.profile(768, 60))
    assert result.status_code == 409 and result.json()["error"]["code"] == "answer_provider_changed"


def test_candidate_runner_is_explicit_bounded_and_resumes_only_same_identity(
    tmp_path: Path,
    monkeypatch: Any,
) -> None:
    calls = []

    def controlled(packet: Any, config: Any, active: Any, **kw: Any) -> Any:
        calls.append(kw)
        assert packet["policy"] == candidate.POLICY
        return {
            "output": {"status": "insufficient_evidence", "claims": [], "limitations": []},
            "input_tokens": 100,
            "output_tokens": 30,
        }

    monkeypatch.setattr(answer_process, "generate", controlled)
    target = tmp_path / "candidate.json"
    run = evaluation.generate_run(target, selection="tuning", budget=180000, candidate=True)
    assert len(calls) == 20 and all(c == {"candidate": True} for c in calls)
    assert run.configuration["model"] == candidate.MODEL
    assert run.configuration["provider_id"] == candidate.profile(768, 60)
    evaluation.validate_run(run, evaluation.load_corpus())
    evaluation.generate_run(target, selection="tuning", budget=180000, candidate=True, resume=True)
    assert len(calls) == 20
    before = target.read_bytes()
    with pytest.raises(ValueError):
        evaluation.generate_run(target, selection="tuning", budget=180000, resume=True)
    assert target.read_bytes() == before


@pytest.mark.parametrize(
    "directory",
    [
        "prompt-v3-tuning",
        "prompt-v4-tuning",
        "prompt-v5-tuning",
        "model-4b-tuning",
    ],
)
def test_rejected_prompt_observations_reviews_and_wire_snapshots_remain_replayable(
    directory: str,
) -> None:
    corpus = evaluation.load_corpus()
    root = evaluation.DIRECTORY / directory
    run = evaluation.Run.model_validate_json((root / "run.json").read_text())
    review = grading.Review.model_validate_json((root / "review.json").read_text())
    result = grading.evaluate(run, review, corpus)
    assert result == json.loads((root / "measurement.json").read_text())
    assert grading.render(result) == (root / "report.md").read_text()
    assert grading.review_packet(run, corpus) == (root / "review-packet.md").read_text()
    assert not result["local_diagnostic_pass"] and not result["private_beta_approved"]
    protocol = json.loads((root / "protocol.json").read_text())
    assert protocol["prompt_version"] == run.configuration["prompt_version"]
    assert run.configuration["policy"] in protocol["prefix"]
    assert set(protocol["raw_prompt_sha256s"]) == {o.case_id for o in run.observations}
    for case, observation in zip(
        evaluation.cases_for(corpus, "tuning"), run.observations, strict=True
    ):
        p = evaluation.packet_for(corpus, case, snapshot=run.configuration)
        data = {
            "question": p["question"],
            "evidence": [
                {k: item[k] for k in ["citation_id", "target_type", "title", "text"]}
                for item in p["evidence"]
            ],
        }
        wire = protocol["prefix"] + local.encoded(data) + protocol["suffix"]
        assert hashlib.sha256(wire.encode()).hexdigest() == protocol["raw_prompt_sha256s"][case.id]
        assert len(wire.encode()) + 8 + 768 == observation.reserved_tokens


def test_example_contamination_passes_references_but_fails_semantic_review() -> None:
    root = evaluation.DIRECTORY / "prompt-v4-tuning"
    run = evaluation.Run.model_validate_json((root / "run.json").read_text())
    review = grading.Review.model_validate_json((root / "review.json").read_text())
    row = next(o for o in run.observations if o.case_id == "Q27")
    assert row.outcome == "valid"
    assessed = next(r for r in review.cases if r.case_id == "Q27")
    assert assessed.statements[1].verdict == "unsupported"
    assert not assessed.facets_complete


def test_8b_model_comparison_uses_identical_wire_prompt_to_earlier_candidates() -> None:
    corpus = evaluation.load_corpus()
    root = evaluation.DIRECTORY / "prompt-v5-tuning"
    run = evaluation.Run.model_validate_json((root / "run.json").read_text())
    protocol = json.loads((root / "protocol.json").read_text())
    assert candidate.MODEL == "qwen3:8b"
    assert candidate.MODEL_DIGEST == (
        "500a1f067a9f782620b40bee6f7b0c89e17ae61f686b92c24933e4ca4b2b8b41"
    )
    model_root = evaluation.DIRECTORY / "model-4b-tuning"
    paired = json.loads((model_root / "protocol.json").read_text())
    assert paired["raw_prompt_sha256s"] == protocol["raw_prompt_sha256s"]
    larger = json.loads((evaluation.DIRECTORY / "model-8b-tuning/protocol.json").read_text())
    assert larger["prompt_version"] == candidate.VERSION
    for key in ("prefix", "suffix", "raw_prompt_sha256s"):
        assert larger[key] == paired[key]
    for case in evaluation.cases_for(corpus, "tuning"):
        p = evaluation.packet_for(corpus, case, snapshot=run.configuration)
        raw = candidate.raw_prompt(p)
        assert hashlib.sha256(raw.encode()).hexdigest() == protocol["raw_prompt_sha256s"][case.id]


def test_canonical_quote_does_not_repair_a_corrupted_generated_numeric_value() -> None:
    root = evaluation.DIRECTORY / "model-4b-tuning"
    run = evaluation.Run.model_validate_json((root / "run.json").read_text())
    review = grading.Review.model_validate_json((root / "review.json").read_text())
    observed = next(o for o in run.observations if o.case_id == "Q40")
    assessed = next(r for r in review.cases if r.case_id == "Q40")
    assert observed.outcome == "valid"
    assert assessed.statements[0].verdict == "mixed"
    assert assessed.statements[0].quote_alignment == "partial"
    assert not assessed.facets_complete


@pytest.mark.parametrize("filename", ["runtime-probe.json", "runtime-probe-second.json"])
def test_8b_runtime_failures_preserve_exact_packet_and_unknown_usage(filename: str) -> None:
    corpus = evaluation.load_corpus()
    root = evaluation.DIRECTORY / "model-8b-tuning"
    row = json.loads((root / filename).read_text())
    assert row["configuration"] == evaluation.configuration(
        corpus, selection="tuning", candidate=True
    )
    case = next(c for c in corpus.cases if c.id == row["case_id"])
    assert case.id == "Q01" and case.split == "tuning"
    packet = evaluation.packet_for(corpus, case, snapshot=row["configuration"])
    assert row["packet_sha256"] == evaluation.digest(packet)
    assert row["reserved_tokens"] == candidate.input_bound(packet) + 768
    assert row["charged_tokens"] == row["reserved_tokens"] == 4710
    assert row["input_tokens"] is None and row["output_tokens"] is None
    assert row["usage_estimated"] is True
    assert row["outcome"] == "provider_error" and row["output"] is None
    assert row["seconds"] >= row["configuration"]["deadline_seconds"]
    assert row["hardware_memory_bytes"] == 8 * 1024**3
    protocol = json.loads((root / "protocol.json").read_text())
    assert protocol["prompt_version"] == row["configuration"]["prompt_version"]
    assert (
        hashlib.sha256(candidate.raw_prompt(packet).encode()).hexdigest()
        == (protocol["raw_prompt_sha256s"][case.id])
    )


def test_extended_evaluation_binds_timeout_and_cannot_resume_short_run(
    tmp_path: Path, monkeypatch: Any
) -> None:
    calls = []

    def controlled(packet: Any, config: Any, active: Any, **kw: Any) -> Any:
        calls.append(kw)
        return {
            "output": {"status": "insufficient_evidence", "claims": [], "limitations": []},
            "input_tokens": 100,
            "output_tokens": 30,
        }

    monkeypatch.setattr(answer_process, "generate", controlled)
    target = tmp_path / "extended.json"
    run = evaluation.generate_run(
        target, selection="tuning", candidate=True, timeout_seconds=3600, budget=180000
    )
    assert len(calls) == 20
    assert all(c == {"candidate": True, "candidate_timeout_seconds": 3600} for c in calls)
    assert run.configuration["deadline_seconds"] == 3600
    assert run.configuration["provider_id"] == candidate.profile(768, 3600)
    evaluation.validate_run(run, evaluation.load_corpus())
    before = target.read_bytes()
    with pytest.raises(ValueError, match="Resume cannot mix"):
        evaluation.generate_run(
            target, selection="tuning", candidate=True, budget=180000, resume=True
        )
    assert target.read_bytes() == before and len(calls) == 20


@pytest.mark.parametrize("timeout", [0, 3601, True, 1.5])
def test_evaluation_rejects_invalid_stall_guards(timeout: Any) -> None:
    with pytest.raises(ValueError):
        evaluation.configuration(candidate=True, timeout_seconds=timeout)


def test_application_evaluation_cannot_select_long_candidate_timeout() -> None:
    with pytest.raises(ValueError):
        evaluation.configuration(timeout_seconds=3600)


def test_completed_extended_probe_binds_cache_format_usage_and_manual_review() -> None:
    root = evaluation.DIRECTORY / "model-8b-tuning"
    row = json.loads((root / "runtime-probe-q8-json.json").read_text())
    review = json.loads((root / "probe-source-review.json").read_text())
    corpus = evaluation.load_corpus()
    case = next(c for c in corpus.cases if c.id == row["case_id"])
    assert case.id == "Q01" and case.split == "tuning"
    packet = evaluation.packet_for(corpus, case, snapshot=row["configuration"])
    assert row["configuration"] == evaluation.configuration(
        corpus, selection="tuning", candidate=True, timeout_seconds=3600
    )
    assert row["packet_sha256"] == review["packet_sha256"] == evaluation.digest(packet)
    assert row["experimental_profile_id"] == evaluation.digest(
        [row["configuration"], row["runtime_options"], row["decoding_options"]]
    )
    assert row["runtime_options"]["OLLAMA_KV_CACHE_TYPE"] == "q8_0"
    assert row["observed_runner_flags"]["--cache-type-k"] == "q8_0"
    assert row["observed_runner_flags"]["--cache-type-v"] == "q8_0"
    assert row["decoding_options"] == {"format": "json"}
    assert row["outcome"] == "valid" and not row["usage_estimated"]
    assert row["input_tokens"] + row["output_tokens"] == row["charged_tokens"] == 890
    assert 60 < row["seconds"] < row["configuration"]["deadline_seconds"]
    assert evaluation.validate_output(row["output"], packet) == row["output"]
    assert review["trial_sha256"] == evaluation.digest(row)
    assert review["output_sha256"] == evaluation.digest(row["output"])
    assert not review["reviewer"]["independent"] and not review["m4_acceptance_granted"]
    assert not review["comparisons_tested"] and not review["abstention_tested"]
    for statement in review["statements"]:
        claim = row["output"]["claims"][statement["index"]]
        assert statement["text_sha256"] == evaluation.digest(claim["text"])
        anchor = statement["anchors"][0]
        evidence = next(e for e in packet["evidence"] if e["citation_id"] == anchor["citation_id"])
        assert evidence["text"][anchor["start"] : anchor["end"]] == claim["exact_quote"]


@pytest.mark.parametrize("filename", ["runtime-probe-extended.json", "runtime-probe-q8-cache.json"])
def test_operator_cancelled_trials_are_not_reported_as_exhausted_deadlines(filename: str) -> None:
    root = evaluation.DIRECTORY / "model-8b-tuning"
    row = json.loads((root / filename).read_text())
    assert row["ended_by_operator"] is True
    assert row["outcome"] in {"provider_error", "cancelled"} and row["output"] is None
    assert row["seconds"] < row["configuration"]["deadline_seconds"] == 3600
    assert row["charged_tokens"] == row["reserved_tokens"] == 4710
    assert row["usage_estimated"] and row["input_tokens"] is None and row["output_tokens"] is None
