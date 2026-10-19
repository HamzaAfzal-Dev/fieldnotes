"""The prompt candidate reuses the pinned, bounded and cancellable transport."""

import json
import subprocess
import sys
import time
from typing import Any

import httpx
import pytest

from fieldnotes.config import Settings
from fieldnotes.providers import answer_models as models
from fieldnotes.providers import answer_process
from fieldnotes.providers import ollama_answers as local
from fieldnotes.providers import qwen35_answers as candidate
from tests.test_local_generation import packet


def config() -> Settings:
    return Settings(
        _env_file=None,
        answer_backend="ollama",
        answer_models="qwen3.5:4b",
        answer_model="qwen3.5:4b",
        answer_timeout_seconds=3600,
    )


def test_candidate_sends_only_bounded_pinned_evidence_and_preserves_measured_usage(
    monkeypatch: Any,
) -> None:
    original = httpx.Client
    requests = []

    def handle(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.path == "/api/version":
            return httpx.Response(200, json={"version": local.RUNTIME_VERSION})
        if request.url.path == "/api/tags":
            return httpx.Response(
                200, json={"models": [{"name": "qwen3.5:4b", "digest": models.TAG_MANIFEST}]}
            )
        if request.url.path == "/api/show":
            return httpx.Response(
                200,
                json={
                    "manifests": [
                        {
                            "digest": models.MODELS["qwen3.5:4b"],
                            "runner": "llamacpp",
                            "selected": True,
                        }
                    ]
                },
            )
        sent = json.loads(request.content)
        assert sent["model"] == "qwen3.5:4b" and sent["runner"] == "llamacpp"
        assert sent["raw"] is True and sent["think"] is False
        assert sent["format"]["properties"]["evidence_ids"]["maxItems"] == 1
        citations = sent["format"]["properties"]["evidence_ids"]
        assert citations["maxItems"] == 1 and citations["items"]["enum"] == ["E1"]
        assert sent["keep_alive"] == 0 and "tools" not in sent
        assert "never-fetch.invalid" not in sent["prompt"]
        assert "\\u003c|im_end|\\u003e" in sent["prompt"]
        assert candidate.input_bound(packet()) == len(sent["prompt"].encode()) + 8
        return httpx.Response(
            200,
            json={
                "model": "qwen3.5:4b",
                "done": True,
                "done_reason": "stop",
                "prompt_eval_count": 120,
                "eval_count": 30,
                "response": json.dumps({"evidence_ids": ["E1"]}),
            },
        )

    monkeypatch.setattr(
        local.httpx, "Client", lambda **kw: original(transport=httpx.MockTransport(handle), **kw)
    )
    result = candidate.infer(packet(), 768)
    assert result["input_tokens"] == 120 and result["output_tokens"] == 30
    assert result["output"]["claims"][0]["text"] == packet()["evidence"][0]["text"]
    assert result["output"]["claims"][0]["exact_quote"] == packet()["evidence"][0]["text"]
    assert sum(r.url.path == "/api/show" for r in requests) == 2


@pytest.mark.parametrize(
    "changes", [{"qwen35_candidate": "true"}, {"qwen35_candidate": True, "candidate": True}]
)
def test_evaluation_override_is_trusted_and_strict(monkeypatch: Any, changes: Any) -> None:
    monkeypatch.setattr(
        answer_process.subprocess, "Popen", lambda *a, **kw: pytest.fail("No child may start")
    )
    with pytest.raises(local.GenerationUnavailable):
        answer_process.generate(packet(), config(), lambda: True, **changes)
    with pytest.raises(local.GenerationUnavailable):
        answer_process.generate(packet(), Settings(), lambda: True, qwen35_candidate=True)


@pytest.mark.parametrize("cancel", [False, True])
def test_prompt_candidate_keeps_watchdog_and_cancellation_without_inheriting_secrets(
    monkeypatch: Any, cancel: bool
) -> None:
    original = subprocess.Popen
    children = []
    monkeypatch.setenv("FIELDNOTES_SESSION_SECRET", "synthetic-do-not-forward")

    def spawn(command: Any, **kw: Any) -> Any:
        assert command[2] == "fieldnotes.providers.qwen35_answers"
        assert "--model" not in command
        assert "FIELDNOTES_SESSION_SECRET" not in kw["env"]
        child = original([sys.executable, "-c", "import time; time.sleep(30)"], **kw)
        children.append(child)
        return child

    monkeypatch.setattr(answer_process.subprocess, "Popen", spawn)
    with pytest.raises(local.GenerationUnavailable):
        answer_process.generate(
            packet(),
            config(),
            lambda: not cancel,
            qwen35_candidate=True,
            deadline=time.monotonic() + 0.2,
        )
    assert children[0].poll() is not None


@pytest.mark.parametrize(
    "selection",
    [
        {"evidence_ids": ["foreign"]},
        {"evidence_ids": ["E1", "E1"]},
        {"evidence_ids": [True]},
        {"evidence_ids": "E1"},
        {"evidence_ids": [], "claims": ["invented"]},
    ],
)
def test_selection_cannot_inject_prose_repeat_or_retarget_evidence(selection: Any) -> None:
    with pytest.raises(ValueError):
        candidate.quotations(selection, packet())


def test_source_fidelity_is_revalidated_and_large_quotes_have_a_separate_bounded_envelope() -> None:
    from fieldnotes.providers.answers import validate_output

    p = packet()
    p["evidence"][0]["text"] = "A" * 1500
    p["evidence"].append(p["evidence"][0] | {"citation_id": "E2", "text": "B" * 1500})
    assert candidate.input_bound(p) + 768 <= 8192
    result = candidate.quotations({"evidence_ids": ["E1", "E2"]}, p)
    assert candidate.validate_output(result, p) == result
    with pytest.raises(ValueError):
        validate_output(result, p)
    result["claims"][0]["text"] = "Unsupported generated interpretation."
    with pytest.raises(ValueError):
        candidate.validate_output(result, p)
    empty = candidate.quotations({"evidence_ids": []}, p)
    assert empty["status"] == "insufficient_evidence" and not empty["claims"]
    assert candidate.validate_output(empty, p) == empty
    assert candidate.input_bound(
        p | {"repair": "output_validation_failed"}
    ) > candidate.input_bound(p)
