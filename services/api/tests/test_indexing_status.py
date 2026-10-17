"""Current-profile status and recovery through HTTP and real PostgreSQL fences."""

from dataclasses import replace
from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy import select, update

from fieldnotes.config import Settings
from fieldnotes.persistence.schema import memberships, note_embeddings, now, source_embeddings
from fieldnotes.providers.embeddings import get_embedder
from fieldnotes.retrieval.indexing import index_one
from fieldnotes.retrieval.semantic import claim_batch, embed_one, finish_batch
from tests.test_search import new_note
from tests.test_sources import base, remove, run, upload


@pytest.fixture
def profile(monkeypatch: Any) -> Any:
    provider = get_embedder(Settings(environment="test", embedding_backend="fake"))
    assert provider
    monkeypatch.setattr("fieldnotes.retrieval.status.get_embedder", lambda _: provider)
    return provider


def status(tenant: Any) -> dict[str, Any]:
    response = tenant["client"].get(base(tenant) + "/indexing")
    assert response.status_code == 200
    return response.json()  # type: ignore[no-any-return]


def retry(tenant: Any, profile: Any) -> Any:
    return tenant["client"].post(
        base(tenant) + "/indexing/retry", json={"embedding_profile_id": profile.profile_id}
    )


def exhaust(tenant: Any, table: Any) -> None:
    with tenant["admin"].begin() as conn:
        conn.execute(
            update(table)
            .where(table.c.workspace_id == tenant["workspace"], table.c.vector.is_(None))
            .values(attempts=3, lease_until=now() - timedelta(seconds=1))
        )


def test_disabled_unavailable_authorization_and_profile_preconditions(
    tenant: Any, monkeypatch: Any
) -> None:
    from fieldnotes.providers.embeddings import EmbeddingUnavailable

    assert status(tenant)["backend"] == "disabled"
    provider = get_embedder(Settings(environment="test", embedding_backend="fake"))
    assert retry(tenant, provider).status_code == 409

    def unavailable(_: Any) -> Any:
        raise EmbeddingUnavailable()

    monkeypatch.setattr("fieldnotes.retrieval.status.get_embedder", unavailable)
    assert status(tenant)["backend"] == "unavailable"
    assert tenant["client"].get(f"/api/v1/workspaces/{tenant['other']}/indexing").status_code == 404
    assert (
        tenant["client"]
        .post(
            f"/api/v1/workspaces/{tenant['other']}/indexing/retry",
            json={"embedding_profile_id": provider.profile_id},
        )
        .status_code
        == 404
    )
    monkeypatch.setattr("fieldnotes.retrieval.status.get_embedder", lambda _: provider)
    other = replace(provider, descriptor=provider.descriptor | {"model": "changed"})
    assert retry(tenant, other).json()["error"]["code"] == "embedding_profile_changed"


def test_source_readiness_tracks_complete_current_generation_and_profile(
    tenant: Any, profile: Any, monkeypatch: Any
) -> None:
    first = upload(tenant, data=("Source evidence. " * 550).encode()).json()
    assert run(tenant) and index_one(tenant["engine"], "source", tenant["workspace"])
    second = upload(tenant, key="second", data=b"A separate source.").json()
    assert run(tenant) and index_one(tenant["engine"], "source", tenant["workspace"])
    new_note(tenant, "Waiting", "Not keyword indexed yet")
    jobs = claim_batch(tenant["engine"], profile, "source", tenant["workspace"])
    first_jobs = [j for j in jobs if j["parent_id"] == first["id"]]
    assert len(first_jobs) > 1
    finish_batch(
        tenant["engine"], profile, "source", first_jobs[:1], profile.embed([first_jobs[0]["text"]])
    )
    result = status(tenant)
    assert result["documents"] == 3 and result["waiting_for_keyword"] == 1
    assert result["ready_documents"] == 0 and result["ready_chunks"] == 1
    source_url = base(tenant) + "/sources/" + first["id"]
    assert tenant["client"].get(source_url).json()["semantic_ready"] is False
    finish_batch(
        tenant["engine"],
        profile,
        "source",
        first_jobs[1:],
        profile.embed([j["text"] for j in first_jobs[1:]]),
    )
    mixed = tenant["client"].get(base(tenant) + "/sources").json()["items"]
    assert {s["id"] for s in mixed if s["semantic_ready"]} == {first["id"]}
    remaining = [j for j in jobs if j["parent_id"] != first["id"]]
    finish_batch(
        tenant["engine"],
        profile,
        "source",
        remaining,
        profile.embed([j["text"] for j in remaining]),
    )
    listed = tenant["client"].get(base(tenant) + "/sources").json()["items"]
    assert {s["id"] for s in listed if s["semantic_ready"]} == {first["id"], second["id"]}
    assert tenant["client"].get(source_url).json()["semantic_ready"] is True
    assert status(tenant)["ready_documents"] == 2
    changed = replace(profile, descriptor=profile.descriptor | {"model": "new-space"})
    monkeypatch.setattr("fieldnotes.retrieval.status.get_embedder", lambda _: changed)
    assert status(tenant)["ready_chunks"] == 0
    assert tenant["client"].get(source_url).json()["semantic_ready"] is False
    assert index_one(tenant["engine"], "note", tenant["workspace"])
    assert status(tenant)["waiting_for_keyword"] == 0


