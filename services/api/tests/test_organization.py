from concurrent.futures import ThreadPoolExecutor
from typing import Any

import pytest
from sqlalchemy import insert, select
from sqlalchemy.exc import DBAPIError

from fieldnotes.domain.access import DomainError
from fieldnotes.domain.notes import write_note
from fieldnotes.domain.organization import (
    Kind,
    remove_label,
    replace_organization,
    tables,
    write_label,
)
from fieldnotes.persistence.schema import note_collections, revisions


def base(tenant: dict[str, Any]) -> str:
    return f"/api/v1/workspaces/{tenant['workspace']}"


def new_note(tenant: dict[str, Any]) -> dict[str, Any]:
    response = tenant["client"].post(
        base(tenant) + "/notes",
        json={"title": "Draft", "markdown_body": "Keep these words."},
        headers={"Idempotency-Key": "organization-note"},
    )
    assert response.status_code == 201
    return dict(response.json())


@pytest.mark.parametrize("kind", ["collections", "tags"])
def test_label_lifecycle_normalization_and_revision_preconditions(
    tenant: dict[str, Any], kind: Kind
) -> None:
    client = tenant["client"]
    path = base(tenant) + "/" + kind
    created = client.post(path, json={"name": "  Café   notes  "})
    assert created.status_code == 201 and created.json()["name"] == "Café notes"
    assert client.post(path, json={"name": "CAFE\u0301 notes"}).status_code == 409
    target = path + "/" + created.json()["id"]
    assert client.patch(target, json={"name": "New"}).status_code == 428
    assert client.delete(target).status_code == 428
    changed = client.patch(
        target, json={"name": "A new thread"}, headers={"If-Match": created.headers["etag"]}
    )
    assert changed.status_code == 200
    assert client.get(target).json()["name"] == "A new thread"
    assert (
        client.patch(
            target, json={"name": "Stale"}, headers={"If-Match": created.headers["etag"]}
        ).status_code
        == 412
    )
    assert client.delete(target, headers={"If-Match": created.headers["etag"]}).status_code == 412
    assert client.delete(target, headers={"If-Match": changed.headers["etag"]}).status_code == 204
    assert client.get(path).json()["items"] == []
    assert client.get(target).status_code == 404
    assert client.post(path, json={"name": "  "}).status_code == 422
    assert (
        client.post(path, json={"name": "valid", "workspace_id": tenant["other"]}).status_code
        == 422
    )


def test_assignments_preserve_note_history_and_independent_body_saves(
    tenant: dict[str, Any],
) -> None:
    client = tenant["client"]
    note = new_note(tenant)
    collection = client.post(base(tenant) + "/collections", json={"name": "Reading"}).json()
    tag = client.post(base(tenant) + "/tags", json={"name": "Evidence"}).json()
    target = base(tenant) + "/notes/" + note["id"]
    organization = target + "/organization"
    payload = {"collection_ids": [collection["id"]], "tag_ids": [tag["id"]]}
    assert client.put(organization, json=payload).status_code == 428
    saved = client.put(
        organization, json=payload, headers={"If-Match": '"' + note["metadata_revision"] + '"'}
    )
    assert saved.status_code == 200
    assert saved.json()["metadata_revision"] != note["metadata_revision"]
    assert client.get(target).json()["revision_id"] == note["revision_id"]
    stale = client.put(
        organization,
        json={"collection_ids": [], "tag_ids": []},
        headers={"If-Match": '"' + note["metadata_revision"] + '"'},
    )
    assert stale.status_code == 412
    body_saved = client.put(
        target,
        json={"title": "Draft", "markdown_body": "A later thought."},
        headers={"If-Match": '"' + note["revision_id"] + '"'},
    )
    assert body_saved.status_code == 200
    assert body_saved.json()["collection_ids"] == [collection["id"]]
    assert body_saved.json()["tag_ids"] == [tag["id"]]
    assert body_saved.json()["metadata_revision"] == saved.json()["metadata_revision"]
    assert (
        client.get(
            base(tenant) + "/notes", params={"collection_id": collection["id"], "tag_id": tag["id"]}
        ).json()["items"][0]["id"]
        == note["id"]
    )
    assert (
        client.delete(
            base(tenant) + "/collections/" + collection["id"],
            headers={"If-Match": '"' + collection["revision_id"] + '"'},
        ).status_code
        == 204
    )
    after = client.get(target).json()
    assert after["collection_ids"] == [] and after["tag_ids"] == [tag["id"]]
    assert after["revision_id"] == body_saved.json()["revision_id"]
    assert after["markdown_body"] == "A later thought."
    assert after["metadata_revision"] != saved.json()["metadata_revision"]
    assert (
        client.put(
            organization, json=payload, headers={"If-Match": saved.headers["etag"]}
        ).status_code
        == 412
    )
    with tenant["engine"].connect() as conn:
        history = (
            conn.execute(select(revisions.c.markdown_body).where(revisions.c.note_id == note["id"]))
            .scalars()
            .all()
        )
        assert sorted(history) == ["A later thought.", "Keep these words."]


