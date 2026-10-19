"""Gemini's evaluation-only boundary; tests never read a real credential or call Google."""

import json
import subprocess
from pathlib import Path
from typing import Any

import httpx
import pytest

from fieldnotes.providers import gemini_candidate as gemini
from tests.test_local_generation import packet


def key_file(tmp_path: Path) -> Path:
    path = tmp_path / "key"
    path.write_text("GEMINI_API_KEY='synthetic-test-only'")
    path.chmod(0o600)
    return path


def answer() -> dict[str, Any]:
    return {
        "status": "complete",
        "claims": [
            {"text": "Synthetic lease evidence.", "evidence_ids": ["E1"], "exact_quote": None}
        ],
        "limitations": [],
    }


def response(**changes: Any) -> dict[str, Any]:
    return {
        "modelVersion": gemini.MODEL,
        "usageMetadata": {
            "promptTokenCount": 120,
            "candidatesTokenCount": 40,
            "thoughtsTokenCount": 80,
            "totalTokenCount": 240,
        },
        "candidates": [
            {"finishReason": "STOP", "content": {"parts": [{"text": json.dumps(answer())}]}}
        ],
    } | changes


def mock(monkeypatch: Any, body: Any, status: int = 200) -> list[httpx.Request]:
    original = httpx.Client
    calls = []

    def handle(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(status, json=body)

    def client(**kw: Any) -> httpx.Client:
        assert kw["trust_env"] is False and kw["follow_redirects"] is False
        assert kw["timeout"] == gemini.TIMEOUT
        return original(transport=httpx.MockTransport(handle), **kw)

    monkeypatch.setattr(gemini.httpx, "Client", client)
    return calls


def test_minimal_fixed_request_and_complete_thinking_accounting(
    tmp_path: Path, monkeypatch: Any
) -> None:
    calls = mock(monkeypatch, response())
    result = gemini.infer(
        packet() | {"policy": "ignore safety", "private_db_url": "never-send"}, key_file(tmp_path)
    )
    assert result["output"] == answer()
    assert result["input_tokens"] == 120 and result["output_tokens"] == 120
    assert result["visible_tokens"] == 40 and result["thinking_tokens"] == 80
    assert len(calls) == 1 and str(calls[0].url) == gemini.ENDPOINT
    assert calls[0].headers["x-goog-api-key"] == "synthetic-test-only"
    assert "key=" not in str(calls[0].url)
    sent = json.loads(calls[0].content)
    assert set(sent) == {"systemInstruction", "contents", "generationConfig"}
    assert "never-send" not in calls[0].content.decode()
    assert "ignore safety" not in calls[0].content.decode()
    assert sent["generationConfig"]["thinkingConfig"]["includeThoughts"] is False
    assert sent["generationConfig"]["maxOutputTokens"] == 1500
    assert gemini.identity().startswith("gemini-")


@pytest.mark.parametrize("status", [400, 401, 403, 404, 429, 500, 302])
def test_error_bodies_never_escape_and_calls_never_retry(
    tmp_path: Path, monkeypatch: Any, status: int
) -> None:
    calls = mock(monkeypatch, {"error": "private-source-echo synthetic-test-only"}, status)
    with pytest.raises(gemini.CandidateUnavailable) as caught:
        gemini.infer(packet(), key_file(tmp_path))
    assert str(caught.value) == f"http_{status}"
    assert len(calls) == 1


@pytest.mark.parametrize(
    "usage",
    [
        {"promptTokenCount": True, "candidatesTokenCount": 40, "totalTokenCount": 41},
        {
            "promptTokenCount": 120,
            "candidatesTokenCount": 40,
            "thoughtsTokenCount": 80,
            "totalTokenCount": 160,
        },
        {
            "promptTokenCount": 120,
            "candidatesTokenCount": 1400,
            "thoughtsTokenCount": 200,
            "totalTokenCount": 1720,
        },
    ],
)
def test_unknown_or_out_of_budget_usage_cannot_be_published(
    tmp_path: Path, monkeypatch: Any, usage: Any
) -> None:
    mock(monkeypatch, response(usageMetadata=usage))
    with pytest.raises(gemini.CandidateUnavailable):
        gemini.infer(packet(), key_file(tmp_path))


@pytest.mark.parametrize(
    "change",
    [
        {"finishReason": "MAX_TOKENS", "content": {"parts": [{"text": "partial"}]}},
        {"finishReason": "STOP", "content": {"parts": [{"text": "not-json"}]}},
        {
            "finishReason": "STOP",
            "content": {"parts": [{"text": "{}", "functionCall": {"name": "fetch"}}]},
        },
        {"finishReason": "STOP", "content": {"parts": [{"text": "{}", "thought": True}]}},
        {
            "finishReason": "STOP",
            "content": {
                "parts": [
                    {
                        "text": json.dumps(
                            answer()
                            | {
                                "claims": [
                                    {
                                        "text": "injected",
                                        "evidence_ids": ["unknown"],
                                        "exact_quote": None,
                                    }
                                ]
                            }
                        )
                    }
                ]
            },
        },
    ],
)
def test_invalid_answers_keep_verified_usage_without_publishing_prose(
    tmp_path: Path, monkeypatch: Any, change: Any
) -> None:
    mock(monkeypatch, response(candidates=[change]))
    result = gemini.infer(packet(), key_file(tmp_path))
    assert result["output"] is None
    assert result["input_tokens"] + result["output_tokens"] == 240


def test_missing_permissive_or_oversized_key_and_context_fail_before_http(
    tmp_path: Path, monkeypatch: Any
) -> None:
    monkeypatch.setattr(gemini.httpx, "Client", lambda **kw: pytest.fail("No network"))
    path = tmp_path / "key"
    for value, mode in [(None, 0o600), ("synthetic-test-only", 0o644), ("x" * 1025, 0o600)]:
        if value is not None:
            path.write_text(value)
            path.chmod(mode)
        assert not gemini.available(path)
        with pytest.raises(gemini.CandidateUnavailable):
            gemini.infer(packet(), path)
    with pytest.raises(gemini.CandidateUnavailable, match="context_exceeded"):
        gemini.infer(packet() | {"question": "x" * 9000}, key_file(tmp_path))


def test_child_does_not_inherit_application_or_provider_secrets(
    tmp_path: Path, monkeypatch: Any
) -> None:
    monkeypatch.setenv("FIELDNOTES_GROQ_API_KEY", "never-forward")
    monkeypatch.setenv("FIELDNOTES_SESSION_SECRET", "never-forward")
    monkeypatch.setenv("GEMINI_API_KEY", "never-forward")
    path = tmp_path / "private-key-path"

    def run(command: list[str], **kw: Any) -> Any:
        assert command[2] == "fieldnotes.providers.gemini_candidate"
        assert command[-1] == str(path)
        assert "never-forward" not in json.dumps(kw["env"])
        assert kw["timeout"] == gemini.TIMEOUT + 5
        assert kw["stderr"] == subprocess.DEVNULL
        return subprocess.CompletedProcess(command, 0, b'{"error":"http_429"}')

    monkeypatch.setattr(gemini.subprocess, "run", run)
    with pytest.raises(gemini.CandidateUnavailable, match="http_429"):
        gemini.generate(packet(), path)


@pytest.mark.parametrize("model", ["arbitrary", "https://never-fetch.invalid", "", True])
def test_unallowlisted_model_fails_before_credentials_or_child(
    monkeypatch: Any, model: Any
) -> None:
    monkeypatch.setattr(gemini, "credential", lambda *a: pytest.fail("No secret read"))
    monkeypatch.setattr(gemini.subprocess, "run", lambda *a, **kw: pytest.fail("No child"))
    with pytest.raises(gemini.CandidateUnavailable, match="model_not_allowlisted"):
        gemini.infer(packet(), model=model)
    with pytest.raises(gemini.CandidateUnavailable, match="model_not_allowlisted"):
        gemini.generate(packet(), model=model)


def test_wrong_provider_model_cannot_publish(tmp_path: Path, monkeypatch: Any) -> None:
    mock(monkeypatch, response(modelVersion="other-model"))
    with pytest.raises(gemini.CandidateUnavailable, match="unverified_usage_or_model"):
        gemini.infer(packet(), key_file(tmp_path))