@pytest.mark.parametrize("kind", ["source", "note"])
def test_retry_is_durable_idempotent_and_fences_expired_worker(
    tenant: Any, profile: Any, kind: str
) -> None:
    if kind == "source":
        upload(tenant, data=b"Recover source evidence.")
        assert run(tenant)
    else:
        new_note(tenant, "Recover", "Recover authored evidence.")
    assert index_one(tenant["engine"], kind, tenant["workspace"])
    jobs = claim_batch(tenant["engine"], profile, kind, tenant["workspace"])
    table = source_embeddings if kind == "source" else note_embeddings
    # The third attempt still owns its lease and must not be stolen.
    with tenant["admin"].begin() as conn:
        conn.execute(
            update(table).where(table.c.workspace_id == tenant["workspace"]).values(attempts=3)
        )
    assert status(tenant)["retryable_chunks"] == 0
    # Search and status both distinguish a live third attempt from exhausted work.
    from fieldnotes.retrieval.semantic import semantic_coverage

    with tenant["engine"].connect() as conn:
        assert (
            semantic_coverage(conn, tenant["workspace"], profile.profile_id)["failed_embeddings"]
            == 0
        )
    assert retry(tenant, profile).json()["requeued_chunks"] == 0
    exhaust(tenant, table)
    assert status(tenant)["failed_chunks"] == 1
    response = retry(tenant, profile)
    assert response.status_code == 202 and response.json()["requeued_chunks"] == 1
    assert retry(tenant, profile).json()["requeued_chunks"] == 0
    finish_batch(tenant["engine"], profile, kind, jobs, profile.embed([j["text"] for j in jobs]))
    with tenant["engine"].connect() as conn:
        assert (
            conn.scalar(select(table.c.vector).where(table.c.workspace_id == tenant["workspace"]))
            is None
        )
    assert embed_one(tenant["engine"], profile, kind, tenant["workspace"])
    assert status(tenant)["ready_documents"] == 1
    assert retry(tenant, profile).json()["requeued_chunks"] == 0


@pytest.mark.parametrize("action", ["revise", "delete", "revoke"])
def test_retry_cannot_requeue_ineligible_work(tenant: Any, profile: Any, action: str) -> None:
    note = new_note(tenant, "Old", "Old authored evidence")
    assert index_one(tenant["engine"], "note", tenant["workspace"])
    assert claim_batch(tenant["engine"], profile, "note", tenant["workspace"])
    exhaust(tenant, note_embeddings)
    url = base(tenant) + "/notes/" + note["id"]
    headers = {"If-Match": '"' + note["revision_id"] + '"'}
    if action == "revise":
        assert (
            tenant["client"]
            .put(url, json={"title": "New", "markdown_body": "New body"}, headers=headers)
            .status_code
            == 200
        )
    elif action == "delete":
        assert tenant["client"].delete(url, headers=headers).status_code == 202
    else:
        with tenant["admin"].begin() as conn:
            conn.execute(
                update(memberships)
                .where(memberships.c.workspace_id == tenant["workspace"])
                .values(status="revoked")
            )
    response = retry(tenant, profile)
    if action == "revoke":
        assert response.status_code == 404
    else:
        assert response.status_code == 202 and response.json()["requeued_chunks"] == 0
    with tenant["engine"].connect() as conn:
        assert (
            conn.scalar(
                select(note_embeddings.c.attempts).where(
                    note_embeddings.c.workspace_id == tenant["workspace"]
                )
            )
            == 3
        )


