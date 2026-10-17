"""Real PostgreSQL vector/job boundaries; fakes exercise transport, never semantic quality."""

from dataclasses import replace
from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy import func, select, update
from sqlalchemy.exc import DBAPIError

from fieldnotes.config import Settings
from fieldnotes.persistence.schema import (
    memberships,
    note_embeddings,
    now,
    source_embeddings,
)
from fieldnotes.providers.embeddings import EmbeddingUnavailable, get_embedder, normalized
from fieldnotes.retrieval.indexing import index_one
from fieldnotes.retrieval.semantic import claim_batch, embed_one, finish_batch, vector_candidates
from tests.test_search import find, new_note
from tests.test_sources import base, remove, run, upload


@pytest.fixture
def fake(monkeypatch: Any) -> Any:
    provider = get_embedder(Settings(environment="test", embedding_backend="fake"))
    assert provider
    monkeypatch.setattr("fieldnotes.api.search.get_embedder", lambda _: provider)
    return provider


def test_disabled_and_failed_model_keep_keyword_search(
    tenant: dict[str, Any], monkeypatch: Any
) -> None:
    new_note(tenant, "Local result", "durable lexical fallback")
    assert index_one(tenant["engine"], "note", tenant["workspace"])
    page = find(tenant, "durable", mode="hybrid").json()
    assert page["effective_mode"] == "keyword" and page["degraded_reason"] == "semantic_disabled"
    assert len(page["items"]) == 1

    def unavailable(_: Any) -> Any:
        raise EmbeddingUnavailable()

    monkeypatch.setattr("fieldnotes.api.search.get_embedder", unavailable)
    page = find(tenant, "durable", mode="semantic").json()
    assert (
        page["effective_mode"] == "keyword" and page["degraded_reason"] == "embedding_unavailable"
    )
    assert len(page["items"]) == 1


def test_batch_resume_complete_generation_profile_isolation_and_evidence(
    tenant: dict[str, Any],
    fake: Any,
) -> None:
    body = ("The durable lease protects publication. " * 150) + "\n\nFinal immutable evidence."
    note = new_note(tenant, "Batching", body)
    assert index_one(tenant["engine"], "note", tenant["workspace"])
    jobs = claim_batch(tenant["engine"], fake, "note", tenant["workspace"])
    assert len(jobs) > 1
    finish_batch(tenant["engine"], fake, "note", jobs[:1], fake.embed([jobs[0]["text"]]))
    page = find(tenant, "durable", mode="hybrid").json()
    assert page["effective_mode"] == "keyword" and page["pending_embeddings"] == len(jobs) - 1
    finish_batch(
        tenant["engine"], fake, "note", jobs[1:], fake.embed([j["text"] for j in jobs[1:]])
    )
    assert not embed_one(tenant["engine"], fake, "note", tenant["workspace"])
    page = find(tenant, "Unrelated paraphrase transport", mode="hybrid").json()
    assert page["effective_mode"] == "hybrid" and page["semantic_is_fake"]
    assert page["embedding_profile_id"] == fake.profile_id and page["pending_embeddings"] == 0
    hit = page["items"][0]
    assert hit["target_id"] == note["id"]
    proof = tenant["client"].get(base(tenant) + "/evidence/note/" + hit["evidence_id"]).json()
    assert proof["text"] == body[proof["start_char"] : proof["end_char"]]
    other = replace(fake, descriptor=fake.descriptor | {"model": "different-space"})
    with tenant["engine"].connect() as conn:
        assert (
            vector_candidates(
                conn,
                tenant["workspace"],
                {"types": ["note"], "source_ids": [], "tag_ids": [], "collection_ids": []},
                "note",
                other.profile_id,
                fake.embed(["durable"], query=True)[0],
            )
            == []
        )
    with pytest.raises(DBAPIError), tenant["engine"].begin() as conn:
        conn.execute(
            update(note_embeddings)
            .where(note_embeddings.c.workspace_id == tenant["workspace"])
            .values(vector=normalized([1.0] * 384))
        )


