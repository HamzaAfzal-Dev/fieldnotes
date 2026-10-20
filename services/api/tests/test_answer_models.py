"""Model selection traverses actual admission, persistence and worker fences."""

import json
from datetime import timedelta
from typing import Any

import httpx
import pytest
from pydantic import ValidationError
from sqlalchemy import update

from fieldnotes.config import Settings
from fieldnotes.domain import answers
from fieldnotes.persistence.schema import answer_runs, now
from fieldnotes.providers import answer_models as models
from fieldnotes.providers import answer_process
from fieldnotes.providers import ollama_answers as local
from tests.test_answers import delete_parent, get, setup, start, stored
from tests.test_local_generation import packet
from tests.test_sources import base


def enable(t: dict[str, Any]) -> list[dict[str, Any]]:
    config = t["settings"]
    config.answer_backend = "ollama"
    config.answer_models = ",".join(models.MODELS)
    config.answer_model = "qwen3.5:4b"
    config.answer_timeout_seconds = 3600
    return models.choices(config)


@pytest.mark.parametrize("selected", [0, 1])
@pytest.mark.parametrize("outcome", ["complete", "cancel", "delete", "expire"])
def test_selection_persists_and_worker_uses_pinned_model_with_long_lease(
    tenant: Any, monkeypatch: Any, selected: int, outcome: str
) -> None:
    t = tenant
    parent, handle = setup(t)
    choices = enable(t)
    choice = choices[selected]
    assert start(t, handle).status_code == 409
    assert start(t, handle, provider_id="qwen3.5:4b").status_code == 409
    assert start(t, handle, provider_id=choice["provider_id"], consent=False).status_code == 422
    queued = start(t, handle, provider_id=choice["provider_id"]).json()
    assert queued["model_name"] == choice["model_name"]
    assert queued["model_digest"] == models.MODELS[choice["model_name"]]
    assert queued["reserved_units"] <= local.CONTEXT
    # Simulate another default choice on worker startup. The admitted profile wins.
    t["settings"].answer_model = choices[1 - selected]["model_name"]
    observed = []

    def generate(value: Any, config: Any, active: Any) -> Any:
        observed.append(config.answer_model)
        row = stored(t, queued["id"])
        assert row["lease_until"] > now() + timedelta(seconds=3500)
        assert active()
        if outcome == "cancel":
            t["client"].post(base(t) + "/answers/" + queued["id"] + "/cancel")
        elif outcome == "delete":
            delete_parent(t, "note", parent)
        elif outcome == "expire":
            with t["admin"].begin() as conn:
                conn.execute(
                    update(answer_runs)
                    .where(answer_runs.c.id == queued["id"])
                    .values(lease_until=now() - timedelta(seconds=1))
                )
        if outcome != "complete":
            assert not active()
        generated = {
            "output": {
                "status": "complete",
                "claims": [
                    {
                        "text": "Synthetic lease evidence.",
                        "evidence_ids": ["E1"],
                        "exact_quote": "Synthetic lease evidence.",
                    }
                ],
                "limitations": [],
            },
            "input_tokens": 120,
            "output_tokens": 40,
        }
        if models.uses_quotes(config):
            from fieldnotes.providers.qwen35_answers import quotations

            generated["output"] = quotations({"evidence_ids": ["E1"]}, value)
        return generated

    monkeypatch.setattr(answer_process, "generate", generate)
    assert answers.process_one(t["engine"], t["settings"], workspace=t["workspace"])
    assert observed == [choice["model_name"]]
    final = get(t, queued["id"])
    assert (
        final["status"]
        == {"complete": "complete", "cancel": "cancelled", "delete": "stale", "expire": "failed"}[
            outcome
        ]
    )
    if outcome == "complete":
        assert final["used_units"] == 160 and not final["usage_estimated"]
    else:
        assert final["output"] is None
    # Exact replay still returns the original run regardless of default selection.
    assert start(t, handle, provider_id=choice["provider_id"]).json() == final


def test_removed_profile_never_silently_falls_back(tenant: Any, monkeypatch: Any) -> None:
    t = tenant
    _, handle = setup(t)
    choice = enable(t)[1]
    run = start(t, handle, provider_id=choice["provider_id"]).json()
    t["settings"].answer_models = "qwen3.5:4b"
    monkeypatch.setattr(answer_process, "generate", lambda *a: pytest.fail("No fallback call"))
    assert answers.process_one(t["engine"], t["settings"], workspace=t["workspace"])
    assert get(t, run["id"])["error_code"] == "answer_configuration_changed"


