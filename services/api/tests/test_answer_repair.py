"""Bounded repair/recovery uses real persistence and deterministic provider responses."""

import time
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy import update

from fieldnotes.domain import answers
from fieldnotes.persistence.schema import answer_runs, memberships, now
from fieldnotes.providers import answer_process
from fieldnotes.providers.answers import REPAIR_CODE, fake_generate, repair_prompt
from fieldnotes.providers.ollama_answers import GenerationUnavailable, raw_prompt
from tests.test_answers import delete_parent, get, process, setup, start, stored
from tests.test_sources import base

BAD = {
    "status": "complete",
    "claims": [{"text": "Rejected private prose", "evidence_ids": ["E99"]}],
    "limitations": [],
}


def recover(t: dict[str, Any], run_id: str, key: str = "recover", **changes: Any) -> Any:
    return t["client"].post(
        base(t) + "/answers/" + run_id + "/retry",
        json={"consent": True} | changes,
        headers={"Idempotency-Key": key},
    )


@pytest.mark.parametrize("second_valid", [False, True])
def test_only_one_repair_uses_identical_evidence_and_never_rejected_prose(
    tenant: dict[str, Any], second_valid: bool
) -> None:
    t = tenant
    _, handle = setup(t)
    row = start(t, handle, allow_repair=True).json()
    calls = []

    def generate(packet: Any) -> Any:
        calls.append(packet)
        if len(calls) == 1:
            return BAD
        assert packet == repair_prompt(calls[0])
        assert "Rejected private prose" not in str(packet)
        raw = stored(t, row["id"])
        assert raw["attempts"] == 2 and raw["output"] is None
        assert raw["used_units"] > 0 and raw["reserved_units"] > 0
        return fake_generate(packet) if second_valid else BAD

    assert process(t, generate)
    final = get(t, row["id"])
    assert len(calls) == final["attempts"] == 2
    assert final["repair_code"] == REPAIR_CODE and final["reserved_units"] == 0
    assert final["status"] == ("insufficient_evidence" if second_valid else "failed")
    assert final["output"] is None if not second_valid else not final["output"]["claims"]
    assert "Rejected private prose" not in str(stored(t, row["id"]))
    assert not process(t, generate)


def test_unused_repair_reservation_is_released_and_opt_in_binds_idempotency(
    tenant: dict[str, Any],
) -> None:
    t = tenant
    _, handle = setup(t)
    row = start(t, handle, allow_repair=True).json()
    assert start(t, handle, allow_repair=False).status_code == 409
    assert start(t, handle, key="bad-bool", allow_repair="true").status_code == 422
    assert process(t)
    final = get(t, row["id"])
    assert final["attempts"] == 1 and final["repair_code"] is None
    assert final["used_units"] < row["reserved_units"] / 2
    assert final["reserved_units"] == 0


@pytest.mark.parametrize("event", ["cancel", "delete", "revoke", "expire"])
def test_repair_completion_cannot_outrun_lifecycle_invalidation(
    tenant: dict[str, Any], event: str
) -> None:
    t = tenant
    parent, handle = setup(t)
    row = start(t, handle, allow_repair=True).json()
    calls = 0

    def generate(packet: Any) -> Any:
        nonlocal calls
        calls += 1
        if calls == 1:
            return BAD
        if event == "cancel":
            assert (
                t["client"].post(base(t) + "/answers/" + row["id"] + "/cancel").status_code == 200
            )
        elif event == "delete":
            delete_parent(t, "note", parent)
        else:
            with t["admin"].begin() as conn:
                if event == "revoke":
                    conn.execute(
                        update(memberships)
                        .where(memberships.c.workspace_id == t["workspace"])
                        .values(status="revoked")
                    )
                else:
                    conn.execute(
                        update(answer_runs)
                        .where(answer_runs.c.id == row["id"])
                        .values(lease_until=now() - timedelta(seconds=1))
                    )
        return fake_generate(packet)

    assert process(t, generate)
    raw = stored(t, row["id"])
    assert calls == 2 and raw["output"] is None and raw["reserved_units"] == 0
    assert (
        raw["status"]
        == {"cancel": "cancelled", "delete": "stale", "revoke": "stale", "expire": "failed"}[event]
    )
    if event in {"delete", "revoke"}:
        assert raw["question"] == "" and raw["evidence_refs"] == []


