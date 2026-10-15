from concurrent.futures import ThreadPoolExecutor
from typing import Any

import pytest
from sqlalchemy import func, insert, select, text, update
from sqlalchemy.exc import DBAPIError

from fieldnotes.domain.access import DomainError
from fieldnotes.domain.connections import Relation, create_connection
from fieldnotes.domain.deletions import cleanup_one, delete_note
from fieldnotes.domain.notes import write_note
from fieldnotes.domain.organization import replace_organization
from fieldnotes.persistence.schema import memberships, note_deletions, notes, revisions, uid
from tests.test_connections import setup_notes


def base(tenant: dict[str, Any], workspace: str | None = None) -> str:
    return f"/api/v1/workspaces/{workspace or tenant['workspace']}"


def accepted(tenant: dict[str, Any], note: dict[str, Any]) -> dict[str, Any]:
    response = tenant["client"].delete(
        base(tenant) + "/notes/" + note["id"], headers={"If-Match": f'"{note["revision_id"]}"'}
    )
    assert response.status_code == 202
    return response.json()


def revision_count(tenant: dict[str, Any], note_id: str) -> int:
    with tenant["engine"].connect() as conn:
        return int(
            conn.scalar(
                select(func.count()).select_from(revisions).where(revisions.c.note_id == note_id)
            )
            or 0
        )


def test_immediate_visibility_retry_and_durable_cleanup(tenant: dict[str, Any]) -> None:
    source, target = setup_notes(tenant)
    client, url = tenant["client"], base(tenant)
    with tenant["engine"].begin() as conn:
        create_connection(
            conn,
            tenant["user"],
            tenant["workspace"],
            source["id"],
            target["id"],
            Relation.RELATED,
            "Private explanation",
            "edge",
        )
    label = client.post(url + "/tags", json={"name": "Kept tag"}).json()
    assert (
        client.put(
            url + "/notes/" + source["id"] + "/organization",
            json={"collection_ids": [], "tag_ids": [label["id"]]},
            headers={"If-Match": f'"{source["metadata_revision"]}"'},
        ).status_code
        == 200
    )
    job = accepted(tenant, source)
    assert job["status"] == "pending" and revision_count(tenant, source["id"]) == 1
    assert accepted(tenant, source) == job
    with tenant["engine"].begin() as conn:
        assert not conn.scalar(
            text("SELECT public.cleanup_deleted_note(:space, :request)"),
            {"space": tenant["other"], "request": job["id"]},
        )
    assert client.get(url + "/notes/" + source["id"]).status_code == 404
    assert [item["id"] for item in client.get(url + "/notes").json()["items"]] == [target["id"]]
    assert client.get(url + "/notes", params={"tag_id": label["id"]}).json()["items"] == []
    assert client.get(url + "/links", params={"note_id": target["id"]}).json()["items"] == []
    assert (
        client.get(url + "/links/candidates", params={"note_id": target["id"]}).json()["items"]
        == []
    )
    for suffix in ["/organization", ""]:
        assert client.get(url + "/notes/" + source["id"] + suffix).status_code == 404
    for suffix in ["", "/candidates"]:
        assert (
            client.get(url + "/links" + suffix, params={"note_id": source["id"]}).status_code == 404
        )
    # Old create and connection keys cannot resurrect a deleted endpoint.
    assert (
        client.post(
            url + "/notes",
            json={"title": source["title"], "markdown_body": source["markdown_body"]},
            headers={"Idempotency-Key": "from"},
        ).status_code
        == 404
    )
    assert (
        client.post(
            url + "/links",
            json={
                "from_note_id": source["id"],
                "to_note_id": target["id"],
                "relation_type": "related",
            },
            headers={"Idempotency-Key": "edge"},
        ).status_code
        == 404
    )
    assert cleanup_one(tenant["engine"], tenant["workspace"])
    assert revision_count(tenant, source["id"]) == 0
    complete = client.get(url + "/deletions/" + job["id"]).json()
    assert complete["status"] == "complete" and complete["completed_at"]
    assert accepted(tenant, source) == complete
    assert not cleanup_one(tenant["engine"], tenant["workspace"])
    assert revision_count(tenant, target["id"]) == 1
    assert client.get(url + "/tags").json()["items"] == [label]


def test_preconditions_authorization_origin_and_revocation(tenant: dict[str, Any]) -> None:
    source, _ = setup_notes(tenant)
    client, url = tenant["client"], base(tenant)
    endpoint = url + "/notes/" + source["id"]
    assert client.delete(endpoint).status_code == 428
    assert client.delete(endpoint, headers={"If-Match": '"stale"'}).status_code == 412
    assert (
        client.delete(
            endpoint,
            headers={
                "If-Match": f'"{source["revision_id"]}"',
                "Origin": "https://untrusted.example",
            },
        ).status_code
        == 403
    )
    assert (
        client.delete(base(tenant, tenant["other"]) + "/notes/" + source["id"]).status_code == 404
    )
    assert client.delete(url + "/notes/missing").status_code == 404
    job = accepted(tenant, source)
    assert client.get(base(tenant, tenant["other"]) + "/deletions/" + job["id"]).status_code == 404
    assert client.get(url + "/deletions/missing").status_code == 404
    with tenant["admin"].begin() as conn:
        conn.execute(
            update(memberships)
            .where(memberships.c.user_id == tenant["user"])
            .values(status="revoked")
        )
    assert client.get(url + "/deletions/" + job["id"]).status_code == 404
    assert client.delete(endpoint).status_code == 404
    # Already-authorized erasure must finish even if the requester loses access.
    assert cleanup_one(tenant["engine"], tenant["workspace"])


