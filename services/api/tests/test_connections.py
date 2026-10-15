from concurrent.futures import ThreadPoolExecutor
from typing import Any

import pytest
from sqlalchemy import func, insert, select, update
from sqlalchemy.exc import DBAPIError

from fieldnotes.domain.access import DomainError
from fieldnotes.domain.connections import Relation, create_connection, remove_connection
from fieldnotes.domain.notes import write_note
from fieldnotes.persistence.schema import (
    memberships,
    note_link_creates,
    note_links,
    now,
    revisions,
    uid,
)


def setup_notes(tenant: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    with tenant["engine"].begin() as conn:
        return (
            write_note(
                conn,
                tenant["workspace"],
                tenant["user"],
                "A question",
                "First authored body",
                key="from",
            ),
            write_note(
                conn,
                tenant["workspace"],
                tenant["user"],
                "A different angle",
                "Second authored body",
                key="to",
            ),
        )


def path(tenant: dict[str, Any], workspace: str | None = None) -> str:
    return f"/api/v1/workspaces/{workspace or tenant['workspace']}/links"


def payload(source: dict[str, Any], target: dict[str, Any]) -> dict[str, str]:
    return {
        "from_note_id": source["id"],
        "to_note_id": target["id"],
        "relation_type": "supports",
        "explanation": "My own reading of these ideas.",
    }


def test_lifecycle_backlinks_and_retry_safe_removal(tenant: dict[str, Any]) -> None:
    source, target = setup_notes(tenant)
    client = tenant["client"]
    data = payload(source, target)
    create = client.post(path(tenant), json=data, headers={"Idempotency-Key": "first"})
    assert create.status_code == 201
    link = create.json()
    assert link["origin"] == "authored"
    assert link["from_title"] == source["title"] and link["to_title"] == target["title"]
    for note in [source, target]:
        listed = client.get(path(tenant), params={"note_id": note["id"]})
        assert listed.status_code == 200 and listed.json()["items"] == [link]
        saved = client.get(f"/api/v1/workspaces/{tenant['workspace']}/notes/{note['id']}").json()
        assert saved["revision_id"] == note["revision_id"]
        assert saved["metadata_revision"] == note["metadata_revision"]
    assert client.post(path(tenant), json=data, headers={"Idempotency-Key": "first"}).json() == link
    assert (
        client.post(path(tenant), json=data, headers={"Idempotency-Key": "same-relation"}).json()
        == link
    )
    assert (
        client.post(
            path(tenant),
            json={**data, "explanation": "A different assertion"},
            headers={"Idempotency-Key": "first"},
        ).status_code
        == 409
    )
    assert (
        client.post(
            path(tenant),
            json={**data, "explanation": "A different assertion"},
            headers={"Idempotency-Key": "different"},
        ).status_code
        == 409
    )
    assert client.delete(path(tenant) + "/" + link["id"]).status_code == 204
    assert client.delete(path(tenant) + "/" + link["id"]).status_code == 204
    assert client.get(path(tenant), params={"note_id": target["id"]}).json()["items"] == []
    assert (
        client.post(path(tenant), json=data, headers={"Idempotency-Key": "first"}).status_code
        == 410
    )
    assert (
        client.post(
            path(tenant), json=data, headers={"Idempotency-Key": "same-relation"}
        ).status_code
        == 410
    )
    with tenant["engine"].connect() as conn:
        tombstone = (
            conn.execute(select(note_links).where(note_links.c.id == link["id"])).mappings().one()
        )
        assert tombstone["explanation"] == "" and tombstone["deleted_at"] is not None
        assert (
            conn.scalar(
                select(func.count())
                .select_from(revisions)
                .where(revisions.c.workspace_id == tenant["workspace"])
            )
            == 2
        )
    replacement = client.post(
        path(tenant), json=data, headers={"Idempotency-Key": "explicit-new-action"}
    )
    assert replacement.status_code == 201 and replacement.json()["id"] != link["id"]


def test_direction_relation_catalog_and_input_validation(tenant: dict[str, Any]) -> None:
    source, target = setup_notes(tenant)
    client, data = tenant["client"], payload(source, target)
    types = client.get(path(tenant) + "/relations").json()["items"]
    assert {item["value"] for item in types} == {item.value for item in Relation}
    assert client.post(path(tenant), json=data).status_code == 400
    assert (
        client.post(
            path(tenant),
            json={**data, "to_note_id": source["id"]},
            headers={"Idempotency-Key": "self"},
        ).status_code
        == 422
    )
    for change in [
        {"relation_type": "verified"},
        {"origin": "generated"},
        {"created_by": "injected"},
        {"explanation": "x" * 2001},
        {"from_source_id": "not-a-note"},
    ]:
        assert (
            client.post(
                path(tenant), json={**data, **change}, headers={"Idempotency-Key": "invalid"}
            ).status_code
            == 422
        )
    forward = client.post(path(tenant), json=data, headers={"Idempotency-Key": "forward"}).json()
    backward = client.post(
        path(tenant),
        json={**data, "from_note_id": target["id"], "to_note_id": source["id"]},
        headers={"Idempotency-Key": "backward"},
    ).json()
    assert forward["id"] != backward["id"]
    assert len(client.get(path(tenant), params={"note_id": source["id"]}).json()["items"]) == 2


def test_every_connection_boundary_denies_cross_workspace_access(tenant: dict[str, Any]) -> None:
    source, target = setup_notes(tenant)
    with tenant["admin"].begin() as conn:
        other_source = write_note(
            conn, tenant["other"], tenant["other_user"], "Private source", "Private text", key="a"
        )
        other_target = write_note(
            conn, tenant["other"], tenant["other_user"], "Private target", "Private text", key="b"
        )
        other_link = create_connection(
            conn,
            tenant["other_user"],
            tenant["other"],
            other_source["id"],
            other_target["id"],
            Relation.RELATED,
            "Private interpretation",
            "other",
        )
    client, data = tenant["client"], payload(source, target)
    for workspace in [tenant["workspace"], tenant["other"]]:
        url = path(tenant, workspace)
        for suffix in ["", "/candidates"]:
            denied = client.get(url + suffix, params={"note_id": other_source["id"]})
            assert denied.status_code == 404
            assert "Private" not in denied.text
        assert client.delete(url + "/" + other_link["id"]).status_code == 404
        assert (
            client.post(
                url, json=payload(other_source, other_target), headers={"Idempotency-Key": "cross"}
            ).status_code
            == 404
        )
    for replacement in [{"from_note_id": other_source["id"]}, {"to_note_id": other_target["id"]}]:
        assert (
            client.post(
                path(tenant), json={**data, **replacement}, headers={"Idempotency-Key": "cross-ref"}
            ).status_code
            == 404
        )
    assert client.get(path(tenant, tenant["other"]) + "/relations").status_code == 404
    assert client.delete(path(tenant) + "/unknown").status_code == 404
    assert client.get(path(tenant), params={"note_id": "unknown"}).status_code == 404
    candidates = client.get(path(tenant) + "/candidates", params={"note_id": source["id"]}).json()[
        "items"
    ]
    assert candidates == [{"id": target["id"], "title": target["title"]}]


def test_database_enforces_scoped_edges_self_link_origin_and_uniqueness(
    tenant: dict[str, Any],
) -> None:
    source, target = setup_notes(tenant)
    with tenant["admin"].begin() as conn:
        other = write_note(conn, tenant["other"], tenant["other_user"], "Other", "", key="other")
    values = {
        "workspace_id": tenant["workspace"],
        "id": uid(),
        "from_note_id": source["id"],
        "to_note_id": target["id"],
        "relation_type": "related",
        "explanation": "",
        "created_by": tenant["user"],
        "created_at": now(),
    }
    for invalid in [
        {"to_note_id": other["id"]},
        {"from_note_id": other["id"]},
        {"to_note_id": source["id"]},
        {"relation_type": "verified"},
        {"origin": "generated"},
    ]:
        with pytest.raises(DBAPIError), tenant["engine"].begin() as conn:
            conn.execute(insert(note_links).values({**values, **invalid}))
    with tenant["engine"].begin() as conn:
        conn.execute(insert(note_links).values(values))
    with pytest.raises(DBAPIError), tenant["engine"].begin() as conn:
        conn.execute(insert(note_links).values({**values, "id": uid()}))


def test_concurrent_duplicate_creates_have_one_active_edge(tenant: dict[str, Any]) -> None:
    source, target = setup_notes(tenant)

    def create(key: str) -> str:
        with tenant["engine"].begin() as conn:
            link = create_connection(
                conn,
                tenant["user"],
                tenant["workspace"],
                source["id"],
                target["id"],
                Relation.RELATED,
                "Same intended relation",
                key,
            )
        return str(link["id"])

    with ThreadPoolExecutor(max_workers=2) as pool:
        first, second = list(pool.map(create, ["first", "second"]))
    assert first == second
    with tenant["engine"].connect() as conn:
        assert (
            conn.scalar(
                select(func.count())
                .select_from(note_links)
                .where(note_links.c.workspace_id == tenant["workspace"])
            )
            == 1
        )
        assert (
            conn.scalar(
                select(func.count())
                .select_from(note_link_creates)
                .where(note_link_creates.c.workspace_id == tenant["workspace"])
            )
            == 2
        )


def test_removal_cannot_be_undone_by_a_late_create_retry(tenant: dict[str, Any]) -> None:
    source, target = setup_notes(tenant)

    def create() -> dict[str, Any]:
        with tenant["engine"].begin() as conn:
            return create_connection(
                conn,
                tenant["user"],
                tenant["workspace"],
                source["id"],
                target["id"],
                Relation.EXTENDS,
                "A private explanation",
                "retry",
            )

    link = create()

    def retry() -> int:
        try:
            create()
            return 201
        except DomainError as exc:
            return exc.status

    def remove() -> None:
        with tenant["engine"].begin() as conn:
            remove_connection(conn, tenant["user"], tenant["workspace"], link["id"])

    with ThreadPoolExecutor(max_workers=2) as pool:
        retried, removed = pool.submit(retry), pool.submit(remove)
        assert retried.result() in {201, 410}
        removed.result()
    assert (
        tenant["client"].get(path(tenant), params={"note_id": source["id"]}).json()["items"] == []
    )
    assert retry() == 410


def test_pagination_candidates_and_cursors_are_scope_bound(tenant: dict[str, Any]) -> None:
    with tenant["engine"].begin() as conn:
        source = write_note(
            conn, tenant["workspace"], tenant["user"], "Source", "Private body", key="source"
        )
        for index in range(51):
            target = write_note(
                conn,
                tenant["workspace"],
                tenant["user"],
                f"Target {index}",
                "Private body",
                key=str(index),
            )
            create_connection(
                conn,
                tenant["user"],
                tenant["workspace"],
                source["id"],
                target["id"],
                Relation.RELATED,
                "",
                str(index),
            )
    client = tenant["client"]
    for suffix in ["", "/candidates"]:
        url = path(tenant) + suffix
        first = client.get(url, params={"note_id": source["id"]}).json()
        assert len(first["items"]) == 50 and first["has_more"] is True
        assert (
            len(
                client.get(
                    url, params={"note_id": source["id"], "cursor": first["next_cursor"]}
                ).json()["items"]
            )
            == 1
        )
        assert (
            client.get(
                url, params={"note_id": target["id"], "cursor": first["next_cursor"]}
            ).status_code
            == 400
        )
        assert (
            client.get(url, params={"note_id": source["id"], "cursor": "tampered"}).status_code
            == 400
        )
        other_url = path(tenant) + ("" if suffix else "/candidates")
        assert (
            client.get(
                other_url, params={"note_id": source["id"], "cursor": first["next_cursor"]}
            ).status_code
            == 400
        )
        if suffix:
            assert all(set(item) == {"id", "title"} for item in first["items"])


def test_membership_revocation_blocks_connections_and_origin_rejects_writes(
    tenant: dict[str, Any],
) -> None:
    source, target = setup_notes(tenant)
    client, data = tenant["client"], payload(source, target)
    link = client.post(path(tenant), json=data, headers={"Idempotency-Key": "revoke"}).json()
    assert (
        client.post(
            path(tenant),
            json=data,
            headers={"Origin": "https://untrusted.example", "Idempotency-Key": "csrf"},
        ).status_code
        == 403
    )
    assert (
        client.delete(
            path(tenant) + "/" + link["id"], headers={"Origin": "https://untrusted.example"}
        ).status_code
        == 403
    )
    with tenant["admin"].begin() as conn:
        conn.execute(
            update(memberships)
            .where(memberships.c.user_id == tenant["user"])
            .values(status="revoked")
        )
    for suffix in ["", "/candidates", "/relations"]:
        assert (
            client.get(path(tenant) + suffix, params={"note_id": source["id"]}).status_code == 404
        )
    assert (
        client.post(path(tenant), json=data, headers={"Idempotency-Key": "revoked"}).status_code
        == 404
    )
    assert client.delete(path(tenant) + "/" + link["id"]).status_code == 404