@pytest.mark.parametrize("model", list(models.MODELS))
def test_transport_uses_exact_selected_manifest_and_json_contract(
    monkeypatch: Any, model: str
) -> None:
    original = httpx.Client
    sent = []

    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/version":
            return httpx.Response(200, json={"version": local.RUNTIME_VERSION})
        if request.url.path == "/api/tags":
            return httpx.Response(
                200,
                json={
                    "models": [
                        {
                            "name": model,
                            "digest": models.TAG_MANIFEST
                            if model == "qwen3.5:4b"
                            else models.MODELS[model],
                        }
                    ]
                },
            )
        if request.url.path == "/api/show":
            return httpx.Response(
                200,
                json={
                    "manifests": [
                        {"digest": models.MODELS[model], "runner": "llamacpp", "selected": True}
                    ]
                },
            )
        body = json.loads(request.content)
        sent.append(body)
        return httpx.Response(
            200,
            json={
                "model": model,
                "done": True,
                "done_reason": "stop",
                "prompt_eval_count": 100,
                "eval_count": 30,
                "response": json.dumps(
                    {"status": "insufficient_evidence", "claims": [], "limitations": ["Absent."]}
                ),
            },
        )

    monkeypatch.setattr(
        local.httpx, "Client", lambda **kw: original(transport=httpx.MockTransport(handle), **kw)
    )
    assert models.infer(packet(), 768, model)["input_tokens"] == 100
    assert sent[0]["model"] == model
    if model == "qwen3.5:4b":
        assert sent[0]["format"]["properties"]["evidence_ids"]["items"]["enum"] == ["E1"]
    else:
        assert sent[0]["format"] == "json"
    assert sent[0].get("runner") == ("llamacpp" if model == "qwen3.5:4b" else None)
    assert "never-fetch.invalid" not in sent[0]["prompt"]


@pytest.mark.parametrize("allowed", ["unknown", "qwen3:8b,qwen3:8b", "qwen3:1.7b"])
def test_unknown_or_duplicate_operator_catalog_is_rejected(allowed: str) -> None:
    with pytest.raises(ValidationError):
        Settings(answer_backend="ollama", answer_models=allowed)


def test_explicit_recovery_can_choose_another_model_without_retargeting_evidence(
    tenant: Any,
) -> None:
    t = tenant
    _, handle = setup(t)
    choices = enable(t)
    original = start(t, handle, provider_id=choices[0]["provider_id"]).json()
    t["client"].post(base(t) + "/answers/" + original["id"] + "/cancel")
    response = t["client"].post(
        base(t) + "/answers/" + original["id"] + "/retry",
        json={"consent": True, "provider_id": choices[1]["provider_id"]},
        headers={"Idempotency-Key": "selected-model-recovery"},
    )
    assert response.status_code == 202
    recovery = response.json()
    assert recovery["model_name"] == "qwen3:8b"
    assert recovery["provider"] != original["provider"]
    assert recovery["evidence"] == original["evidence"]
    assert recovery["retry_of"] == original["id"]


def test_built_catalog_requires_exact_installation_descriptor(
    tmp_path: Any, monkeypatch: Any
) -> None:
    from fieldnotes import local_deployment as deployment

    monkeypatch.setenv("FIELDNOTES_LOCAL_ANSWER_BACKEND", "local")
    monkeypatch.setattr(deployment, "DIRECTORY", tmp_path)
    monkeypatch.setattr(local, "MODEL_ROOT", tmp_path / "models")
    local.MODEL_ROOT.mkdir()
    (tmp_path / "credentials.json").write_text(json.dumps({"session_secret": "synthetic-key"}))
    assert deployment.settings().answer_backend == "fake"
    models.descriptor().write_text(
        json.dumps(
            {
                "version": models.VERSION,
                "models": models.MODELS,
                "qwen35_tag_manifest": models.TAG_MANIFEST,
            }
        )
    )
    config = deployment.settings()
    assert config.answer_backend == "ollama" and config.answer_timeout_seconds == 3600
    assert len(models.choices(config)) == 2
    models.descriptor().write_text(
        json.dumps({"version": models.VERSION, "models": {"foreign": "wrong"}})
    )
    with pytest.raises(ValueError, match="descriptor differs"):
        deployment.settings()


