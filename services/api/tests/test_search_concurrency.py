"""Real PostgreSQL gates for speculative ranking and short locked publication."""

from concurrent.futures import ThreadPoolExecutor
from threading import Event
from typing import Any

import pytest
from sqlalchemy import func, select, text, update
from sqlalchemy.exc import DBAPIError

from fieldnotes.domain import search as retrieval
from fieldnotes.persistence.schema import memberships, search_snapshots, sessions, workspaces
from fieldnotes.retrieval.indexing import index_one
from tests.test_search import find, new_note
from tests.test_sources import base, remove, run, upload


def pause_candidates(monkeypatch: Any) -> tuple[Event, Event]:
    ready, release = Event(), Event()
    actual = retrieval.candidates

    def paused(conn: Any, workspace: str, query: str, filters: Any, kind: str) -> Any:
        result = actual(conn, workspace, query, filters, kind)
        if kind == "note":
            assert conn.scalar(text("SHOW transaction_read_only")) == "on"
            assert conn.scalar(text("SHOW transaction_isolation")) == "repeatable read"
            ready.set()
            assert release.wait(10), "Test did not release ranking"
        return result

    monkeypatch.setattr(retrieval, "candidates", paused)
    return ready, release


def test_save_finishes_while_ranking_is_paused_and_old_revision_is_not_returned(
    tenant: Any, monkeypatch: Any
) -> None:
    note = new_note(tenant, "Concurrent", "Original durable evidence")
    assert index_one(tenant["engine"], "note", tenant["workspace"])
    ready, release = pause_candidates(monkeypatch)
    with ThreadPoolExecutor(max_workers=2) as pool:
        searching = pool.submit(find, tenant, "durable")
        try:
            assert ready.wait(5)
            saving = pool.submit(
                tenant["client"].put,
                base(tenant) + "/notes/" + note["id"],
                headers={"If-Match": '"' + note["revision_id"] + '"'},
                json={"title": "Concurrent", "markdown_body": "New saved explanation"},
            )
            saved = saving.result(timeout=5)
            assert saved.status_code == 200
            assert (
                tenant["client"].get(base(tenant) + "/notes/" + note["id"]).json()["markdown_body"]
                == "New saved explanation"
            )
        finally:
            release.set()
        page = searching.result(timeout=5)
    assert page.status_code == 200 and page.json()["items"] == []
    assert page.json()["pending_notes"] == 1


@pytest.mark.parametrize(
    "change", ["delete", "replace", "membership", "session", "filter", "assignment"]
)
def test_changes_during_ranking_are_rechecked_before_publication(
    tenant: Any, monkeypatch: Any, change: str
) -> None:
    source = upload(tenant, data=b"Original durable source evidence.").json()
    assert run(tenant) and index_one(tenant["engine"], "source", tenant["workspace"])
    filters = {}
    if change in {"filter", "assignment"}:
        label = tenant["client"].post(base(tenant) + "/collections", json={"name": "Scope"}).json()
        filters = {"collection_ids": [label["id"]]}
        assigned = tenant["client"].put(
            base(tenant) + "/sources/" + source["id"] + "/organization",
            headers={"If-Match": '"' + source["metadata_revision"] + '"'},
            json={"collection_ids": [label["id"]], "tag_ids": []},
        )
        assert assigned.status_code == 200
        metadata_revision = assigned.json()["metadata_revision"]
    ready, release = pause_candidates(monkeypatch)
    with ThreadPoolExecutor(max_workers=2) as pool:
        searching = pool.submit(find, tenant, "durable", filters=filters)
        try:
            assert ready.wait(5)
            if change == "delete":
                pool.submit(remove, tenant, source).result(timeout=5)
                assert pool.submit(run, tenant).result(timeout=5)
            elif change == "replace":
                replacement = pool.submit(
                    tenant["client"].post,
                    base(tenant) + "/sources/" + source["id"] + "/revisions",
                    headers={
                        "If-Match": '"' + source["current_revision_id"] + '"',
                        "Idempotency-Key": "next",
                    },
                    files={"file": ("next.txt", b"A different published reader.", "text/plain")},
                ).result(timeout=5)
                assert replacement.status_code == 202
                assert pool.submit(run, tenant).result(timeout=5)
            elif change == "assignment":
                response = pool.submit(
                    tenant["client"].put,
                    base(tenant) + "/sources/" + source["id"] + "/organization",
                    headers={"If-Match": '"' + metadata_revision + '"'},
                    json={"collection_ids": [], "tag_ids": []},
                ).result(timeout=5)
                assert response.status_code == 200
            elif change == "filter":
                response = pool.submit(
                    tenant["client"].delete,
                    base(tenant) + "/collections/" + label["id"],
                    headers={"If-Match": '"' + label["revision_id"] + '"'},
                ).result(timeout=5)
                assert response.status_code == 204
            else:
                with tenant["admin"].begin() as conn:
                    conn.execute(text("SET LOCAL lock_timeout = '2s'"))
                    if change == "membership":
                        conn.execute(
                            update(memberships)
                            .where(
                                memberships.c.workspace_id == tenant["workspace"],
                                memberships.c.user_id == tenant["user"],
                            )
                            .values(status="revoked")
                        )
                    else:
                        from fieldnotes.persistence.schema import now

                        conn.execute(
                            update(sessions)
                            .where(sessions.c.id == tenant["sid"])
                            .values(expires_at=now())
                        )
        finally:
            release.set()
        response = searching.result(timeout=5)
    if change in {"membership", "filter"}:
        assert response.status_code == 404
    elif change == "session":
        assert response.status_code == 401
    else:
        assert response.status_code == 200 and response.json()["items"] == []
    if change in {"membership", "session", "filter"}:
        with tenant["engine"].connect() as conn:
            assert (
                conn.scalar(
                    select(func.count())
                    .select_from(search_snapshots)
                    .where(search_snapshots.c.workspace_id == tenant["workspace"])
                )
                == 0
            )