def test_retry_batch_limit_and_other_profiles_remain_untouched(tenant: Any, profile: Any) -> None:
    # 70 chunks in two bounded notes: recovery is limited to 64 per request.
    for n in range(2):
        new_note(tenant, f"Large {n}", "x" * (4000 + 34 * 3400))
        assert index_one(tenant["engine"], "note", tenant["workspace"])
    while claim_batch(tenant["engine"], profile, "note", tenant["workspace"]):
        exhaust(tenant, note_embeddings)
    assert status(tenant)["failed_chunks"] == 70
    other = replace(profile, descriptor=profile.descriptor | {"model": "other"})
    claim_batch(tenant["engine"], other, "note", tenant["workspace"])
    exhaust(tenant, note_embeddings)
    assert retry(tenant, profile).json()["requeued_chunks"] == 64
    assert status(tenant)["retryable_chunks"] == 6
    with tenant["engine"].connect() as conn:
        assert set(
            conn.scalars(
                select(note_embeddings.c.attempts).where(
                    note_embeddings.c.workspace_id == tenant["workspace"],
                    note_embeddings.c.profile_id == other.profile_id,
                )
            )
        ) == {3}
    assert retry(tenant, profile).json()["requeued_chunks"] == 6


def test_source_replacement_reports_active_reader_readiness(tenant: Any, profile: Any) -> None:
    source = upload(tenant, data=b"Original reader evidence").json()
    assert run(tenant) and index_one(tenant["engine"], "source", tenant["workspace"])
    assert embed_one(tenant["engine"], profile, "source", tenant["workspace"])
    path = base(tenant) + "/sources/" + source["id"]
    current = tenant["client"].get(path).json()
    changed = tenant["client"].post(
        path + "/revisions",
        headers={
            "If-Match": '"' + current["current_revision_id"] + '"',
            "Idempotency-Key": "replacement",
        },
        files={"file": ("next.txt", b"New reader evidence", "text/plain")},
    )
    assert changed.status_code == 202 and changed.json()["semantic_ready"] is True
    assert run(tenant)
    assert tenant["client"].get(path).json()["semantic_ready"] is False
    assert status(tenant)["ready_documents"] == 0
    # Replacements publish their lexical manifest atomically with the new reader.
    assert not index_one(tenant["engine"], "source", tenant["workspace"])
    assert embed_one(tenant["engine"], profile, "source", tenant["workspace"])
    assert tenant["client"].get(path).json()["semantic_ready"] is True
    remove(tenant, changed.json())
    assert status(tenant)["documents"] == 0


def test_retry_does_not_resume_work_of_revoked_author(tenant: Any, profile: Any) -> None:
    from sqlalchemy import insert

    from fieldnotes.domain.notes import write_note

    with tenant["admin"].begin() as conn:
        conn.execute(
            insert(memberships).values(
                workspace_id=tenant["workspace"], user_id=tenant["other_user"]
            )
        )
    with tenant["engine"].begin() as conn:
        write_note(
            conn,
            tenant["workspace"],
            tenant["other_user"],
            "Former member",
            "Former authored evidence",
            key="former",
        )
    assert index_one(tenant["engine"], "note", tenant["workspace"])
    assert claim_batch(tenant["engine"], profile, "note", tenant["workspace"])
    exhaust(tenant, note_embeddings)
    with tenant["admin"].begin() as conn:
        conn.execute(
            update(memberships)
            .where(
                memberships.c.workspace_id == tenant["workspace"],
                memberships.c.user_id == tenant["other_user"],
            )
            .values(status="revoked")
        )
    result = status(tenant)
    assert result["failed_chunks"] == 1 and result["retryable_chunks"] == 0
    assert retry(tenant, profile).json()["requeued_chunks"] == 0