def test_expired_lease_duplicate_delivery_and_crash_reclaim(
    tenant: dict[str, Any], fake: Any
) -> None:
    new_note(tenant, "Lease", "One immutable job")
    assert index_one(tenant["engine"], "note", tenant["workspace"])
    old = claim_batch(tenant["engine"], fake, "note", tenant["workspace"])
    assert len(old) == 1
    assert claim_batch(tenant["engine"], fake, "note", tenant["workspace"]) == []
    with tenant["admin"].begin() as conn:
        conn.execute(
            update(note_embeddings)
            .where(note_embeddings.c.workspace_id == tenant["workspace"])
            .values(lease_until=now() - timedelta(seconds=1))
        )
    new = claim_batch(tenant["engine"], fake, "note", tenant["workspace"])
    assert new[0]["lease_token"] != old[0]["lease_token"]
    finish_batch(tenant["engine"], fake, "note", old, fake.embed(["stale"]))
    with tenant["engine"].connect() as conn:
        assert (
            conn.scalar(
                select(note_embeddings.c.vector).where(
                    note_embeddings.c.workspace_id == tenant["workspace"]
                )
            )
            is None
        )
    finish_batch(tenant["engine"], fake, "note", new, fake.embed([new[0]["text"]]))
    finish_batch(tenant["engine"], fake, "note", old, fake.embed(["stale"]))
    assert find(tenant, "job", mode="semantic").json()["effective_mode"] == "semantic"


def test_query_scope_filters_and_membership_before_inference(
    tenant: dict[str, Any], fake: Any, monkeypatch: Any
) -> None:
    from fieldnotes.domain.notes import write_note

    with tenant["engine"].begin() as conn:
        other = write_note(
            conn,
            tenant["other"],
            tenant["other_user"],
            "Hidden title",
            "Forbidden other workspace",
            key="other-note",
        )
    own = new_note(tenant, "Own", "Own workspace")
    for workspace in [tenant["workspace"], tenant["other"]]:
        assert index_one(tenant["engine"], "note", workspace)
        assert embed_one(tenant["engine"], fake, "note", workspace)
    page = find(tenant, "anything", mode="semantic").json()
    assert [h["target_id"] for h in page["items"]] == [own["id"]]
    with tenant["engine"].connect() as conn:
        raw = vector_candidates(
            conn,
            tenant["workspace"],
            {"types": ["source", "note"], "source_ids": [], "collection_ids": [], "tag_ids": []},
            "note",
            fake.profile_id,
            fake.embed(["anything"])[0],
        )
    assert len(raw) == 1 and raw[0]["parent_id"] != other["id"]
    # An existing label in this workspace must constrain the vector branch too.
    collection = (
        tenant["client"].post(base(tenant) + "/collections", json={"name": "Unassigned"}).json()
    )
    assert (
        find(
            tenant, "anything", mode="hybrid", filters={"collection_ids": [collection["id"]]}
        ).json()["items"]
        == []
    )
    assert (
        find(tenant, "anything", mode="semantic", filters={"types": ["source"]}).json()["items"]
        == []
    )

    def forbidden(_: Any) -> Any:
        raise AssertionError("Unauthorized inference")

    monkeypatch.setattr("fieldnotes.api.search.get_embedder", forbidden)
    assert find(tenant, "x", mode="hybrid", filters={"source_ids": ["missing"]}).status_code == 404
    with tenant["admin"].begin() as conn:
        conn.execute(
            update(memberships)
            .where(memberships.c.workspace_id == tenant["workspace"])
            .values(status="revoked")
        )
    assert find(tenant, "anything", mode="semantic").status_code == 404


@pytest.mark.parametrize("action", ["delete", "revise", "revoke"])
def test_pending_note_work_cannot_publish_after_lifecycle_change(
    tenant: dict[str, Any], fake: Any, action: str
) -> None:
    from fieldnotes.domain.deletions import cleanup_one

    note = new_note(tenant, "Version", "Old immutable authored evidence")
    assert index_one(tenant["engine"], "note", tenant["workspace"])
    jobs = claim_batch(tenant["engine"], fake, "note", tenant["workspace"])
    client, url = tenant["client"], base(tenant) + "/notes/" + note["id"]
    if action == "delete":
        assert (
            client.delete(url, headers={"If-Match": '"' + note["revision_id"] + '"'}).status_code
            == 202
        )
        assert cleanup_one(tenant["engine"], tenant["workspace"])
    elif action == "revise":
        assert (
            client.put(
                url,
                json={"title": "Version", "markdown_body": "New authored evidence"},
                headers={"If-Match": '"' + note["revision_id"] + '"'},
            ).status_code
            == 200
        )
    else:
        with tenant["admin"].begin() as conn:
            conn.execute(
                update(memberships)
                .where(memberships.c.workspace_id == tenant["workspace"])
                .values(status="revoked")
            )
    finish_batch(tenant["engine"], fake, "note", jobs, fake.embed([j["text"] for j in jobs]))
    with tenant["engine"].connect() as conn:
        assert (
            conn.scalar(
                select(func.count())
                .select_from(note_embeddings)
                .where(
                    note_embeddings.c.workspace_id == tenant["workspace"],
                    note_embeddings.c.vector.is_not(None),
                )
            )
            == 0
        )


