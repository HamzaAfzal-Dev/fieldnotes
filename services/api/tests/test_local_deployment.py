"""Local deployment configuration/privacy fences; built HTTP/browser checks are opt-in."""

import json
from pathlib import Path
from typing import Any

import pytest

from fieldnotes import local_deployment as deployment
from fieldnotes.retrieval.evaluation import ROOT, allows, load_suite


def test_local_configuration_is_separate_and_cannot_inherit_hosted_settings(
    tmp_path: Path, monkeypatch: Any
) -> None:
    monkeypatch.setattr(deployment, "DIRECTORY", tmp_path)
    (tmp_path / "credentials.json").write_text(
        json.dumps({"session_secret": "synthetic-local-key"})
    )
    monkeypatch.setenv("FIELDNOTES_ENVIRONMENT", "production")
    monkeypatch.setenv("FIELDNOTES_DATABASE_URL", "postgresql://remote.invalid/private")
    monkeypatch.setenv("FIELDNOTES_OIDC_CLIENT_SECRET", "must-not-be-inherited")
    monkeypatch.setenv("FIELDNOTES_ORIGIN", "https://remote.invalid")
    config = deployment.settings()
    assert config.environment == "local" and config.database_url == deployment.APP_URL
    assert config.origin == "http://localhost:5183" and config.oidc_client_secret is None
    assert config.blob_root == tmp_path / "source-blobs"
    assert config.answer_backend == "groq" and config.embedding_backend == "off"
    env = deployment.backend_environment(config)
    assert env["FIELDNOTES_OIDC_CLIENT_SECRET"] == ""
    assert env["FIELDNOTES_SESSION_SECRET"] == "synthetic-local-key"


@pytest.mark.parametrize(
    "origin,api",
    [
        ("https://remote.invalid:443", "http://127.0.0.1:8003"),
        ("http://localhost:5183", "http://remote.invalid:8003"),
        ("http://:secret@localhost:5183", "http://127.0.0.1:8003"),
        ("http://localhost:5183/private", "http://127.0.0.1:8003"),
    ],
)
def test_compiled_gateway_refuses_remote_or_credential_origins(
    origin: str, api: str, monkeypatch: Any
) -> None:
    def forbidden(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("Invalid origins must not launch processes")

    monkeypatch.setattr(deployment.subprocess, "Popen", forbidden)
    with pytest.raises(ValueError, match="loopback origins"), deployment.built_gateway(api, origin):
        pass


def test_agent_review_is_bound_to_all_fixed_cases_and_permitted_evidence() -> None:
    suite = load_suite(dataset="public")
    review = json.loads((ROOT / "evals/public/agent-review.json").read_text())
    assert review["corpus_sha256"] == suite.corpus_sha256
    assert review["cases_sha256"] == suite.cases_sha256
    assert review["independent_human_review"] is False
    assert review["baseline_adopted"] is False and review["label_changes"] == []
    rows = {row["case_id"]: row for row in review["cases"]}
    assert len(rows) == len(review["cases"]) == 50
    assert set(rows) == {case.id for case in suite.cases}
    for case in suite.cases:
        row = rows[case.id]
        assert row["gold_span_ids"] == case.expected_span_ids
        assert row["answerable"] == case.answerable
        assert row["permitted_document_ids"] == sorted(
            d.id for d in suite.documents.values() if allows(suite, case, d)
        )
        assert row["judgment"].startswith("supported") == case.answerable
        for context in row["additional_context"]:
            document = suite.documents[context["source_id"]]
            assert allows(suite, case, document)
            assert (
                0 <= context["start_char"] < context["end_char"] <= len(suite.bodies[document.id])
            )


def test_local_generation_requires_the_exact_installed_profile(
    tmp_path: Path, monkeypatch: Any
) -> None:
    from fieldnotes.providers import ollama_answers as local

    monkeypatch.setattr(deployment, "DIRECTORY", tmp_path)
    monkeypatch.setenv("FIELDNOTES_LOCAL_ANSWER_BACKEND", "local")
    monkeypatch.setattr(local, "MODEL_ROOT", tmp_path / "models")
    (tmp_path / "credentials.json").write_text(json.dumps({"session_secret": "synthetic-key"}))
    local.MODEL_ROOT.mkdir()
    assert deployment.settings().answer_backend == "fake"
    profile = local.MODEL_ROOT / "profile.json"
    profile.write_text(
        json.dumps({"model": local.MODEL, "digest": local.MODEL_DIGEST, "protocol": local.VERSION})
    )
    assert deployment.settings().answer_backend == "ollama"
    profile.write_text(json.dumps({"model": "foreign", "digest": "changed"}))
    with pytest.raises(ValueError, match="profile differs"):
        deployment.settings()


def test_evaluation_candidate_alone_does_not_enable_app_generation(
    tmp_path: Path, monkeypatch: Any
) -> None:
    from fieldnotes.providers import candidate_answers as candidate
    from fieldnotes.providers import ollama_answers as local

    monkeypatch.setattr(deployment, "DIRECTORY", tmp_path)
    monkeypatch.setenv("FIELDNOTES_LOCAL_ANSWER_BACKEND", "local")
    monkeypatch.setattr(local, "MODEL_ROOT", tmp_path / "models")
    (tmp_path / "credentials.json").write_text(json.dumps({"session_secret": "synthetic-key"}))
    local.MODEL_ROOT.mkdir()
    (local.MODEL_ROOT / "candidate-profile.json").write_text(
        json.dumps(
            {
                "model": candidate.MODEL,
                "digest": candidate.MODEL_DIGEST,
                "protocol": candidate.VERSION,
            }
        )
    )
    assert deployment.settings().answer_backend == "fake"