@pytest.mark.parametrize("outcome", ["success", "invalid", "outage", "bad_usage", "cancel"])
def test_real_token_accounting_sums_attempts_or_charges_only_remaining_unknown_work(
    tenant: dict[str, Any], monkeypatch: pytest.MonkeyPatch, outcome: str
) -> None:
    t = tenant
    _, handle = setup(t)
    t["settings"].answer_backend = "ollama"
    row = start(t, handle, allow_repair=True, provider_id=answers.provider_id(t["settings"])).json()
    calls = []

    def generate(packet: Any, config: Any, active: Any, **kwargs: Any) -> Any:
        calls.append(packet)
        if len(calls) == 1:
            return {"output": BAD, "input_tokens": 100, "output_tokens": 20}
        assert kwargs["deadline"] <= time.monotonic() + config.answer_timeout_seconds
        assert active()
        intermediate = stored(t, row["id"])
        assert intermediate["used_units"] == 120 and intermediate["input_tokens"] == 100
        if outcome == "outage":
            raise GenerationUnavailable()
        if outcome == "cancel":
            t["client"].post(base(t) + "/answers/" + row["id"] + "/cancel")
        return {
            "output": BAD
            if outcome == "invalid"
            else {
                "status": "complete",
                "claims": [
                    {
                        "text": packet["evidence"][0]["text"],
                        "evidence_ids": ["E1"],
                        "exact_quote": packet["evidence"][0]["text"],
                    }
                ],
                "limitations": [],
            },
            "input_tokens": True if outcome == "bad_usage" else 110,
            "output_tokens": 30,
        }

    monkeypatch.setattr(answer_process, "generate", generate)
    assert answers.process_one(t["engine"], t["settings"], workspace=t["workspace"])
    final = get(t, row["id"])
    assert len(calls) == 2 and final["reserved_units"] == 0
    if outcome in {"success", "invalid"}:
        assert (
            final["used_units"] == 260
            and final["input_tokens"] == 210
            and final["output_tokens"] == 50
        )
        assert not final["usage_estimated"]
    else:
        expected = 120 + answers.call_reservation(calls[1], t["settings"])
        assert final["used_units"] == expected and final["usage_estimated"]
    if outcome != "success":
        assert final["output"] is None


@pytest.mark.parametrize("failure", ["outage", "usage", "deadline", "cancel"])
def test_no_repair_after_ambiguous_failure_deadline_or_invalidation(
    tenant: dict[str, Any], monkeypatch: pytest.MonkeyPatch, failure: str
) -> None:
    t = tenant
    _, handle = setup(t)
    t["settings"].answer_backend = "ollama"
    row = start(t, handle, allow_repair=True, provider_id=answers.provider_id(t["settings"])).json()
    calls = 0

    def generate(packet: Any, config: Any, active: Any, **kwargs: Any) -> Any:
        nonlocal calls
        calls += 1
        if failure == "outage":
            raise GenerationUnavailable()
        if failure == "cancel":
            t["client"].post(base(t) + "/answers/" + row["id"] + "/cancel")
        if failure == "deadline":
            monkeypatch.setattr(answers.time, "monotonic", lambda: 1e20)
        return {
            "output": BAD,
            "input_tokens": True if failure == "usage" else 100,
            "output_tokens": 20,
        }

    monkeypatch.setattr(answer_process, "generate", generate)
    assert answers.process_one(t["engine"], t["settings"], workspace=t["workspace"])
    assert calls == 1 and stored(t, row["id"])["output"] is None


def test_recovery_uses_pinned_old_versions_and_replays_without_reranking(
    tenant: dict[str, Any],
) -> None:
    t = tenant
    parent, handle = setup(t)
    original = start(t, handle).json()
    t["client"].post(base(t) + "/answers/" + original["id"] + "/cancel")
    changed = t["client"].put(
        base(t) + "/notes/" + parent["id"],
        json={"title": "Changed", "markdown_body": "Different revision."},
        headers={"If-Match": '"' + parent["revision_id"] + '"'},
    )
    assert changed.status_code == 200
    response = recover(t, original["id"])
    assert response.status_code == 202, response.text
    child = response.json()
    assert child["retry_of"] == original["id"] and child["id"] != original["id"]
    assert child["evidence"][0]["revision_id"] == parent["revision_id"]
    assert not child["evidence"][0]["is_current"]
    assert recover(t, original["id"]).json() == child
    assert (
        recover(t, original["id"], key="other").json()["error"]["code"] == "answer_recovery_exists"
    )
    assert not get(t, original["id"])["can_recover"]
    assert process(t)
    assert recover(t, child["id"], key="chain").status_code == 409
    delete_parent(t, "note", changed.json())
    assert recover(t, original["id"]).json()["status"] == "stale"
    assert stored(t, child["id"])["question"] == ""