@pytest.mark.parametrize("after", [False, True])
@pytest.mark.parametrize("changed", ["tag", "child", "runner"])
def test_qwen35_tag_and_selected_runner_are_verified_before_and_after_inference(
    monkeypatch: Any, after: bool, changed: str
) -> None:
    calls = []

    def request(client: Any, method: str, path: str, payload: Any = None) -> Any:
        calls.append(path)
        corrupt = ("/api/generate" in calls) if after else True
        if path == "/api/version":
            return {"version": local.RUNTIME_VERSION}
        if path == "/api/tags":
            return {
                "models": [
                    {
                        "name": "qwen3.5:4b",
                        "digest": "changed"
                        if corrupt and changed == "tag"
                        else models.TAG_MANIFEST,
                    }
                ]
            }
        if path == "/api/show":
            assert payload == {"model": "qwen3.5:4b", "runner": "llamacpp"}
            return {
                "manifests": [
                    {
                        "selected": True,
                        "digest": "changed"
                        if corrupt and changed == "child"
                        else models.MODELS["qwen3.5:4b"],
                        "runner": "mlx" if corrupt and changed == "runner" else "llamacpp",
                    }
                ]
            }
        return {
            "model": "qwen3.5:4b",
            "done": True,
            "done_reason": "stop",
            "prompt_eval_count": 100,
            "eval_count": 20,
            "response": "{}",
        }

    monkeypatch.setattr(local, "request_json", request)
    with pytest.raises(local.GenerationUnavailable):
        models.infer(packet(), 768, "qwen3.5:4b")
    assert calls.count("/api/generate") == int(after)


def test_retained_qwen35_smoke_binds_tuning_packets_outputs_and_source_review() -> None:
    import hashlib

    from fieldnotes.providers.answers import validate_output
    from fieldnotes.retrieval.answer_evaluation import ROOT, digest, load_corpus, packet_for

    folder = ROOT / "evals/answers/model-qwen35-smoke"
    raw = (folder / "run.json").read_bytes()
    run = json.loads(raw)
    review = json.loads((folder / "review.json").read_text())
    protocol = json.loads((ROOT / "evals/answers/model-qwen35-tuning/protocol.json").read_text())
    assert (
        run["provider_id"]
        == "local-choice-"
        + hashlib.sha256(local.encoded(protocol["profile_material"]).encode()).hexdigest()[:40]
    )
    assert review["run_sha256"] == hashlib.sha256(raw).hexdigest()
    assert review["m4_acceptance"] is False and review["fresh_holdout_used"] is False
    assert not review["independent_human_review"]
    corpus = load_corpus()
    assert [row["case_id"] for row in run["cases"]] == ["Q01", "Q27", "Q36"]
    for row, reviewed in zip(run["cases"], review["cases"], strict=True):
        case = next(case for case in corpus.cases if case.id == row["case_id"])
        assert case.split == "tuning" and row["packet"] == packet_for(corpus, case)
        assert digest(row["packet"]) == row["packet_sha256"]
        assert validate_output(row["output"], row["packet"]) == row["output"]
        assert digest(row["output"]) == reviewed["output_sha256"] == row["output_sha256"]
        assert row["used_tokens"] == row["input_tokens"] + row["output_tokens"]
        assert not row["usage_estimated"]
        for claim, label in zip(row["output"]["claims"], reviewed["claims"], strict=True):
            assert digest(claim) == label["claim_sha256"]
            assert label["label"] == "supported"  # Recorded agent review, not a semantic judge.
            for anchor in label["anchors"]:
                assert anchor["citation_id"] in claim["evidence_ids"]
                assert any(
                    anchor["quote"] in passage["text"]
                    for passage in row["packet"]["evidence"]
                    if passage["citation_id"] == anchor["citation_id"]
                )


def test_retained_ui_observations_keep_profile_usage_and_duplicate_claim_caveat() -> None:
    import hashlib

    from fieldnotes.retrieval.answer_evaluation import ROOT, digest

    folder = ROOT / "evals/answers/model-qwen35-smoke"
    review = json.loads((folder / "ui-review.json").read_text())
    assert review["m4_acceptance"] is False
    for item in review["observations"]:
        raw = (folder / item["file"]).read_bytes()
        row = json.loads(raw)
        assert hashlib.sha256(raw).hexdigest() == item["sha256"]
        assert digest(row["output"]) == item["output_sha256"]
        assert row["model_digest"] == models.MODELS["qwen3.5:4b"]
        assert row["input_tokens"] > 0 and row["output_tokens"] > 0
        assert not row["usage_estimated"]
        if item["file"] == "ui-direct.json":
            assert row["output"]["claims"][0] == row["output"]["claims"][1]
            assert item["quality_issues"]
        else:
            assert row["output"]["status"] == "insufficient_evidence"
