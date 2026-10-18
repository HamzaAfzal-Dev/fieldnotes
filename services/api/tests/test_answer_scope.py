"""Scoped answer admission over real current indexes and deletion boundaries."""

from typing import Any

import pytest
from sqlalchemy import delete, insert, update

from fieldnotes.api import answers as api_answers
from fieldnotes.domain import answers
from fieldnotes.persistence.schema import memberships, sessions, uid
from fieldnotes.retrieval.indexing import index_one
from tests.test_answers import delete_parent, get, process, setup, stored
from tests.test_search import new_note
from tests.test_sources import base, run, upload


def start(t: dict[str, Any], scope: dict[str, Any], key: str = "scoped", **changes: Any) -> Any:
    return t["client"].post(
        base(t) + "/answers",
        json={"question": "lease", "scope": scope, "consent": True} | changes,
        headers={"Idempotency-Key": key},
    )


def test_selected_sources_exclude_notes_and_other_sources_and_pin_history(
    tenant: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    t = tenant
    chosen, _ = setup(t, "source")
    other = upload(t, key="other-source", data=b"lease distractor from another source").json()
    assert run(t) and index_one(t["engine"], "source", t["workspace"])
    new_note(t, "lease distractor", "lease from an authored note")
    assert index_one(t["engine"], "note", t["workspace"])
    scope = {"kind": "sources", "source_ids": [chosen["id"]]}
    accepted = start(t, scope)
    assert accepted.status_code == 202, accepted.text
    row = accepted.json()
    assert {item["target_id"] for item in row["evidence"]} == {chosen["id"]}
    assert row["retrieval"]["source_ids"] == [chosen["id"]]
    assert row["retrieval"]["effective_mode"] == "keyword"
    assert row["retrieval"]["degraded_reason"] == "semantic_disabled"
    assert process(t)
    final = get(t, row["id"])

    def forbidden(*args: Any, **kwargs: Any) -> None:
        pytest.fail("An exact retry must never rerank")

    monkeypatch.setattr(api_answers, "retrieve", forbidden)
    assert start(t, scope).json() == final
    assert start(t, {"kind": "sources", "source_ids": [other["id"]]}).status_code == 409
    delete_parent(t, "source", chosen)
    raw = stored(t, row["id"])
    assert raw["retrieval"] is None and raw["question"] == "" and raw["evidence_refs"] == []
    assert get(t, row["id"])["status"] == "stale"
    assert start(t, scope).json()["status"] == "stale"


def test_workspace_scope_includes_sources_and_notes_without_foreign_chunks(
    tenant: dict[str, Any],
) -> None:
    t = tenant
    source, _ = setup(t, "source")
    note, _ = setup(t)
    from fieldnotes.domain.notes import write_note

    with t["engine"].begin() as conn:
        write_note(conn, t["other"], t["other_user"], "lease", "lease secret", key="foreign")
    assert index_one(t["engine"], "note", t["other"])
    row = start(t, {"kind": "workspace"}).json()
    assert {item["target_id"] for item in row["evidence"]} == {source["id"], note["id"]}
    assert {item["origin"] for item in row["evidence"]} == {"authored", "imported"}
    assert process(t)
    delete_parent(t, "note", note)
    assert stored(t, row["id"])["retrieval"] is None


def test_no_matching_evidence_abstains_without_call_or_token_reservation(
    tenant: dict[str, Any],
) -> None:
    t = tenant
    setup(t)
    # Even a real configured adapter must not be invoked for the empty packet.
    t["settings"].answer_backend = "ollama"
    row = start(
        t,
        {"kind": "workspace"},
        question="xyznomatchingpassage",
        provider_id=answers.provider_id(t["settings"]),
    ).json()
    assert row["status"] == "insufficient_evidence" and row["evidence"] == []
    assert row["used_units"] == row["reserved_units"] == 0
    assert row["output"]["claims"] == []
    assert row["input_tokens"] is None and row["output_tokens"] is None
    assert not process(t)
    assert t["client"].get(base(t) + "/answers").json()["daily_requests"] == 1


@pytest.mark.parametrize(
    "scope,evidence,question",
    [
        ({"kind": "sources"}, [], "lease"),
        ({"kind": "workspace", "source_ids": ["invented"]}, [], "lease"),
        ({"kind": "sources", "source_ids": ["one", "one"]}, [], "lease"),
        ({"kind": "sources", "source_ids": ["a"] * 21}, [], "lease"),
        ({"kind": "workspace"}, [{"target_type": "note", "evidence_id": "invented"}], "lease"),
        ({"kind": "workspace"}, [], "x" * 1001),
        (None, [], "lease"),
    ],
)
def test_ambiguous_or_invalid_scope_is_rejected(
    tenant: dict[str, Any], scope: Any, evidence: Any, question: str
) -> None:
    setup(tenant)
    assert start(tenant, scope, evidence=evidence, question=question).status_code == 422


def test_missing_deleted_and_foreign_sources_fail_before_embedding(
    tenant: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    t = tenant
    chosen, _ = setup(t, "source")

    def forbidden(*args: Any, **kwargs: Any) -> None:
        pytest.fail("Inaccessible scope must be rejected before inference")

    monkeypatch.setattr("fieldnotes.api.search.get_embedder", forbidden)
    with t["admin"].begin() as conn:
        conn.execute(insert(memberships).values(workspace_id=t["other"], user_id=t["user"]))
    other = upload(t | {"workspace": t["other"]}, data=b"foreign lease").json()
    with t["admin"].begin() as conn:
        conn.execute(
            delete(memberships).where(
                memberships.c.workspace_id == t["other"], memberships.c.user_id == t["user"]
            )
        )
    for source_id in [uid(), other["id"]]:
        assert (
            start(t, {"kind": "sources", "source_ids": [chosen["id"], source_id]}).status_code
            == 404
        )
    delete_parent(t, "source", chosen)
    assert start(t, {"kind": "sources", "source_ids": [chosen["id"]]}).status_code == 404
    assert t["client"].get(base(t) + "/answers").json()["daily_requests"] == 0


@pytest.mark.parametrize("change", ["delete", "revoke", "logout"])
def test_scope_is_reauthorized_after_unlocked_retrieval(
    tenant: dict[str, Any], monkeypatch: pytest.MonkeyPatch, change: str
) -> None:
    t = tenant
    parent, _ = setup(t, "source")
    original = api_answers.retrieve

    def changed(*args: Any, **kwargs: Any) -> Any:
        ranked = original(*args, **kwargs)
        if change == "delete":
            delete_parent(t, "source", parent)
        else:
            with t["admin"].begin() as conn:
                if change == "revoke":
                    conn.execute(
                        update(memberships)
                        .where(memberships.c.workspace_id == t["workspace"])
                        .values(status="revoked")
                    )
                else:
                    conn.execute(delete(sessions).where(sessions.c.id == t["sid"]))
        return ranked

    monkeypatch.setattr(api_answers, "retrieve", changed)
    response = start(t, {"kind": "sources", "source_ids": [parent["id"]]})
    assert response.status_code == (401 if change == "logout" else 404)


def test_model_context_selects_whole_passages_and_reports_exclusions(
    tenant: dict[str, Any],
) -> None:
    t = tenant
    t["settings"].answer_backend = "ollama"
    bodies = {"lease " + str(i) + "x" * 1000 for i in range(10)}
    for body in sorted(bodies):
        new_note(t, "Synthetic context", body)
        assert index_one(t["engine"], "note", t["workspace"])
    row = start(t, {"kind": "workspace"}, provider_id=answers.provider_id(t["settings"])).json()
    assert row["status"] == "queued" and 0 < len(row["evidence"]) < 10
    assert row["retrieval"]["limited"] and row["retrieval"]["candidate_count"] == 10
    assert {item["text"] for item in row["evidence"]} <= bodies
    assert row["reserved_units"] <= 8192
    assert [item["citation_id"] for item in row["evidence"]] == [
        f"E{i + 1}" for i in range(len(row["evidence"]))
    ]


def test_scope_metadata_is_erased_atomically_on_membership_revocation(
    tenant: dict[str, Any],
) -> None:
    t = tenant
    setup(t)
    row = start(t, {"kind": "workspace"}).json()
    with t["admin"].begin() as conn:
        conn.execute(
            update(memberships)
            .where(memberships.c.workspace_id == t["workspace"])
            .values(status="revoked")
        )
    raw = stored(t, row["id"])
    assert raw["retrieval"] is None and raw["question"] == ""
    assert raw["status"] == "stale" and raw["reserved_units"] == 0


@pytest.mark.parametrize("outage", [False, True])
def test_shared_hybrid_retriever_records_profile_and_keyword_degradation(
    tenant: dict[str, Any], monkeypatch: pytest.MonkeyPatch, outage: bool
) -> None:
    from fieldnotes.config import Settings
    from fieldnotes.providers.embeddings import EmbeddingUnavailable, get_embedder
    from fieldnotes.retrieval.semantic import embed_one

    t = tenant
    parent, _ = setup(t, "source")
    provider = get_embedder(Settings(environment="test", embedding_backend="fake"))
    assert provider is not None
    assert embed_one(t["engine"], provider, "source", t["workspace"])

    def configured(_: Any) -> Any:
        if outage:
            raise EmbeddingUnavailable()
        return provider

    monkeypatch.setattr("fieldnotes.api.search.get_embedder", configured)
    row = start(t, {"kind": "sources", "source_ids": [parent["id"]]}).json()
    assert {item["target_id"] for item in row["evidence"]} == {parent["id"]}
    assert row["retrieval"]["effective_mode"] == ("keyword" if outage else "hybrid")
    assert row["retrieval"]["degraded_reason"] == (
        "embedding_unavailable" if outage else "deterministic_fake"
    )
    assert row["retrieval"]["embedding_profile_id"] == (None if outage else provider.profile_id)


def test_deleting_a_selected_source_clears_even_a_no_match_run(tenant: dict[str, Any]) -> None:
    t = tenant
    parent, _ = setup(t, "source")
    row = start(
        t, {"kind": "sources", "source_ids": [parent["id"]]}, question="nomatchingwords"
    ).json()
    assert row["status"] == "insufficient_evidence" and not row["evidence"]
    delete_parent(t, "source", parent)
    raw = stored(t, row["id"])
    assert raw["status"] == "stale" and raw["retrieval"] is None
    assert raw["question"] == "" and raw["output"] is None


def test_competing_scoped_runs_reserve_only_once(tenant: dict[str, Any]) -> None:
    from concurrent.futures import ThreadPoolExecutor

    t = tenant
    setup(t)
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(
            pool.map(lambda key: start(t, {"kind": "workspace"}, key=key), ["scope-a", "scope-b"])
        )
    assert sorted(response.status_code for response in responses) == [202, 409]
    assert t["client"].get(base(t) + "/answers").json()["daily_requests"] == 1


def test_deleting_an_unrepresented_selected_source_fences_running_publication(
    tenant: dict[str, Any],
) -> None:
    t = tenant
    chosen, _ = setup(t, "source")
    unused = upload(t, key="unused", data=b"unindexed other source").json()
    row = start(t, {"kind": "sources", "source_ids": [chosen["id"], unused["id"]]}).json()
    assert {item["target_id"] for item in row["evidence"]} == {chosen["id"]}

    def during_inference(packet: Any) -> Any:
        delete_parent(t, "source", unused)
        return {"status": "insufficient_evidence", "claims": [], "limitations": []}

    assert process(t, during_inference)
    raw = stored(t, row["id"])
    assert raw["status"] == "stale" and raw["question"] == "" and raw["output"] is None
    assert raw["retrieval"] is None and raw["evidence_refs"] == []
    assert raw["used_units"] == row["reserved_units"] and raw["reserved_units"] == 0
