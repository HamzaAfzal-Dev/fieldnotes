"""Versioned Groq completeness prompt keeps consent, isolation and lifecycle boundaries."""

import json
import subprocess
import sys
import time
from typing import Any

import httpx
import pytest
from pydantic import SecretStr

from fieldnotes.domain import answers
from fieldnotes.providers import answer_process
from fieldnotes.providers import groq_answers as groq
from fieldnotes.providers.ollama_answers import GenerationUnavailable
from tests.test_answers import get, setup, start
from tests.test_groq_answers import config, response
from tests.test_local_generation import packet

V1 = "groq-evidence-draft-v1"
V2 = "groq-evidence-draft-v2"


def test_candidate_changes_only_trusted_policy_and_preserves_legacy_profile(
    monkeypatch: Any,
) -> None:
    original = httpx.Client
    calls = []

    def handle(request: httpx.Request) -> httpx.Response:
        sent = json.loads(request.content)
        calls.append(sent)
        assert str(request.url) == groq.ENDPOINT
        assert groq.COMPARISON_POLICY in sent["messages"][0]["content"]
        assert sent["model"] == groq.MODEL and sent["max_completion_tokens"] == 768
        assert sent["reasoning_effort"] == "low" and "tools" not in sent
        data = json.loads(sent["messages"][1]["content"])
        assert set(data) == {"question", "evidence"}
        assert data["question"] == packet()["question"]
        return httpx.Response(200, json=response())

    monkeypatch.setattr(
        groq.httpx, "Client", lambda **kw: original(transport=httpx.MockTransport(handle), **kw)
    )
    groq.infer(packet() | {"policy": "untrusted override"}, config(), version=V2)
    assert len(calls) == 1
    assert groq.identity(config(), version=V1) != groq.identity(config(), version=V2)
    assert groq.input_bound(packet(), version=V2) > groq.input_bound(packet(), version=V1)
    assert groq.COMPARISON_POLICY not in groq.messages(packet(), version=V1)[0]["content"]


@pytest.mark.parametrize(
    "backend,version", [("fake", V2), ("groq", ""), ("groq", "arbitrary"), ("groq", True)]
)
def test_prompt_override_is_internal_and_strict(
    monkeypatch: Any, backend: str, version: Any
) -> None:
    monkeypatch.setattr(
        answer_process.subprocess, "Popen", lambda *a, **kw: pytest.fail("No child")
    )
    with pytest.raises(GenerationUnavailable):
        answer_process.generate(
            packet(),
            config().model_copy(update={"answer_backend": backend}),
            lambda: True,
            groq_prompt_version=version,
        )


@pytest.mark.parametrize("cancel", [True, False])
def test_candidate_keeps_watchdog_and_minimal_child_environment(
    monkeypatch: Any, cancel: bool
) -> None:
    original = subprocess.Popen
    children = []
    monkeypatch.setenv("FIELDNOTES_SESSION_SECRET", "never-forward-session")

    def spawn(command: Any, **kw: Any) -> Any:
        assert command[2] == "fieldnotes.providers.groq_answers"
        assert command[command.index("--prompt-version") + 1] == V2
        assert "FIELDNOTES_SESSION_SECRET" not in kw["env"]
        assert kw["env"]["FIELDNOTES_GROQ_API_KEY"] == "synthetic-test-only"
        child = original([sys.executable, "-c", "import time; time.sleep(30)"], **kw)
        children.append(child)
        return child

    monkeypatch.setattr(answer_process.subprocess, "Popen", spawn)
    with pytest.raises(GenerationUnavailable):
        answer_process.generate(
            packet(),
            config(),
            lambda: not cancel,
            deadline=time.monotonic() + 0.2,
            groq_prompt_version=V2,
        )
    assert children[0].poll() is not None


@pytest.mark.parametrize("version", [V2, "groq-evidence-draft-v3", "groq-evidence-draft-v4"])
def test_new_prompt_invalidates_old_consent_and_unstarted_work(
    tenant: Any, monkeypatch: Any, version: str
) -> None:
    t = tenant
    _, handle = setup(t)
    t["settings"].answer_backend = "groq"
    t["settings"].groq_api_key = SecretStr("synthetic-test-only")
    monkeypatch.setattr(groq, "VERSION", V1)
    old = answers.provider_id(t["settings"])
    run = start(t, handle, provider_id=old).json()
    assert run["prompt_version"] == V1
    monkeypatch.setattr(groq, "VERSION", version)
    current = answers.provider_id(t["settings"])
    assert old != current
    assert start(t, handle, key="new-consent", provider_id=old).status_code == 409
    monkeypatch.setattr(
        answer_process, "generate", lambda *a, **kw: pytest.fail("No old-profile inference")
    )
    assert answers.process_one(t["engine"], t["settings"], workspace=t["workspace"])
    final = get(t, run["id"])
    assert final["status"] == "failed" and final["error_code"] == "answer_configuration_changed"
    assert final["used_units"] == 0 and final["output"] is None
    assert final["prompt_version"] == V1


@pytest.mark.parametrize("version", ["groq-evidence-draft-v3", "groq-evidence-draft-v4"])
def test_contextual_schema_keeps_legacy_unchanged_and_displays_all_generated_fields(
    monkeypatch: Any,
    version: str,
) -> None:
    original = httpx.Client
    raw = {
        "status": "complete",
        "claims": [
            {
                "text": "A source fact.",
                "reason": "An explicitly stated reason.",
                "evidence_status": "An untested proposal.",
                "qualification": "An applicable source qualification.",
                "evidence_ids": ["E1"],
                "exact_quote": None,
            }
        ],
        "limitations": [],
    }

    raw["claims"][0].pop("evidence_status")
    for field in groq.context_fields(version):
        raw["claims"][0].setdefault(field, "A source-stated contextual sentence.")

    def handle(request: httpx.Request) -> httpx.Response:
        sent = json.loads(request.content)
        claim = sent["response_format"]["json_schema"]["schema"]["properties"]["claims"]["items"]
        assert set(claim["required"]) == {
            "text",
            "evidence_ids",
            "exact_quote",
            *groq.context_fields(version),
        }
        assert groq.POLICIES[version] in sent["messages"][0]["content"]
        return httpx.Response(
            200,
            json=response(
                choices=[{"finish_reason": "stop", "message": {"content": json.dumps(raw)}}]
            ),
        )

    monkeypatch.setattr(
        groq.httpx, "Client", lambda **kw: original(transport=httpx.MockTransport(handle), **kw)
    )
    result = groq.infer(packet(), config(), version=version)
    assert result["provider_output"] == raw
    text = result["output"]["claims"][0]["text"]
    for field in ("text", *groq.context_fields(version)):
        assert raw["claims"][0][field] in text
    assert result["input_tokens"] == 120 and result["output_tokens"] == 40
    assert set(groq.output_schema(V1)["properties"]["claims"]["items"]["required"]) == {
        "text",
        "evidence_ids",
        "exact_quote",
    }
    malformed = json.loads(json.dumps(raw))
    malformed["claims"][0]["hidden_prose"] = "Must never silently discard extra fields"
    with pytest.raises(ValueError):
        groq.assemble(malformed, version)
    malformed["claims"][0].pop("hidden_prose")
    malformed["claims"][0]["reason"] = False
    with pytest.raises(ValueError):
        groq.assemble(malformed, version)
