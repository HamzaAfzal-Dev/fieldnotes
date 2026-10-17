"""Real scoped persistence/evidence tests; fake vectors test routing, never model quality."""

from concurrent.futures import ThreadPoolExecutor
from threading import Event
from typing import Any

import pytest
from sqlalchemy import update

from fieldnotes.config import Settings
from fieldnotes.domain import search as retrieval
from fieldnotes.domain.notes import write_note
from fieldnotes.persistence.schema import memberships
from fieldnotes.providers.embeddings import Embedder, get_embedder, normalized
from fieldnotes.retrieval.indexing import index_one
from fieldnotes.retrieval.semantic import claim_batch, embed_one, finish_batch
from tests.test_search import find, new_note
from tests.test_source_integration import assign, labels
from tests.test_sources import base, run, upload

QUESTION = "Why does a lease reject duplicate delivery?"
WITNESS = "A lease rejects a duplicate receipt."


@pytest.fixture
def fake(monkeypatch: Any) -> Any:
    provider = get_embedder(Settings(environment="test", embedding_backend="fake"))
    assert provider is not None
    monkeypatch.setattr("fieldnotes.api.search.get_embedder", lambda _: provider)
    return provider


def indexed_parent(tenant: Any, fake: Any, monkeypatch: Any, kind: str) -> tuple[Any, str]:
    body = WITNESS + "\n\n" + "Unrelated filler material. " * 550
    if kind == "source":
        parent = upload(tenant, data=body.encode()).json()
        assert run(tenant)
    else:
        parent = new_note(tenant, "Runbook", body)
    assert index_one(tenant["engine"], kind, tenant["workspace"])
    query = normalized([1.0] + [0.0] * 383)
    weak = normalized([0.5, 0.5] + [0.0] * 382)
    while jobs := claim_batch(tenant["engine"], fake, kind, tenant["workspace"]):
        finish_batch(
            tenant["engine"],
            fake,
            kind,
            jobs,
            [weak if WITNESS in job["text"] else query for job in jobs],
        )
    monkeypatch.setattr(Embedder, "embed", lambda self, texts, **kw: [query for _ in texts])
    return parent, body


@pytest.mark.parametrize("kind", ["source", "note"])
def test_hybrid_recovers_exact_evidence_missing_from_the_vector_pool(
    tenant: Any, fake: Any, monkeypatch: Any, kind: str
) -> None:
    parent, body = indexed_parent(tenant, fake, monkeypatch, kind)
    assert find(tenant, QUESTION, mode="keyword").json()["items"] == []
    semantic = find(tenant, QUESTION, mode="semantic").json()
    assert semantic["effective_mode"] == "semantic"
    assert semantic["items"] and all(h["start_char"] > len(WITNESS) for h in semantic["items"])
    first = find(tenant, QUESTION, mode="hybrid", limit=1).json()
    assert first["effective_mode"] == "hybrid" and first["has_more"]
    hit = first["items"][0]
    assert hit["target_id"] == parent["id"] and hit["start_char"] == 0
    proof = tenant["client"].get(base(tenant) + f"/evidence/{kind}/" + hit["evidence_id"]).json()
    assert proof["text"] == body[proof["start_char"] : proof["end_char"]]
    assert WITNESS in proof["text"] and proof["is_current"]
    following = find(tenant, QUESTION, mode="hybrid", limit=1, cursor=first["next_cursor"]).json()
    assert following["effective_mode"] == "hybrid"
    assert following["items"][0]["evidence_id"] != hit["evidence_id"]
    complete = find(tenant, QUESTION, mode="hybrid").json()
    assert len(complete["items"]) == 3  # The existing per-document bound still applies.


@pytest.mark.parametrize(
    "query",
    [
        '"red blue"',
        "red OR blue",
        "red or blue",
        "red Or blue",
        "red -blue",
        "red - blue",
        "red(-blue)",
        "the and what",
        "what is a lease",
        " ".join(f"anchor{i}" for i in range(17)),
    ],
)
def test_rescue_refuses_explicit_syntax_and_out_of_bound_terms(tenant: Any, query: str) -> None:
    with tenant["engine"].begin() as conn:
        assert retrieval.relaxed_query(conn, query) is None


def test_rescue_preserves_original_words_and_unicode_without_stemming(tenant: Any) -> None:
    with tenant["engine"].begin() as conn:
        query = retrieval.relaxed_query(conn, "How do retries protect Café fields?")
    assert query == '"café" OR "fields" OR "protect" OR "retries"'