@pytest.mark.parametrize("kind", ["collections", "tags"])
def test_cross_workspace_denial_for_every_organization_boundary(
    tenant: dict[str, Any], kind: Kind
) -> None:
    client = tenant["client"]
    note = new_note(tenant)
    with tenant["admin"].begin() as conn:
        other_label = write_label(
            conn, tenant["other_user"], tenant["other"], kind, "Other workspace"
        )
        other_note = write_note(
            conn, tenant["other"], tenant["other_user"], "Private", "Secret", key="other"
        )
    for workspace in [tenant["workspace"], tenant["other"]]:
        path = f"/api/v1/workspaces/{workspace}/{kind}/{other_label['id']}"
        assert client.get(path).status_code == 404
        assert (
            client.patch(path, json={"name": "Intrusion"}, headers={"If-Match": '"x"'}).status_code
            == 404
        )
        assert client.delete(path, headers={"If-Match": '"x"'}).status_code == 404
        org = f"/api/v1/workspaces/{workspace}/notes/{other_note['id']}/organization"
        assert client.get(org).status_code == 404
        assert (
            client.put(
                org, json={"collection_ids": [], "tag_ids": []}, headers={"If-Match": '"x"'}
            ).status_code
            == 404
        )
    other_base = f"/api/v1/workspaces/{tenant['other']}/{kind}"
    assert client.get(other_base).status_code == 404
    assert client.post(other_base, json={"name": "Intrusion"}).status_code == 404
    payload = {"collection_ids": [], "tag_ids": []}
    payload["collection_ids" if kind == "collections" else "tag_ids"] = [other_label["id"]]
    target = base(tenant) + "/notes/" + note["id"] + "/organization"
    assert (
        client.put(
            target, json=payload, headers={"If-Match": '"' + note["metadata_revision"] + '"'}
        ).status_code
        == 404
    )
    assert client.get(target).json()["metadata_revision"] == note["metadata_revision"]
    assert (
        client.get(
            base(tenant) + "/notes",
            params={"collection_id" if kind == "collections" else "tag_id": other_label["id"]},
        ).status_code
        == 404
    )
    _, associations, key = tables(kind)
    with pytest.raises(DBAPIError), tenant["engine"].begin() as conn:
        conn.execute(
            insert(associations).values(
                {"workspace_id": tenant["workspace"], "note_id": note["id"], key: other_label["id"]}
            )
        )


def test_atomic_assignment_validation_preserves_old_selection(tenant: dict[str, Any]) -> None:
    client = tenant["client"]
    note = new_note(tenant)
    collection = client.post(base(tenant) + "/collections", json={"name": "Valid"}).json()
    path = base(tenant) + "/notes/" + note["id"] + "/organization"
    first = client.put(
        path,
        json={"collection_ids": [collection["id"]], "tag_ids": []},
        headers={"If-Match": '"' + note["metadata_revision"] + '"'},
    )
    assert first.status_code == 200
    invalid = client.put(
        path,
        json={"collection_ids": [], "tag_ids": ["missing"]},
        headers={"If-Match": first.headers["etag"]},
    )
    assert invalid.status_code == 404
    assert client.get(path).json() == first.json()
    assert (
        client.put(
            path,
            json={"collection_ids": [collection["id"], collection["id"]], "tag_ids": []},
            headers={"If-Match": first.headers["etag"]},
        ).status_code
        == 422
    )
    assert (
        client.put(
            path,
            json={"collection_ids": ["a"] * 51, "tag_ids": []},
            headers={"If-Match": first.headers["etag"]},
        ).status_code
        == 422
    )