def test_source_vectors_erased_and_cursor_rechecks_deletion(
    tenant: dict[str, Any], fake: Any
) -> None:
    sources = []
    for i in range(3):
        source = upload(tenant, key=str(i), data=f"Durable source evidence {i}.".encode()).json()
        assert run(tenant) and index_one(tenant["engine"], "source", tenant["workspace"])
        sources.append(source)
    assert embed_one(tenant["engine"], fake, "source", tenant["workspace"])
    first = find(tenant, "durable", mode="hybrid", limit=1).json()
    assert first["has_more"]
    assert (
        find(tenant, "durable", mode="keyword", limit=1, cursor=first["next_cursor"]).status_code
        == 400
    )
    second = find(tenant, "durable", mode="hybrid", limit=1, cursor=first["next_cursor"]).json()
    assert second["effective_mode"] == "hybrid" and second["semantic_is_fake"]
    target = second["items"][0]["target_id"]
    remove(tenant, next(s for s in sources if s["id"] == target))
    assert run(tenant)
    replay = find(tenant, "durable", mode="hybrid", limit=1, cursor=first["next_cursor"]).json()
    assert all(h["target_id"] != target for h in replay["items"])
    with tenant["engine"].connect() as conn:
        assert (
            conn.scalar(
                select(func.count())
                .select_from(source_embeddings)
                .where(source_embeddings.c.workspace_id == tenant["workspace"])
            )
            == 2
        )


def test_provider_validation_and_profile_identity(tmp_path: Any) -> None:
    with pytest.raises(ValueError):
        Settings(embedding_backend="fake")
    with pytest.raises(EmbeddingUnavailable):
        get_embedder(Settings(embedding_backend="local", embedding_root=tmp_path))
    provider = get_embedder(Settings(environment="test", embedding_backend="fake"))
    assert provider
    assert (
        provider.profile_id
        != replace(provider, descriptor=provider.descriptor | {"model": "next"}).profile_id
    )
    for values in [[0.0] * 384, [float("nan")] * 384, [1.0] * 8, [1e308] * 384]:
        with pytest.raises(EmbeddingUnavailable):
            normalized(values)
    with pytest.raises(EmbeddingUnavailable):
        provider.embed(["x"] * 17)


def test_provider_failure_retries_are_bounded_and_leave_lexical_results(
    tenant: dict[str, Any],
    fake: Any,
    monkeypatch: Any,
) -> None:
    from fieldnotes.providers.embeddings import Embedder

    new_note(tenant, "Recoverable", "Keyword results survive failed embedding jobs.")
    assert index_one(tenant["engine"], "note", tenant["workspace"])

    def fail(*args: Any, **kwargs: Any) -> Any:
        raise EmbeddingUnavailable()

    with monkeypatch.context() as patch:
        patch.setattr(Embedder, "embed", fail)
        for _ in range(3):
            assert embed_one(tenant["engine"], fake, "note", tenant["workspace"])
            with tenant["admin"].begin() as conn:
                conn.execute(
                    update(note_embeddings)
                    .where(note_embeddings.c.workspace_id == tenant["workspace"])
                    .values(next_attempt_at=now() - timedelta(seconds=1))
                )
        assert not embed_one(tenant["engine"], fake, "note", tenant["workspace"])
        page = find(tenant, "Keyword", mode="hybrid").json()
        assert len(page["items"]) == 1 and page["effective_mode"] == "keyword"
        assert page["failed_embeddings"] == page["pending_embeddings"] == 1


def test_source_delete_during_inference_cannot_restore_vectors(
    tenant: dict[str, Any],
    fake: Any,
) -> None:
    source = upload(tenant, data=b"Immutable source pending embedding.").json()
    assert run(tenant) and index_one(tenant["engine"], "source", tenant["workspace"])
    jobs = claim_batch(tenant["engine"], fake, "source", tenant["workspace"])
    assert len(jobs) == 1
    remove(tenant, source)
    assert run(tenant)
    finish_batch(tenant["engine"], fake, "source", jobs, fake.embed([j["text"] for j in jobs]))
    with tenant["engine"].connect() as conn:
        assert (
            conn.scalar(
                select(func.count())
                .select_from(source_embeddings)
                .where(source_embeddings.c.workspace_id == tenant["workspace"])
            )
            == 0
        )
    assert find(tenant, "Immutable", mode="hybrid").json()["items"] == []