def test_final_publication_still_orders_revocation_and_deletion(
    tenant: Any, monkeypatch: Any
) -> None:
    new_note(tenant, "Publication", "Durable current evidence")
    assert index_one(tenant["engine"], "note", tenant["workspace"])
    ready, release = Event(), Event()
    actual = retrieval.evidence

    def paused(*args: Any, **kwargs: Any) -> Any:
        ready.set()
        assert release.wait(10)
        return actual(*args, **kwargs)

    monkeypatch.setattr(retrieval, "evidence", paused)
    with ThreadPoolExecutor(max_workers=1) as pool:
        searching = pool.submit(find, tenant, "durable")
        try:
            assert ready.wait(5)
            for table, condition in [
                (memberships, memberships.c.workspace_id == tenant["workspace"]),
                (workspaces, workspaces.c.id == tenant["workspace"]),
            ]:
                with pytest.raises(DBAPIError) as caught, tenant["admin"].begin() as conn:
                    conn.execute(select(table).where(condition).with_for_update(nowait=True))
                assert caught.value.orig.sqlstate == "55P03"
        finally:
            release.set()
        assert searching.result(timeout=5).status_code == 200
    with tenant["admin"].begin() as conn:
        conn.execute(
            update(memberships)
            .where(memberships.c.workspace_id == tenant["workspace"])
            .values(status="revoked")
        )
    assert find(tenant, "durable").status_code == 404


def test_concurrent_search_publication_keeps_twenty_snapshot_bound(tenant: Any) -> None:
    for _ in range(19):
        assert find(tenant, "durable").status_code == 200
    with ThreadPoolExecutor(max_workers=4) as pool:
        responses = list(pool.map(lambda _: find(tenant, "durable"), range(8)))
    assert all(response.status_code == 200 for response in responses)
    with tenant["engine"].connect() as conn:
        assert (
            conn.scalar(
                select(func.count())
                .select_from(search_snapshots)
                .where(search_snapshots.c.workspace_id == tenant["workspace"])
            )
            == 20
        )


def test_candidate_branches_share_a_read_snapshot(tenant: Any, monkeypatch: Any) -> None:
    source = upload(tenant, data=b"Durable original source").json()
    assert run(tenant) and index_one(tenant["engine"], "source", tenant["workspace"])
    ready, release = Event(), Event()
    actual = retrieval.candidates

    def paused(conn: Any, workspace: str, query: str, filters: Any, kind: str) -> Any:
        values = actual(conn, workspace, query, filters, kind)
        if kind == "source":
            ready.set()
            assert release.wait(10)
        return values

    with monkeypatch.context() as patch, ThreadPoolExecutor(max_workers=2) as pool:
        patch.setattr(retrieval, "candidates", paused)
        searching = pool.submit(find, tenant, "durable")
        try:
            assert ready.wait(5)
            added = pool.submit(new_note, tenant, "New", "Durable newly published note").result(
                timeout=5
            )
            assert index_one(tenant["engine"], "note", tenant["workspace"])
        finally:
            release.set()
        page = searching.result(timeout=5).json()
    assert {item["target_id"] for item in page["items"]} == {source["id"]}
    assert {item["target_id"] for item in find(tenant, "durable").json()["items"]} == {
        source["id"],
        added["id"],
    }


def test_ranking_timeout_rolls_back_and_connection_can_save(tenant: Any, monkeypatch: Any) -> None:
    def timeout(conn: Any, *args: Any, **kwargs: Any) -> Any:
        conn.execute(text("SELECT pg_sleep(3)"))
        raise AssertionError("Statement deadline did not fire")

    with monkeypatch.context() as patch:
        patch.setattr(retrieval, "candidates", timeout)
        response = find(tenant, "durable")
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "search_temporarily_unavailable"
    with tenant["engine"].connect() as conn:
        assert conn.scalar(text("SHOW transaction_read_only")) == "off"
        assert (
            conn.scalar(
                select(func.count())
                .select_from(search_snapshots)
                .where(search_snapshots.c.workspace_id == tenant["workspace"])
            )
            == 0
        )
    assert new_note(tenant, "After timeout", "A durable save.")["revision_number"] == 1


def test_final_evidence_timeout_rolls_back_snapshot(tenant: Any, monkeypatch: Any) -> None:
    new_note(tenant, "Bounded publication", "Durable current evidence")
    assert index_one(tenant["engine"], "note", tenant["workspace"])

    def timeout(conn: Any, *args: Any, **kwargs: Any) -> Any:
        conn.execute(text("SELECT pg_sleep(3)"))
        raise AssertionError("Final statement deadline did not fire")

    with monkeypatch.context() as patch:
        patch.setattr(retrieval, "evidence", timeout)
        response = find(tenant, "durable")
    assert response.status_code == 503
    with tenant["engine"].connect() as conn:
        assert (
            conn.scalar(
                select(func.count())
                .select_from(search_snapshots)
                .where(search_snapshots.c.workspace_id == tenant["workspace"])
            )
            == 0
        )
    assert find(tenant, "durable").status_code == 200