def test_existing_matches_semantic_mode_and_outage_do_not_use_rescue(
    tenant: Any, fake: Any, monkeypatch: Any
) -> None:
    new_note(tenant, "Existing match", "durable publication")
    assert index_one(tenant["engine"], "note", tenant["workspace"])
    while embed_one(tenant["engine"], fake, "note", tenant["workspace"]):
        pass

    def forbidden(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("This path must retain existing retrieval behavior")

    monkeypatch.setattr(retrieval, "relaxed_candidates", forbidden)
    assert find(tenant, "durable", mode="hybrid").json()["effective_mode"] == "hybrid"
    assert find(tenant, QUESTION, mode="semantic").json()["effective_mode"] == "semantic"
    monkeypatch.setattr("fieldnotes.api.search.get_embedder", lambda _: None)
    page = find(tenant, QUESTION, mode="hybrid").json()
    assert page["effective_mode"] == "keyword" and page["items"] == []


def test_rescue_candidates_enforce_workspace_type_source_and_label_scope(tenant: Any) -> None:
    allowed = upload(tenant, data=WITNESS.encode()).json()
    assert run(tenant) and index_one(tenant["engine"], "source", tenant["workspace"])
    denied = upload(tenant, key="second", data=(WITNESS + " Other source.").encode()).json()
    assert run(tenant) and index_one(tenant["engine"], "source", tenant["workspace"])
    own_note = new_note(tenant, "Own note", WITNESS)
    assert index_one(tenant["engine"], "note", tenant["workspace"])
    with tenant["engine"].begin() as conn:
        foreign = write_note(
            conn,
            tenant["other"],
            tenant["other_user"],
            "Foreign runbook",
            WITNESS,
            key="foreign-rescue",
        )
    assert index_one(tenant["engine"], "note", tenant["other"])
    collection, tag = labels(tenant)
    assert assign(tenant, allowed, collection, tag).status_code == 200
    defaults = {"types": ["source", "note"], "source_ids": [], "collection_ids": [], "tag_ids": []}
    for extra, expected in [
        ({}, {allowed["id"], denied["id"], own_note["id"]}),
        ({"types": ["note"]}, {own_note["id"]}),
        ({"source_ids": [allowed["id"]]}, {allowed["id"]}),
        ({"collection_ids": [collection["id"]]}, {allowed["id"]}),
        ({"tag_ids": [tag["id"]]}, {allowed["id"]}),
        ({"collection_ids": [collection["id"]], "source_ids": [denied["id"]]}, set()),
    ]:
        with tenant["engine"].begin() as conn:
            hits = retrieval.relaxed_candidates(
                conn, tenant["workspace"], QUESTION, defaults | extra
            )
        assert {hit["parent_id"] for hit in hits} == expected
        assert all(hit["parent_id"] != foreign["id"] for hit in hits)


@pytest.mark.parametrize("change", ["delete", "revise", "membership"])
def test_rescue_cannot_publish_stale_or_revoked_evidence(
    tenant: Any, fake: Any, monkeypatch: Any, change: str
) -> None:
    parent, _ = indexed_parent(tenant, fake, monkeypatch, "note")
    ready, release = Event(), Event()
    actual = retrieval.relaxed_candidates

    def paused(*args: Any, **kwargs: Any) -> Any:
        result = actual(*args, **kwargs)
        ready.set()
        assert release.wait(10)
        return result

    monkeypatch.setattr(retrieval, "relaxed_candidates", paused)
    with ThreadPoolExecutor(max_workers=1) as pool:
        searching = pool.submit(find, tenant, QUESTION, mode="hybrid")
        try:
            assert ready.wait(10)
            path = base(tenant) + "/notes/" + parent["id"]
            headers = {"If-Match": '"' + parent["revision_id"] + '"'}
            if change == "delete":
                assert tenant["client"].delete(path, headers=headers).status_code == 202
            elif change == "revise":
                response = tenant["client"].put(
                    path, headers=headers, json={"title": "Changed", "markdown_body": "New text."}
                )
                assert response.status_code == 200
            else:
                with tenant["admin"].begin() as conn:
                    conn.execute(
                        update(memberships)
                        .where(
                            memberships.c.workspace_id == tenant["workspace"],
                            memberships.c.user_id == tenant["user"],
                        )
                        .values(status="revoked")
                    )
        finally:
            release.set()
        response = searching.result(timeout=10)
    if change == "membership":
        assert response.status_code == 404
    else:
        assert response.status_code == 200 and response.json()["items"] == []


@pytest.mark.parametrize("unavailable", [False, True])
def test_no_ready_vector_or_model_failure_keeps_strict_keyword_fallback(
    tenant: Any, fake: Any, monkeypatch: Any, unavailable: bool
) -> None:
    from fieldnotes.providers.embeddings import EmbeddingUnavailable

    new_note(tenant, "Waiting", WITNESS)
    assert index_one(tenant["engine"], "note", tenant["workspace"])

    def forbidden(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("Keyword fallback must not broaden the request")

    def failed(*args: Any, **kwargs: Any) -> Any:
        raise EmbeddingUnavailable()

    monkeypatch.setattr(retrieval, "relaxed_candidates", forbidden)
    if unavailable:
        monkeypatch.setattr(Embedder, "embed", failed)
    page = find(tenant, QUESTION, mode="hybrid").json()
    assert page["effective_mode"] == "keyword" and page["items"] == []
    assert page["degraded_reason"] == (
        "embedding_unavailable" if unavailable else "semantic_index_not_ready"
    )
