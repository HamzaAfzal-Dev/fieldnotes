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


def test_long_document_cannot_starve_other_documents_and_caps_are_reported(
    tenant: dict[str, Any],
    fake: Any,
    monkeypatch: Any,
) -> None:
    from fieldnotes.providers.embeddings import Embedder

    query_vector = normalized([1.0] + [0.0] * 383)
    other_vector = normalized([0.9, 0.1] + [0.0] * 382)
    long_note = new_note(
        tenant, "Long competing log", "Repeated durable lease observation. " * 5500
    )
    assert index_one(tenant["engine"], "note", tenant["workspace"])
    for number in range(54):
        new_note(tenant, f"Independent log {number}", f"Distinct durable observation {number}.")
        assert index_one(tenant["engine"], "note", tenant["workspace"])
    count = 0
    while jobs := claim_batch(tenant["engine"], fake, "note", tenant["workspace"]):
        count += len(jobs)
        finish_batch(
            tenant["engine"],
            fake,
            "note",
            jobs,
            [query_vector if job["parent_id"] == long_note["id"] else other_vector for job in jobs],
        )
    assert count > 100  # More than fifty chunks belong to the single strongest document.
    filters = {"types": ["note"], "source_ids": [], "tag_ids": [], "collection_ids": []}
    with tenant["engine"].connect() as conn:
        pool = vector_candidates(
            conn, tenant["workspace"], filters, "note", fake.profile_id, query_vector
        )
    assert sum(hit["parent_id"] == long_note["id"] for hit in pool) <= 3
    assert len({hit["parent_id"] for hit in pool}) > 40
    monkeypatch.setattr(
        Embedder, "embed", lambda self, texts, **kwargs: [query_vector for _ in texts]
    )
    for mode in ["semantic", "hybrid"]:
        page = find(tenant, "durable", mode=mode).json()
        assert page["effective_mode"] == mode and page["truncated"] and page["has_more"]
        assert len({hit["target_id"] for hit in page["items"]}) >= 18
        following = find(tenant, "durable", mode=mode, cursor=page["next_cursor"]).json()
        assert following["truncated"]
        assert not (
            {hit["evidence_id"] for hit in page["items"]}
            & {hit["evidence_id"] for hit in following["items"]}
        )


@pytest.mark.parametrize("kind", ["source", "note"])
def test_staged_profile_switch_rollback_and_all_profile_erasure(
    tenant: dict[str, Any],
    fake: Any,
    monkeypatch: Any,
    kind: str,
) -> None:
    from fieldnotes.domain.deletions import cleanup_one

    tables = {"source": source_embeddings, "note": note_embeddings}
    table = tables[kind]
    body = "Durable evidence for a staged profile change. " * 200
    if kind == "source":
        parent = upload(tenant, data=body.encode()).json()
        assert run(tenant)
    else:
        parent = new_note(tenant, "Staged profile", body)
    assert index_one(tenant["engine"], kind, tenant["workspace"])
    if kind == "source":
        companion = upload(
            tenant, key="companion", data=b"Distinct durable companion evidence."
        ).json()
        assert run(tenant)
    else:
        companion = new_note(tenant, "Companion", "Distinct durable companion evidence.")
    assert index_one(tenant["engine"], kind, tenant["workspace"])
    while embed_one(tenant["engine"], fake, kind, tenant["workspace"]):
        pass
    original = find(tenant, "durable", mode="hybrid", limit=1).json()
    assert original["embedding_profile_id"] == fake.profile_id and original["has_more"]
    from fieldnotes.providers.embeddings import Embedder

    class OtherSpace(Embedder):
        def embed(self, texts: list[str], *, query: bool = False) -> list[list[float]]:
            return [[-value for value in vector] for vector in super().embed(texts, query=query)]

    second = OtherSpace(fake.descriptor | {"model": "staged-incompatible-space-v2"})
    jobs = claim_batch(tenant["engine"], second, kind, tenant["workspace"])
    jobs.sort(key=lambda job: job["parent_id"] != parent["id"])
    assert len(jobs) > 1
    vectors = second.embed([j["text"] for j in jobs])
    finish_batch(tenant["engine"], second, kind, jobs[:1], vectors[:1])
    # The API can keep serving the old complete space while a worker stages a new one.
    old_page = find(tenant, "durable", mode="hybrid").json()
    assert old_page["effective_mode"] == "hybrid" and old_page["pending_embeddings"] == 0
    monkeypatch.setattr("fieldnotes.api.search.get_embedder", lambda _: second)
    incomplete = find(tenant, "durable", mode="hybrid").json()
    assert incomplete["effective_mode"] == "keyword"
    assert incomplete["degraded_reason"] == "semantic_index_not_ready"
    assert incomplete["pending_embeddings"] == len(jobs) - 1
    finish_batch(tenant["engine"], second, kind, jobs[1:], vectors[1:])
    switched = find(tenant, "durable", mode="hybrid").json()
    assert switched["embedding_profile_id"] == second.profile_id
    assert switched["effective_mode"] == "hybrid" and switched["pending_embeddings"] == 0
    # A prior cursor retains its original space and exact evidence even after the switch.
    retained = find(
        tenant, "durable", mode="hybrid", limit=1, cursor=original["next_cursor"]
    ).json()
    assert retained["embedding_profile_id"] == fake.profile_id
    assert all(hit["target_id"] in {parent["id"], companion["id"]} for hit in retained["items"])
    monkeypatch.setattr("fieldnotes.api.search.get_embedder", lambda _: fake)
    rolled_back = find(tenant, "durable", mode="hybrid").json()
    assert rolled_back["embedding_profile_id"] == fake.profile_id
    assert rolled_back["effective_mode"] == "hybrid" and rolled_back["pending_embeddings"] == 0
    for item in [parent, companion]:
        if kind == "source":
            remove(tenant, item)
            assert run(tenant)
        else:
            assert (
                tenant["client"]
                .delete(
                    base(tenant) + "/notes/" + item["id"],
                    headers={
                        "If-Match": '"' + item["revision_id"] + '"',
                    },
                )
                .status_code
                == 202
            )
            assert cleanup_one(tenant["engine"], tenant["workspace"])
    with tenant["engine"].connect() as conn:
        assert (
            conn.scalar(
                select(func.count())
                .select_from(table)
                .where(table.c.workspace_id == tenant["workspace"])
            )
            == 0
        )
    replay = find(tenant, "durable", mode="hybrid", limit=1, cursor=original["next_cursor"]).json()
    assert replay["items"] == []


