"""Explicit opt-in: real local repair with controlled first-response corruption."""

import hashlib
import json
import os
import time
from pathlib import Path
from typing import Any

import pytest

from fieldnotes.domain import answers
from fieldnotes.providers import answer_process
from fieldnotes.providers import ollama_answers as local
from fieldnotes.retrieval.indexing import index_one
from tests.test_answers import delete_parent, get, start, stored
from tests.test_search import new_note
from tests.test_sources import base


@pytest.mark.skipif(
    os.environ.get("FIELDNOTES_LIVE_REPAIR") != "1", reason="Opt-in real local model"
)
def test_real_local_repair_with_controlled_invalid_first_response(
    tenant: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    t = tenant
    body = (
        "The Cedar trial retains its logs for seven days. "
        "After seven days the trial logs are removed."
    )
    parent = new_note(t, "Synthetic repair trial", body)
    assert index_one(t["engine"], "note", t["workspace"])
    hits = t["client"].post(base(t) + "/search", json={"query": "Cedar"}).json()["items"]
    handle = {key: hits[0][key] for key in ["target_type", "evidence_id"]}
    t["settings"].answer_backend = "ollama"
    accepted = start(
        t,
        handle,
        question="How many days does the Cedar trial retain its logs?",
        allow_repair=True,
        provider_id=answers.provider_id(t["settings"]),
    )
    assert accepted.status_code == 202
    row = accepted.json()
    actual = answer_process.generate
    calls = []

    def generate(*args: Any, **kwargs: Any) -> Any:
        result = actual(*args, **kwargs)
        calls.append(
            {"input_tokens": result["input_tokens"], "output_tokens": result["output_tokens"]}
        )
        if len(calls) == 1:
            return result | {
                "output": {
                    "status": "complete",
                    "claims": [{"text": "Controlled invalid citation", "evidence_ids": ["E99"]}],
                    "limitations": [],
                }
            }
        return result

    monkeypatch.setattr(answer_process, "generate", generate)
    before = time.monotonic()
    assert answers.process_one(t["engine"], t["settings"], workspace=t["workspace"])
    final = get(t, row["id"])
    assert len(calls) == final["attempts"] == 2
    assert final["status"] == "complete" and not final["usage_estimated"]
    assert final["used_units"] == sum(c["input_tokens"] + c["output_tokens"] for c in calls)
    assert final["used_units"] <= row["reserved_units"] and final["reserved_units"] == 0
    assert final["evidence"][0]["revision_id"] == parent["revision_id"]
    elapsed = round(time.monotonic() - before, 2)
    delete_parent(t, "note", parent)
    raw = stored(t, row["id"])
    assert raw["status"] == "stale" and raw["question"] == "" and raw["output"] is None
    assert not raw["evidence_refs"] and raw["repair_reserve"] == 0
    report = {
        "schema_version": "fieldnotes.local-repair-smoke.v1",
        "model": local.MODEL,
        "model_digest": local.MODEL_DIGEST,
        "runtime": local.RUNTIME_VERSION,
        "fixture_sha256": hashlib.sha256(body.encode()).hexdigest(),
        "provider_attempts": len(calls),
        "calls": calls,
        "status_before_deletion": final["status"],
        "used_tokens": final["used_units"],
        "reserved_tokens_at_admission": row["reserved_units"],
        "seconds": elapsed,
        "deletion_erasure": "passed",
        "evidence_pin": "passed",
        "citation_and_quote_validation": "passed",
        "support_state": final["support_state"],
        "limitations": (
            "Two actual local inference calls through the durable worker and PostgreSQL. "
            "The harness replaced the first completed real response with a controlled invalid "
            "citation to exercise repair. Not a naturally observed model failure or semantic "
            "support benchmark. No prompts, outputs or private session data retained."
        ),
    }
    output = Path(
        os.environ.get("FIELDNOTES_REPAIR_OBSERVATION", ".data/evals/local-repair-smoke.json")
    )
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2) + "\n")