def test_concurrent_assignments_reject_the_losing_selection(tenant: dict[str, Any]) -> None:
    note = new_note(tenant)

    def save(unused: int) -> int:
        try:
            with tenant["engine"].begin() as conn:
                replace_organization(
                    conn,
                    tenant["user"],
                    tenant["workspace"],
                    note["id"],
                    [],
                    [],
                    '"' + note["metadata_revision"] + '"',
                )
            return 200
        except DomainError as exc:
            return exc.status

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(save, [1, 2])) == [200, 412]


def test_label_removal_wins_over_concurrent_assignment(tenant: dict[str, Any]) -> None:
    note = new_note(tenant)
    with tenant["engine"].begin() as conn:
        label = write_label(conn, tenant["user"], tenant["workspace"], "collections", "Race")

    def assign() -> int:
        try:
            with tenant["engine"].begin() as conn:
                replace_organization(
                    conn,
                    tenant["user"],
                    tenant["workspace"],
                    note["id"],
                    [label["id"]],
                    [],
                    '"' + note["metadata_revision"] + '"',
                )
            return 200
        except DomainError as exc:
            return exc.status

    def remove() -> None:
        with tenant["engine"].begin() as conn:
            remove_label(
                conn,
                tenant["user"],
                tenant["workspace"],
                "collections",
                label["id"],
                '"' + label["revision_id"] + '"',
            )

    with ThreadPoolExecutor(max_workers=2) as pool:
        assigned, removed = pool.submit(assign), pool.submit(remove)
        assert assigned.result() in {200, 404}
        removed.result()
    with tenant["engine"].connect() as conn:
        assert (
            conn.execute(
                select(note_collections).where(note_collections.c.note_id == note["id"])
            ).first()
            is None
        )
    assert (
        tenant["client"].get(base(tenant) + "/notes/" + note["id"]).json()["markdown_body"]
        == "Keep these words."
    )


def test_label_paging_and_filter_bound_note_cursors(tenant: dict[str, Any]) -> None:
    client = tenant["client"]
    with tenant["engine"].begin() as conn:
        labels = [
            write_label(conn, tenant["user"], tenant["workspace"], "collections", f"Collection {i}")
            for i in range(51)
        ]
        for i in range(51):
            note = write_note(
                conn, tenant["workspace"], tenant["user"], f"Note {i}", "", key=f"filter-{i}"
            )
            replace_organization(
                conn,
                tenant["user"],
                tenant["workspace"],
                note["id"],
                [labels[0]["id"]],
                [],
                '"' + note["metadata_revision"] + '"',
            )
    first = client.get(base(tenant) + "/collections").json()
    assert len(first["items"]) == 50
    assert (
        len(
            client.get(
                base(tenant) + "/collections", params={"cursor": first["next_cursor"]}
            ).json()["items"]
        )
        == 1
    )
    assert (
        client.get(base(tenant) + "/tags", params={"cursor": first["next_cursor"]}).status_code
        == 400
    )
    params = {"collection_id": labels[0]["id"]}
    first = client.get(base(tenant) + "/notes", params=params).json()
    assert len(first["items"]) == 50
    assert (
        len(
            client.get(
                base(tenant) + "/notes", params={**params, "cursor": first["next_cursor"]}
            ).json()["items"]
        )
        == 1
    )
    assert (
        client.get(
            base(tenant) + "/notes",
            params={"collection_id": labels[1]["id"], "cursor": first["next_cursor"]},
        ).status_code
        == 400
    )
