"""Synthetic HTTP and real PostgreSQL provider boundaries; no live Groq calls."""

import json
from typing import Any

import httpx
import pytest
from pydantic import SecretStr

from fieldnotes.config import Settings
from fieldnotes.domain import answers
from fieldnotes.providers import answer_process
from fieldnotes.providers import groq_answers as groq
from fieldnotes.providers.ollama_answers import GenerationUnavailable
from tests.test_answers import delete_parent, get, setup, start, stored
from tests.test_local_generation import packet
from tests.test_sources import base


def config(**changes: Any) -> Settings:
    return Settings(
        _env_file=None,
        answer_backend="groq",
        groq_api_key=SecretStr("synthetic-test-only"),
        **changes,
    )


def output() -> dict[str, Any]:
    return {
        "status": "complete",
        "claims": [
            {
                "text": "Synthetic lease evidence.",
                "evidence_ids": ["E1"],
                "exact_quote": "Synthetic lease evidence.",
            }
        ],
        "limitations": [],
    }


def response(**changes: Any) -> dict[str, Any]:
    return {
        "model": groq.MODEL,
        "choices": [{"finish_reason": "stop", "message": {"content": json.dumps(output())}}],
        "usage": {"prompt_tokens": 120, "completion_tokens": 40},
    } | changes