def test_recovery_denies_foreign_stale_active_unconsented_and_changed_provider(
    tenant: dict[str, Any],
) -> None:
    t = tenant
    parent, handle = setup(t)
    row = start(t, handle).json()
    assert recover(t, row["id"]).status_code == 409
    t["client"].post(base(t) + "/answers/" + row["id"] + "/cancel")
    assert recover(t, row["id"], consent=False).status_code == 422
    assert recover(t, row["id"], provider_id="changed").status_code == 409
    assert recover(t, row["id"], key=" ").status_code == 400
    assert (
        t["client"]
        .post(
            f"/api/v1/workspaces/{t['other']}/answers/{row['id']}/retry",
            json={"consent": True},
            headers={"Idempotency-Key": "foreign"},
        )
        .status_code
        == 404
    )
    delete_parent(t, "note", parent)
    assert recover(t, row["id"]).status_code == 409


def test_competing_recovery_creates_only_one_new_reservation(tenant: dict[str, Any]) -> None:
    t = tenant
    _, handle = setup(t)
    original = start(t, handle).json()
    t["client"].post(base(t) + "/answers/" + original["id"] + "/cancel")
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda key: recover(t, original["id"], key), ["one", "two"]))
    assert sorted(response.status_code for response in responses) == [202, 409]
    assert t["client"].get(base(t) + "/answers").json()["daily_requests"] == 2


def test_repair_prompt_is_static_and_does_not_include_rejected_model_instructions() -> None:
    packet = {"question": "Question", "evidence": []}
    repaired = repair_prompt(packet)
    assert repaired["repair"] == REPAIR_CODE and repaired["evidence"] == packet["evidence"]
    assert "prior response failed output validation" in raw_prompt(repaired)


@pytest.mark.parametrize("event", ["outage", "delete", "revoke", "cancel"])
def test_first_attempt_unknown_usage_releases_the_unattempted_repair_budget(
    tenant: dict[str, Any], monkeypatch: pytest.MonkeyPatch, event: str
) -> None:
    t = tenant
    parent, handle = setup(t)
    t["settings"].answer_backend = "ollama"
    row = start(t, handle, allow_repair=True, provider_id=answers.provider_id(t["settings"])).json()
    unused = stored(t, row["id"])["repair_reserve"]
    assert unused > 0

    def generate(*args: Any, **kwargs: Any) -> Any:
        if event == "delete":
            delete_parent(t, "note", parent)
        elif event == "revoke":
            with t["admin"].begin() as conn:
                conn.execute(
                    update(memberships)
                    .where(memberships.c.workspace_id == t["workspace"])
                    .values(status="revoked")
                )
        elif event == "cancel":
            t["client"].post(base(t) + "/answers/" + row["id"] + "/cancel")
        raise GenerationUnavailable()

    monkeypatch.setattr(answer_process, "generate", generate)
    assert answers.process_one(t["engine"], t["settings"], workspace=t["workspace"])
    final = stored(t, row["id"])
    assert final["used_units"] == row["reserved_units"] - unused
    assert final["reserved_units"] == final["repair_reserve"] == 0
    assert final["attempts"] == 1 and final["output"] is None


def test_changed_prompt_metadata_cannot_spend_beyond_admitted_reservation(
    tenant: dict[str, Any],
) -> None:
    from fieldnotes.persistence.schema import sources

    t = tenant
    parent, handle = setup(t, "source")
    row = start(t, handle, allow_repair=True).json()
    with t["admin"].begin() as conn:
        conn.execute(
            update(sources)
            .where(sources.c.id == parent["id"])
            .values(title="Longer source title " * 5)
        )
    assert process(t, lambda packet: pytest.fail("Over-budget prompt must not reach provider"))
    final = get(t, row["id"])
    assert final["error_code"] == "answer_context_changed" and final["used_units"] == 0
    assert final["attempts"] == 0 and final["output"] is None
