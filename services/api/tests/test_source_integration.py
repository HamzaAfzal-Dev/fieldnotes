from typing import Any

from sqlalchemy import select

from fieldnotes.persistence.schema import source_links
from fieldnotes.retrieval.indexing import index_one
from tests.test_search import find, new_note
from tests.test_sources import base, remove, run, upload


def labels(tenant: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    client, url = tenant["client"], base(tenant)
    return client.post(url + "/collections", json={"name": "Architecture"}).json(), client.post(
        url + "/tags", json={"name": "Evidence"}
    ).json()


def assign(
    tenant: dict[str, Any], source: dict[str, Any], collection: dict[str, Any], tag: dict[str, Any]
) -> Any:
    client, url = tenant["client"], base(tenant) + "/sources/" + source["id"] + "/organization"
    current = client.get(url)
    return client.put(
        url,
        json={"collection_ids": [collection["id"]], "tag_ids": [tag["id"]]},
        headers={"If-Match": current.headers.get("etag", '"missing"')},
    )


def link(
    tenant: dict[str, Any],
    source: dict[str, Any],
    target: dict[str, Any],
    target_kind: str = "note",
    key: str = "link",
) -> Any:
    return tenant["client"].post(
        base(tenant) + "/source-links",
        json={
            "from_kind": "source",
            "from_id": source["id"],
            "to_kind": target_kind,
            "to_id": target["id"],
            "relation_type": "supports",
            "explanation": "My authored interpretation.",
        },
        headers={"Idempotency-Key": key},
    )


def test_source_organization_list_search_and_label_removal_revisions(
    tenant: dict[str, Any],
) -> None:
    source = upload(tenant, data=b"Shared durable lease source evidence.").json()
    assert run(tenant) and index_one(tenant["engine"], "source", tenant["workspace"])
    collection, tag = labels(tenant)
    saved = assign(tenant, source, collection, tag)
    assert saved.status_code == 200
    url, client = base(tenant), tenant["client"]
    listing = client.get(
        url + "/sources", params={"collection_id": collection["id"], "tag_id": tag["id"]}
    )
    assert [item["id"] for item in listing.json()["items"]] == [source["id"]]
    hit = find(
        tenant, "durable", filters={"collection_ids": [collection["id"]], "tag_ids": [tag["id"]]}
    ).json()["items"]
    assert len(hit) == 1 and hit[0]["target_id"] == source["id"]
    before = client.get(url + "/sources/" + source["id"]).json()
    assert before["current_revision_id"] == source["current_revision_id"]
    deleted = client.delete(
        url + "/tags/" + tag["id"], headers={"If-Match": '"' + tag["revision_id"] + '"'}
    )
    assert deleted.status_code == 204
    current = client.get(url + "/sources/" + source["id"] + "/organization").json()
    assert (
        current["tag_ids"] == []
        and current["metadata_revision"] != saved.json()["metadata_revision"]
    )
    assert (
        client.put(
            url + "/sources/" + source["id"] + "/organization",
            json={"collection_ids": [], "tag_ids": []},
            headers={"If-Match": saved.headers["etag"]},
        ).status_code
        == 412
    )
    assert (
        client.get(url + "/sources/" + source["id"]).json()["active_generation_id"]
        == before["active_generation_id"]
    )


def test_source_connections_directions_duplicates_removal_and_note_deletion(
    tenant: dict[str, Any],
) -> None:
    first = upload(tenant).json()
    second = upload(tenant, key="second", data=b"A second independent source.").json()
    note = new_note(tenant, "Authored interpretation", "My original authored body.")
    saved = link(tenant, first, note)
    assert saved.status_code == 201
    assert link(tenant, first, note).json()["id"] == saved.json()["id"]
    other = link(tenant, first, second, "source", "source-source")
    assert other.status_code == 201
    url, client = base(tenant) + "/source-links", tenant["client"]
    incoming = client.get(url, params={"kind": "note", "id": note["id"]}).json()["items"]
    assert incoming[0]["from_kind"] == "source" and incoming[0]["from_title"] == first["title"]
    assert (
        client.get(url, params={"kind": "source", "id": second["id"]}).json()["items"][0]["id"]
        == other.json()["id"]
    )
    assert client.delete(url + "/" + other.json()["id"]).status_code == 204
    assert link(tenant, first, second, "source", "source-source").status_code == 410
    assert (
        client.delete(
            base(tenant) + "/notes/" + note["id"],
            headers={"If-Match": '"' + note["revision_id"] + '"'},
        ).status_code
        == 202
    )
    assert client.get(url, params={"kind": "source", "id": first["id"]}).json()["items"] == []
    with tenant["engine"].connect() as conn:
        row = (
            conn.execute(select(source_links).where(source_links.c.id == saved.json()["id"]))
            .mappings()
            .one()
        )
        assert row["deleted_at"] is not None and row["explanation"] == ""


def test_source_deletion_removes_memberships_and_connection_explanation(
    tenant: dict[str, Any],
) -> None:
    from sqlalchemy import func

    from fieldnotes.persistence.schema import source_collections, source_tags

    source = upload(tenant).json()
    collection, tag = labels(tenant)
    assert assign(tenant, source, collection, tag).status_code == 200
    note = new_note(tenant, "Independent note")
    saved = link(tenant, source, note).json()
    remove(tenant, source)
    assert (
        tenant["client"]
        .get(base(tenant) + "/source-links", params={"kind": "note", "id": note["id"]})
        .json()["items"]
        == []
    )
    assert assign(tenant, source, collection, tag).status_code == 404
    assert link(tenant, source, note).status_code == 404
    with tenant["engine"].connect() as conn:
        for table in [source_collections, source_tags]:
            assert (
                conn.scalar(
                    select(func.count()).select_from(table).where(table.c.source_id == source["id"])
                )
                == 0
            )
        assert (
            conn.scalar(select(source_links.c.explanation).where(source_links.c.id == saved["id"]))
            == ""
        )
    assert run(tenant)


def test_authorization_invalid_scope_and_origin_on_each_new_route(tenant: dict[str, Any]) -> None:
    from sqlalchemy import update

    from fieldnotes.persistence.schema import memberships

    source = upload(tenant).json()
    note = new_note(tenant, "Scoped target")
    saved = link(tenant, source, note).json()
    client, url = tenant["client"], base(tenant)
    foreign = base(tenant, tenant["other"])
    for method, suffix, data in [
        ("GET", "/sources/" + source["id"] + "/organization", None),
        (
            "PUT",
            "/sources/" + source["id"] + "/organization",
            {"collection_ids": [], "tag_ids": []},
        ),
        ("GET", "/source-links/relations", None),
        ("GET", "/source-links?kind=source&id=" + source["id"], None),
        (
            "GET",
            "/source-links/candidates?kind=source&id=" + source["id"] + "&target_kind=note",
            None,
        ),
        (
            "POST",
            "/source-links",
            {
                "from_kind": "source",
                "from_id": source["id"],
                "to_kind": "note",
                "to_id": note["id"],
                "relation_type": "related",
            },
        ),
        ("DELETE", "/source-links/" + saved["id"], None),
    ]:
        response = client.request(
            method,
            foreign + suffix,
            json=data,
            headers={"If-Match": '"missing"', "Idempotency-Key": "foreign"},
        )
        assert response.status_code == 404
        assert "Scoped target" not in response.text
    for params in [{"collection_id": "missing"}, {"tag_id": "missing"}]:
        assert client.get(url + "/sources", params=params).status_code == 404
    assert (
        client.put(
            url + "/sources/" + source["id"] + "/organization",
            json={"collection_ids": [], "tag_ids": []},
        ).status_code
        == 428
    )
    assert (
        client.post(
            url + "/source-links", json={}, headers={"Origin": "https://untrusted.test"}
        ).status_code
        == 403
    )
    with tenant["admin"].begin() as conn:
        conn.execute(
            update(memberships)
            .where(memberships.c.workspace_id == tenant["workspace"])
            .values(status="revoked")
        )
    assert (
        client.get(url + "/source-links", params={"kind": "source", "id": source["id"]}).status_code
        == 404
    )


def test_foreign_memberships_link_constraints_and_immutable_tombstones(
    tenant: dict[str, Any],
) -> None:
    import pytest
    from sqlalchemy import insert, update
    from sqlalchemy.exc import DBAPIError

    from fieldnotes.domain.notes import write_note
    from fieldnotes.persistence.schema import source_collections, uid

    source = upload(tenant).json()
    with tenant["engine"].begin() as conn:
        foreign = write_note(
            conn, tenant["other"], tenant["other_user"], "Foreign note", "Private.", key="foreign"
        )
    assert link(tenant, source, foreign).status_code == 404
    collection = (
        tenant["client"].post(base(tenant) + "/collections", json={"name": "Local label"}).json()
    )
    with pytest.raises(DBAPIError), tenant["engine"].begin() as conn:
        conn.execute(
            insert(source_collections).values(
                workspace_id=tenant["other"], source_id=source["id"], collection_id=collection["id"]
            )
        )
    note = new_note(tenant, "Live target")
    saved = link(tenant, source, note).json()
    with tenant["engine"].connect() as conn:
        row = dict(
            conn.execute(select(source_links).where(source_links.c.id == saved["id"]))
            .mappings()
            .one()
        )
    for changes in [
        {"to_note_id": foreign["id"]},
        {"to_note_id": None},
        {"to_source_id": source["id"]},
        {"relation_type": "invented"},
        {"origin": "generated"},
    ]:
        with pytest.raises(DBAPIError), tenant["engine"].begin() as conn:
            conn.execute(insert(source_links).values(**(row | {"id": uid()} | changes)))
    assert tenant["client"].delete(base(tenant) + "/source-links/" + saved["id"]).status_code == 204
    with pytest.raises(DBAPIError), tenant["engine"].begin() as conn:
        conn.execute(
            update(source_links)
            .where(source_links.c.id == saved["id"])
            .values(deleted_at=None, explanation="Restore private words")
        )


def test_search_cursor_rechecks_source_memberships(tenant: dict[str, Any]) -> None:
    collection, tag = labels(tenant)
    for number in range(3):
        source = upload(
            tenant, key=f"source-{number}", data=b"Scoped durable source evidence."
        ).json()
        assert run(tenant) and index_one(tenant["engine"], "source", tenant["workspace"])
        assert assign(tenant, source, collection, tag).status_code == 200
    filters = {"types": ["source"], "collection_ids": [collection["id"]], "tag_ids": [tag["id"]]}
    first = find(tenant, "durable", filters=filters, limit=1).json()
    second = find(tenant, "durable", filters=filters, limit=1, cursor=first["next_cursor"]).json()[
        "items"
    ][0]
    client, url = (
        tenant["client"],
        base(tenant) + "/sources/" + second["target_id"] + "/organization",
    )
    etag = client.get(url).headers["etag"]
    assert (
        client.put(
            url, json={"collection_ids": [], "tag_ids": []}, headers={"If-Match": etag}
        ).status_code
        == 200
    )
    replay = find(tenant, "durable", filters=filters, limit=1, cursor=first["next_cursor"]).json()
    assert all(item["target_id"] != second["target_id"] for item in replay["items"])


def test_assignment_conflict_rollback_and_label_remove_race(tenant: dict[str, Any]) -> None:
    from concurrent.futures import ThreadPoolExecutor

    import pytest

    from fieldnotes.domain.access import DomainError
    from fieldnotes.domain.organization import remove_label, replace_organization

    source = upload(tenant).json()
    collection, tag = labels(tenant)
    current = (
        tenant["client"].get(base(tenant) + "/sources/" + source["id"] + "/organization").json()
    )
    expected = '"' + current["metadata_revision"] + '"'
    with pytest.raises(DomainError), tenant["engine"].begin() as conn:
        replace_organization(
            conn,
            tenant["user"],
            tenant["workspace"],
            source["id"],
            [collection["id"]],
            ["missing"],
            expected,
            "source",
        )
    assert (
        tenant["client"].get(base(tenant) + "/sources/" + source["id"] + "/organization").json()
        == current
    )

    def assign_or_remove(remove: bool) -> int:
        try:
            with tenant["engine"].begin() as conn:
                if remove:
                    remove_label(
                        conn,
                        tenant["user"],
                        tenant["workspace"],
                        "collections",
                        collection["id"],
                        '"' + collection["revision_id"] + '"',
                    )
                else:
                    replace_organization(
                        conn,
                        tenant["user"],
                        tenant["workspace"],
                        source["id"],
                        [collection["id"]],
                        [tag["id"]],
                        expected,
                        "source",
                    )
            return 200
        except DomainError as error:
            return error.status

    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = list(pool.map(assign_or_remove, [False, True]))
    assert statuses[1] == 200 and statuses[0] in [200, 404]
    assert (
        tenant["client"]
        .get(base(tenant) + "/sources/" + source["id"] + "/organization")
        .json()["collection_ids"]
        == []
    )


def test_concurrent_create_and_delete_race_cannot_restore_link(tenant: dict[str, Any]) -> None:
    import threading
    from concurrent.futures import ThreadPoolExecutor, TimeoutError

    import pytest

    from fieldnotes.domain.connections import Relation
    from fieldnotes.domain.source_links import create as create_link
    from fieldnotes.domain.sources import delete_source

    source = upload(tenant).json()
    note = new_note(tenant, "Independent note")

    def create() -> dict[str, Any]:
        with tenant["engine"].begin() as conn:
            return create_link(
                conn,
                tenant["user"],
                tenant["workspace"],
                "source",
                source["id"],
                "note",
                note["id"],
                Relation.SUPPORTS,
                "My authored interpretation.",
                "link",
            )

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: create(), range(2)))
    assert results[0]["id"] == results[1]["id"]
    held, release = threading.Event(), threading.Event()

    def holding_create() -> None:
        with tenant["engine"].begin() as conn:
            create_link(
                conn,
                tenant["user"],
                tenant["workspace"],
                "note",
                note["id"],
                "source",
                source["id"],
                Relation.RELATED,
                "Reverse authored explanation.",
                "reverse",
            )
            held.set()
            assert release.wait(5)

    def erase() -> None:
        with tenant["engine"].begin() as conn:
            delete_source(
                conn,
                tenant["user"],
                tenant["workspace"],
                source["id"],
                '"' + source["current_revision_id"] + '"',
            )

    with ThreadPoolExecutor(max_workers=2) as pool:
        pending = pool.submit(holding_create)
        assert held.wait(5)
        deleting = pool.submit(erase)
        try:
            with pytest.raises(TimeoutError):
                deleting.result(timeout=0.05)
        finally:
            release.set()
        pending.result(timeout=5)
        deleting.result(timeout=5)
    assert link(tenant, source, note).status_code == 404
    with tenant["engine"].connect() as conn:
        rows = (
            conn.execute(
                select(source_links).where(source_links.c.workspace_id == tenant["workspace"])
            )
            .mappings()
            .all()
        )
        assert all(row["explanation"] == "" and row["deleted_at"] for row in rows)