@pytest.mark.parametrize("kind", ["source", "note"])
@pytest.mark.parametrize("mode", ["semantic", "hybrid"])
@pytest.mark.parametrize("first_ranked", [0, 1])
def test_adjacent_passages_preserve_unique_evidence_and_pagination(
    tenant: dict[str, Any], fake: Any, monkeypatch: Any, kind: str, mode: str, first_ranked: int
) -> None:
    from fieldnotes.providers.embeddings import Embedder

    body = "Early unique witness.\n\n" + "common filler " * 400 + "\n\nLate unique witness."
    if kind == "source":
        parent = upload(tenant, data=body.encode()).json()
        assert run(tenant)
    else:
        parent = new_note(tenant, "Adjacent evidence", body)
    assert index_one(tenant["engine"], kind, tenant["workspace"])
    jobs = claim_batch(tenant["engine"], fake, kind, tenant["workspace"])
    assert len(jobs) == 2
    query = normalized([1.0] + [0.0] * 383)
    other = normalized([0.9, 0.1] + [0.0] * 382)
    finish_batch(
        tenant["engine"],
        fake,
        kind,
        jobs,
        [query if index == first_ranked else other for index in range(2)],
    )
    monkeypatch.setattr(Embedder, "embed", lambda self, texts, **kwargs: [query for _ in texts])
    page = find(tenant, "common", mode=mode, limit=1).json()
    assert page["effective_mode"] == mode and page["has_more"]
    assert page["items"][0]["target_id"] == parent["id"]
    following = find(tenant, "common", mode=mode, limit=1, cursor=page["next_cursor"]).json()
    assert following["effective_mode"] == mode and not following["has_more"]
    hits = page["items"] + following["items"]
    assert len({hit["evidence_id"] for hit in hits}) == 2
    proofs = [
        tenant["client"].get(base(tenant) + f"/evidence/{kind}/" + hit["evidence_id"]).json()
        for hit in hits
    ]
    for proof in proofs:
        assert proof["text"] == body[proof["start_char"] : proof["end_char"]]
        assert proof["is_current"]
    assert any("Early unique witness." in proof["text"] for proof in proofs)
    assert any("Late unique witness." in proof["text"] for proof in proofs)
    # The shared context is deliberate; preserving both immutable ranges recovers new evidence.
    left, right = sorted(proofs, key=lambda proof: proof["start_char"])
    assert left["end_char"] - right["start_char"] == 600
    assert len(find(tenant, "common", mode="keyword").json()["items"]) == 1


def test_selection_version_invalidates_meaning_cursors_only(
    tenant: dict[str, Any], fake: Any, monkeypatch: Any
) -> None:
    from fieldnotes.retrieval.semantic import RETRIEVER

    for number in range(2):
        new_note(tenant, f"Version {number}", f"common immutable evidence {number}")
        assert index_one(tenant["engine"], "note", tenant["workspace"])
    while embed_one(tenant["engine"], fake, "note", tenant["workspace"]):
        pass
    monkeypatch.setattr(
        "fieldnotes.domain.search.SEMANTIC_RETRIEVER", "hybrid-rrf60-diverse-exact-cosine-v3"
    )
    meaning = find(tenant, "common", mode="hybrid", limit=1).json()
    keyword = find(tenant, "common", mode="keyword", limit=1).json()
    assert meaning["next_cursor"] and keyword["next_cursor"]
    monkeypatch.setattr("fieldnotes.domain.search.SEMANTIC_RETRIEVER", RETRIEVER)
    assert (
        find(tenant, "common", mode="hybrid", limit=1, cursor=meaning["next_cursor"]).status_code
        == 400
    )
    assert (
        find(tenant, "common", mode="keyword", limit=1, cursor=keyword["next_cursor"]).status_code
        == 200
    )
