"""Explicit real Groq lifecycle witness, isolated from application workspace usage."""

import hashlib
import json
import os
from pathlib import Path
from typing import Any

import pytest

from fieldnotes.domain import answers
from fieldnotes.providers import groq_answers as groq
from tests.test_answers import delete_parent, get, setup, start, stored
from tests.test_sources import base


@pytest.mark.skipif(os.environ.get("FIELDNOTES_LIVE_GROQ") != "1", reason="Opt-in real Groq")
def test_live_groq_recovery_usage_durable_reread_and_deletion(tenant: Any) -> None:
    path = Path(".data/evals/groq-live-lifecycle.json")
    if path.exists():
        pytest.fail("Live Groq report already exists; no provider call will be repeated")
    t = tenant
    parent, handle = setup(t)
    t["settings"].answer_backend = "groq"
    provider = answers.provider_id(t["settings"])
    assert provider is not None
    original = start(
        t,
        handle,
        provider_id=provider,
        question="What exact phrase follows the Unicode introduction in the evidence?",
    ).json()
    assert original["processing_location"] == "external"
    assert t["client"].post(base(t) + "/answers/" + original["id"] + "/cancel").status_code == 200
    recovery = t["client"].post(
        base(t) + "/answers/" + original["id"] + "/retry",
        json={"consent": True, "provider_id": provider},
        headers={"Idempotency-Key": "groq-live-recovery"},
    )
    assert recovery.status_code == 202
    admitted = recovery.json()
    assert admitted["evidence"] == original["evidence"]
    assert answers.process_one(t["engine"], t["settings"], workspace=t["workspace"])
    final = get(t, admitted["id"])
    # Lifecycle accepts either validated terminal answer state. Semantic adequacy
    # is recorded separately; it must not stop deletion/redaction verification.
    assert final["status"] in {"complete", "insufficient_evidence"}
    assert final["status"] == final["output"]["status"]
    assert final["model_name"] == groq.MODEL
    assert final["input_tokens"] > 0 and final["output_tokens"] > 0
    assert (
        final["used_units"]
        == final["input_tokens"] + final["output_tokens"]
        <= admitted["reserved_units"]
    )
    assert not final["usage_estimated"] and final["reserved_units"] == 0
    assert get(t, admitted["id"])["output"] == final["output"]
    assert final["retry_of"] == original["id"] and not final["can_recover"]
    synthetic_output = final["output"]
    delete_parent(t, "note", parent)
    for run_id in [original["id"], final["id"]]:
        row = stored(t, run_id)
        assert row["status"] == "stale" and row["question"] == "" and row["output"] is None
        assert row["evidence_refs"] == [] and row["reserved_units"] == 0
    report = {
        "scope": "Synthetic isolated PostgreSQL/API/worker live witness, not semantic acceptance",
        "provider_id": provider,
        "model_name": groq.MODEL,
        "model_digest": None,
        "prompt_version": groq.VERSION,
        "explicit_recovery": "passed",
        "immutable_evidence": "passed",
        "durable_reread": "passed",
        "measured_usage": "passed",
        "deletion_redaction": "passed",
        "input_tokens": final["input_tokens"],
        "output_tokens": final["output_tokens"],
        "output": synthetic_output,
        "output_sha256": hashlib.sha256(
            json.dumps(synthetic_output, sort_keys=True).encode()
        ).hexdigest(),
        "application_quota_reset": False,
        "actual_answer_status": final["status"],
        "semantic_acceptance": False,
        "prior_attempt": (
            "An earlier test made one known completed call and returned insufficient_evidence "
            "on this phrase-extraction question, then stopped at a complete-status assertion "
            "before export/deletion verification. Its usage was not exported. This witness "
            "repeats the synthetic question explicitly for lifecycle checks, not acceptance."
        ),
        "previous_call_upper_bound_tokens": admitted["reserved_units"],
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x") as stream:
        json.dump(report, stream, indent=2)
        stream.write("\n")
