"""Opt-in real model through isolated PostgreSQL/API/worker lifecycle boundaries."""

import hashlib
import json
import os
from pathlib import Path
from typing import Any

import pytest

from fieldnotes.domain import answers
from fieldnotes.providers import ollama_answers as local
from fieldnotes.retrieval.indexing import index_one
from tests.test_answers import delete_parent, get, start, stored
from tests.test_search import new_note
from tests.test_sources import base


@pytest.mark.skipif(
    os.environ.get("FIELDNOTES_LIVE_GROUNDING") != "1", reason="Opt-in real local model"
)
def test_real_prompt_lifecycle_and_formal_answer_states(
    tenant: dict[str, Any],
) -> None:
    t = tenant
    # The fixture supplies a unique isolated test workspace, never the built app's quota.
    bodies = [
        "The Meridian trial retains event logs for nine days after collection. "
        "Its adopted worker lease is thirty seconds. Storage cost is not reported.",
        "I propose a fifty-second Meridian worker lease. This is an untested authored "
        "proposal, not the adopted contract. No measured failure rate is reported.",
    ]
    parents = [new_note(t, f"Synthetic Meridian {i}", body) for i, body in enumerate(bodies)]
    for _ in parents:
        assert index_one(t["engine"], "note", t["workspace"])
    hits = t["client"].post(base(t) + "/search", json={"query": "Meridian"}).json()["items"]
    handles = [
        {key: hit[key] for key in ["target_type", "evidence_id"]}
        for parent in parents
        for hit in hits
        if hit["target_id"] == parent["id"]
    ]
    assert len(handles) == 2
    t["settings"].answer_backend = "ollama"
    provider = answers.provider_id(t["settings"])
    observations = []
    quality_failures = []
    run_ids = []
    cases = [
        ("clock", "At what event does the nine-day Meridian retention clock start?", "complete"),
        (
            "comparison",
            "How does the adopted Meridian lease compare with the authored proposal?",
            "complete",
        ),
        ("negative", "How many credits does Meridian log storage cost?", "insufficient_evidence"),
    ]
    for kind, question, expected in cases:
        admitted = start(
            t,
            handles[0],
            key=kind,
            question=question,
            evidence=handles,
            provider_id=provider,
            allow_repair=False,
        )
        assert admitted.status_code == 202
        original = admitted.json()
        run_ids.append(original["id"])
        row = original
        if kind == "comparison":
            assert (
                t["client"].post(base(t) + "/answers/" + row["id"] + "/cancel").status_code == 200
            )
            assert get(t, row["id"])["status"] == "cancelled"
            recovered = t["client"].post(
                base(t) + "/answers/" + row["id"] + "/retry",
                json={"consent": True, "provider_id": provider},
                headers={"Idempotency-Key": "live-comparison-recovery"},
            )
            assert recovered.status_code == 202
            row = recovered.json()
            run_ids.append(row["id"])
            assert row["evidence"] == original["evidence"]
            assert row["retry_of"] == original["id"]
        assert answers.process_one(t["engine"], t["settings"], workspace=t["workspace"])
        final = get(t, row["id"])
        assert final["status"] == final["output"]["status"]
        assert final["status"] in {"complete", "insufficient_evidence"}
        if final["status"] != expected:
            quality_failures.append(kind)
        assert final["provider"] == provider and final["prompt_version"] == local.VERSION
        assert final["evidence"] == row["evidence"]
        assert {e["revision_id"] for e in final["evidence"]} == {p["revision_id"] for p in parents}
        assert final["input_tokens"] > 0 and final["output_tokens"] > 0
        assert final["used_units"] == final["input_tokens"] + final["output_tokens"]
        assert 0 < final["used_units"] <= row["reserved_units"] <= local.CONTEXT
        assert final["reserved_units"] == 0 and not final["usage_estimated"]
        assert final["attempts"] == 1 and final["support_state"] == "not_evaluated"
        if kind == "comparison":
            assert set().union(*(set(c["evidence_ids"]) for c in final["output"]["claims"])) == {
                "E1",
                "E2",
            }
        if final["status"] == "insufficient_evidence":
            assert final["output"]["claims"] == []
        assert get(t, row["id"])["output"] == final["output"]
        observations.append(
            {
                "case": kind,
                "status": final["status"],
                "expected_status": expected,
                "attempts": final["attempts"],
                "input_tokens": final["input_tokens"],
                "output_tokens": final["output_tokens"],
                "used_tokens": final["used_units"],
                "admitted_reserve": row["reserved_units"],
                "output_sha256": hashlib.sha256(
                    json.dumps(final["output"], sort_keys=True).encode()
                ).hexdigest(),
            }
        )
    for parent in parents:
        delete_parent(t, "note", parent)
    for run_id in run_ids:
        raw = stored(t, run_id)
        assert raw["status"] == "stale" and raw["question"] == "" and raw["output"] is None
        assert raw["evidence_refs"] == [] and raw["reserved_units"] == 0
    report = {
        "schema_version": "fieldnotes.local-grounding-lifecycle.v1",
        "model": local.MODEL,
        "model_digest": local.MODEL_DIGEST,
        "runtime": local.RUNTIME_VERSION,
        "prompt_version": local.VERSION,
        "fixture_sha256": [hashlib.sha256(b.encode()).hexdigest() for b in bodies],
        "cases": observations,
        "provider_calls": 3,
        "explicit_recovery": "passed",
        "evidence_pins": "passed",
        "measured_usage": "passed",
        "deletion_erasure": "passed",
        "support_state": "not_evaluated",
        "formal_status_gate_pass": not quality_failures,
        "formal_status_failures": quality_failures,
        "limitations": "Isolated synthetic API/PostgreSQL/worker lifecycle witness with real local "
        "inference, not semantic adjudication, fresh holdout, independent human review or "
        "private-beta approval. No application workspace quota reset or private content used.",
    }
    target = Path(".data/evals/local-grounding-smoke.json")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(report, indent=2) + "\n")
    assert not quality_failures, (
        "Local model failed expected formal answer states; lifecycle witness retained."
    )