def test_stale_save_organization_and_link_work_cannot_restore_note(tenant: dict[str, Any]) -> None:
    source, target = setup_notes(tenant)

    def late(action: str) -> int:
        try:
            with tenant["engine"].begin() as conn:
                if action == "save":
                    write_note(
                        conn,
                        tenant["workspace"],
                        tenant["user"],
                        "Late title",
                        "Late body",
                        source["id"],
                        f'"{source["revision_id"]}"',
                    )
                elif action == "organization":
                    replace_organization(
                        conn,
                        tenant["user"],
                        tenant["workspace"],
                        source["id"],
                        [],
                        [],
                        f'"{source["metadata_revision"]}"',
                    )
                else:
                    create_connection(
                        conn,
                        tenant["user"],
                        tenant["workspace"],
                        source["id"],
                        target["id"],
                        Relation.RELATED,
                        "Late explanation",
                        "late",
                    )
            return 200
        except DomainError as exc:
            return exc.status

    # Hold an uncommitted deletion while all three late writers enter the DB.
    with ThreadPoolExecutor(max_workers=3) as pool:
        with tenant["engine"].begin() as conn:
            delete_note(
                conn,
                tenant["user"],
                tenant["workspace"],
                source["id"],
                f'"{source["revision_id"]}"',
            )
            pending = [pool.submit(late, action) for action in ["save", "organization", "link"]]
        assert [future.result(timeout=10) for future in pending] == [404, 404, 404]
    assert cleanup_one(tenant["engine"], tenant["workspace"])
    assert late("save") == 404 and revision_count(tenant, source["id"]) == 0


def test_newer_save_blocks_stale_deletion(tenant: dict[str, Any]) -> None:
    source, _ = setup_notes(tenant)
    with tenant["engine"].begin() as conn:
        saved = write_note(
            conn,
            tenant["workspace"],
            tenant["user"],
            "New revision",
            "Keep me",
            source["id"],
            f'"{source["revision_id"]}"',
        )
    response = tenant["client"].delete(
        base(tenant) + "/notes/" + source["id"], headers={"If-Match": f'"{source["revision_id"]}"'}
    )
    assert response.status_code == 412
    assert (
        tenant["client"].get(base(tenant) + "/notes/" + source["id"]).json()["revision_id"]
        == saved["revision_id"]
    )
    assert not cleanup_one(tenant["engine"], tenant["workspace"])


def test_cleanup_rollback_redelivery_and_concurrent_workers(tenant: dict[str, Any]) -> None:
    source, _ = setup_notes(tenant)
    job = accepted(tenant, source)
    with pytest.raises(RuntimeError), tenant["engine"].begin() as conn:
        assert conn.scalar(
            text("SELECT public.cleanup_deleted_note(:space, :request)"),
            {"space": tenant["workspace"], "request": job["id"]},
        )
        raise RuntimeError("simulate process loss before commit")
    assert revision_count(tenant, source["id"]) == 1
    assert (
        tenant["client"].get(base(tenant) + "/deletions/" + job["id"]).json()["status"] == "pending"
    )
    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(lambda _: cleanup_one(tenant["engine"], tenant["workspace"]), range(2)))
    assert revision_count(tenant, source["id"]) == 0
    with tenant["engine"].begin() as conn:
        assert not conn.scalar(
            text("SELECT public.cleanup_deleted_note(:space, :request)"),
            {"space": tenant["workspace"], "request": job["id"]},
        )


def test_database_guards_live_history_and_tombstone_restoration(tenant: dict[str, Any]) -> None:
    source, target = setup_notes(tenant)
    with tenant["engine"].begin() as conn:
        assert not conn.scalar(
            text("SELECT public.cleanup_deleted_note(:space, :request)"),
            {"space": tenant["workspace"], "request": target["id"]},
        )
        original = dict(
            conn.execute(select(revisions).where(revisions.c.note_id == source["id"]))
            .mappings()
            .one()
        )
    accepted(tenant, source)
    for statement in [
        update(notes)
        .where(notes.c.id == source["id"])
        .values(title="Restored", deleted_at=None, current_revision_id=source["revision_id"]),
        insert(revisions).values({**original, "id": uid(), "revision_number": 2}),
        update(note_deletions)
        .where(note_deletions.c.note_id == source["id"])
        .values(completed_at=None),
    ]:
        with pytest.raises(DBAPIError), tenant["engine"].begin() as conn:
            conn.execute(statement)
    assert cleanup_one(tenant["engine"], tenant["workspace"])
    assert revision_count(tenant, target["id"]) == 1