def test_scoped_source_pages_and_connection_candidates(tenant: dict[str, Any]) -> None:
    from fieldnotes.domain.notes import write_note

    collection, tag = labels(tenant)
    url, client = base(tenant), tenant["client"]
    for number in range(51):
        source = upload(
            tenant, key=f"paged-{number}", data=f"Synthetic source {number}.".encode()
        ).json()
        # Processing is unnecessary for organization/relationships; cancel to release admission.
        assert client.post(url + "/jobs/" + source["job_id"] + "/cancel").status_code == 202
        assert assign(tenant, source, collection, tag).status_code == 200
    page = client.get(url + "/sources", params={"collection_id": collection["id"]}).json()
    assert len(page["items"]) == 50 and page["has_more"]
    cursor = page["next_cursor"]
    assert client.get(url + "/sources", params={"cursor": cursor}).status_code == 400
    assert (
        len(
            client.get(
                url + "/sources", params={"collection_id": collection["id"], "cursor": cursor}
            ).json()["items"]
        )
        == 1
    )
    with tenant["engine"].begin() as conn:
        for number in range(51):
            write_note(
                conn,
                tenant["workspace"],
                tenant["user"],
                f"Candidate {number}",
                "Private note body.",
                key=f"candidate-{number}",
            )
    params = {"kind": "source", "id": source["id"], "target_kind": "note"}
    choices = client.get(url + "/source-links/candidates", params=params).json()
    assert len(choices["items"]) == 50 and all(
        set(item) == {"id", "title"} for item in choices["items"]
    )
    assert (
        len(
            client.get(
                url + "/source-links/candidates", params=params | {"cursor": choices["next_cursor"]}
            ).json()["items"]
        )
        == 1
    )
    assert (
        client.get(
            url + "/source-links/candidates",
            params=params | {"target_kind": "source", "cursor": choices["next_cursor"]},
        ).status_code
        == 400
    )

    from fieldnotes.domain.connections import Relation
    from fieldnotes.domain.source_links import create as create_link

    tail = client.get(
        url + "/source-links/candidates", params=params | {"cursor": choices["next_cursor"]}
    ).json()["items"][0]
    with tenant["engine"].begin() as conn:
        for choice in choices["items"]:
            create_link(
                conn,
                tenant["user"],
                tenant["workspace"],
                "source",
                source["id"],
                "note",
                choice["id"],
                Relation.RELATED,
                "Authored link.",
                "link-" + choice["id"],
            )
        create_link(
            conn,
            tenant["user"],
            tenant["workspace"],
            "source",
            source["id"],
            "note",
            tail["id"],
            Relation.RELATED,
            "Authored link.",
            "last-link",
        )
    links = client.get(url + "/source-links", params={"kind": "source", "id": source["id"]}).json()
    assert len(links["items"]) == 50 and links["has_more"]
    assert (
        len(
            client.get(
                url + "/source-links",
                params={"kind": "source", "id": source["id"], "cursor": links["next_cursor"]},
            ).json()["items"]
        )
        == 1
    )
    assert (
        client.get(
            url + "/source-links",
            params={"kind": "note", "id": tail["id"], "cursor": links["next_cursor"]},
        ).status_code
        == 400
    )