def transport(monkeypatch: Any, body: Any, status: int = 200) -> list[Any]:
    original = httpx.Client
    calls = []

    def handle(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(status, json=body)

    monkeypatch.setattr(
        groq.httpx, "Client", lambda **kw: original(transport=httpx.MockTransport(handle), **kw)
    )
    return calls


def test_fixed_endpoint_minimal_context_and_secret_free_identity(monkeypatch: Any) -> None:
    calls = transport(monkeypatch, response())
    value = packet() | {
        "private_db_url": "must-not-send",
        "arbitrary_url": "https://never-fetch.invalid",
    }
    result = groq.infer(value, config())
    assert result == {"output": output(), "input_tokens": 120, "output_tokens": 40}
    assert len(calls) == 1 and str(calls[0].url) == groq.ENDPOINT
    assert calls[0].headers["Authorization"] == "Bearer synthetic-test-only"
    sent = json.loads(calls[0].content)
    assert sent["model"] == groq.MODEL and sent["response_format"]["json_schema"]["strict"]
    assert sent["max_completion_tokens"] == 768 and sent["stream"] is False
    assert "tools" not in sent and "tool_choice" not in sent
    assert "must-not-send" not in calls[0].content.decode()
    assert "never-fetch.invalid" not in calls[0].content.decode()
    assert "synthetic-test-only" not in repr(config())
    assert "groq_api_key" not in config().model_dump()
    rotated = config().model_copy(update={"groq_api_key": SecretStr("rotated-synthetic")})
    assert groq.identity(rotated) == groq.identity(config())
    from fieldnotes.providers.answers import repair_prompt

    assert groq.input_bound(repair_prompt(value)) > groq.input_bound(value)


@pytest.mark.parametrize("status", [401, 429, 500, 302])
def test_provider_errors_do_not_retry_redirect_or_expose_error_bodies(
    monkeypatch: Any, status: int
) -> None:
    calls = transport(monkeypatch, {"error": "private source echo synthetic-test-only"}, status)
    with pytest.raises(GenerationUnavailable, match="Groq request failed") as exc:
        groq.infer(packet(), config())
    assert "private" not in str(exc.value) and "synthetic-test-only" not in str(exc.value)
    assert len(calls) == 1


@pytest.mark.parametrize(
    "changes",
    [
        {"model": "other-model"},
        {"usage": {"prompt_tokens": True, "completion_tokens": 40}},
        {"usage": {"prompt_tokens": 120, "completion_tokens": 99999}},
    ],
)
def test_unverified_usage_or_model_cannot_publish(monkeypatch: Any, changes: Any) -> None:
    transport(monkeypatch, response(**changes))
    with pytest.raises(GenerationUnavailable):
        groq.infer(packet(), config())


@pytest.mark.parametrize(
    "choice",
    [
        {"finish_reason": "length", "message": {"content": "partial"}},
        {"finish_reason": "stop", "message": {"content": "not json"}},
        {"finish_reason": "stop", "message": {"content": "{}", "tool_calls": [{"name": "fetch"}]}},
    ],
)
def test_incomplete_invalid_or_tool_responses_keep_usage_but_not_output(
    monkeypatch: Any, choice: Any
) -> None:
    transport(monkeypatch, response(choices=[choice]))
    result = groq.infer(packet(), config())
    assert result == {"output": None, "input_tokens": 120, "output_tokens": 40}


def test_private_key_file_and_missing_key_fail_before_network(
    tmp_path: Any, monkeypatch: Any
) -> None:
    path = tmp_path / "key"
    selected = config().model_copy(update={"groq_api_key": None, "groq_api_key_file": path})
    assert not groq.available(selected)
    monkeypatch.setattr(groq.httpx, "Client", lambda **kw: pytest.fail("No network"))
    with pytest.raises(GenerationUnavailable):
        groq.infer(packet(), selected)
    path.write_text("synthetic-file-key")
    path.chmod(0o644)
    assert not groq.available(selected)
    path.chmod(0o600)
    assert groq.available(selected) and groq.credential(selected) == "synthetic-file-key"


@pytest.mark.parametrize("outcome", ["complete", "cancel", "delete", "unknown"])
def test_cloud_run_uses_actual_pg_consent_budget_and_publication_fences(
    tenant: Any, monkeypatch: Any, outcome: str
) -> None:
    t = tenant
    parent, handle = setup(t)
    t["settings"].answer_backend = "groq"
    t["settings"].groq_api_key = SecretStr("synthetic-test-only")
    provider = answers.provider_id(t["settings"])
    assert start(t, handle).status_code == 409
    assert start(t, handle, provider_id=provider, consent=False).status_code == 422
    history = t["client"].get(base(t) + "/answers").json()
    assert history["backend"] == "groq" and history["unit"] == "tokens"
    assert history["model_choices"][0]["model_name"] == groq.MODEL
    queued = start(t, handle, provider_id=provider).json()
    assert queued["processing_location"] == "external" and queued["model_digest"] is None
    assert queued["model_name"] == groq.MODEL and queued["prompt_version"] == groq.VERSION
    assert 0 < queued["reserved_units"] <= groq.CONTEXT

    def generate(value: Any, selected: Any, active: Any) -> Any:
        assert selected.answer_backend == "groq" and active()
        if outcome == "cancel":
            t["client"].post(base(t) + "/answers/" + queued["id"] + "/cancel")
        elif outcome == "delete":
            delete_parent(t, "note", parent)
        elif outcome == "unknown":
            raise GenerationUnavailable("Upstream unavailable")
        return {"output": output(), "input_tokens": 120, "output_tokens": 40}

    monkeypatch.setattr(answer_process, "generate", generate)
    assert answers.process_one(t["engine"], t["settings"], workspace=t["workspace"])
    final = get(t, queued["id"])
    assert (
        final["status"]
        == {"complete": "complete", "cancel": "cancelled", "delete": "stale", "unknown": "failed"}[
            outcome
        ]
    )
    if outcome == "complete":
        assert final["used_units"] == 160 and not final["usage_estimated"]
        t["settings"].answer_backend = "fake"
        assert get(t, queued["id"])["processing_location"] == "external"
    else:
        assert final["output"] is None
    if outcome == "unknown":
        assert final["used_units"] == queued["reserved_units"] and final["usage_estimated"]
    assert "synthetic-test-only" not in json.dumps(stored(t, queued["id"]), default=str)


@pytest.mark.parametrize("cancel", [False, True])
def test_groq_child_is_bounded_cancellable_and_only_receives_required_secret(
    monkeypatch: Any, cancel: bool
) -> None:
    import subprocess
    import sys
    import time

    original = subprocess.Popen
    children = []
    monkeypatch.setenv("FIELDNOTES_SESSION_SECRET", "do-not-forward-session")

    def spawn(command: Any, **kw: Any) -> Any:
        assert command[2] == "fieldnotes.providers.groq_answers"
        assert "--timeout" in command and "--model" not in command
        assert "FIELDNOTES_SESSION_SECRET" not in kw["env"]
        assert kw["env"]["FIELDNOTES_GROQ_API_KEY"] == "synthetic-test-only"
        child = original([sys.executable, "-c", "import time; time.sleep(30)"], **kw)
        children.append(child)
        return child

    monkeypatch.setattr(answer_process.subprocess, "Popen", spawn)
    with pytest.raises(GenerationUnavailable):
        answer_process.generate(
            packet(), config(), lambda: not cancel, deadline=time.monotonic() + 0.2
        )
    assert children[0].poll() is not None


def test_explicit_built_groq_backend_retains_local_catalog_and_filters_credentials(
    tmp_path: Any, monkeypatch: Any
) -> None:
    from fieldnotes import local_deployment as deployment

    monkeypatch.setattr(deployment, "DIRECTORY", tmp_path)
    (tmp_path / "credentials.json").write_text(
        json.dumps({"session_secret": "synthetic-local-key"})
    )
    monkeypatch.setenv("FIELDNOTES_LOCAL_ANSWER_BACKEND", "groq")
    monkeypatch.setenv("FIELDNOTES_GROQ_API_KEY", "must-not-inherit")
    selected = deployment.settings()
    assert selected.answer_backend == "groq" and selected.answer_models == ""
    assert selected.groq_api_key is None
    assert "FIELDNOTES_GROQ_API_KEY" not in deployment.backend_environment(selected)
