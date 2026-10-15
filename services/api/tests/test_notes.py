from concurrent.futures import ThreadPoolExecutor
from typing import Any

import pytest
from sqlalchemy import func, insert, select, text, update
from sqlalchemy.exc import DBAPIError

from fieldnotes.domain.notes import DomainError, write_note
from fieldnotes.persistence.schema import memberships, notes, now, revisions, sessions

PAYLOAD = {"title": "A synthetic note", "markdown_body": "A thought in Unicode: café, 学習."}


def test_durable_save_revision_and_preconditions(tenant: dict[str, Any]) -> None:
    client = tenant["client"]
    base = f"/api/v1/workspaces/{tenant['workspace']}/notes"
    created = client.post(base, json=PAYLOAD, headers={"Idempotency-Key": "create-1"})
    assert created.status_code == 201
    assert (
        client.post(base, json=PAYLOAD, headers={"Idempotency-Key": "create-1"}).json()
        == created.json()
    )
    assert (
        client.post(
            base, json={**PAYLOAD, "title": "Other"}, headers={"Idempotency-Key": "create-1"}
        ).status_code
        == 409
    )
    target = base + "/" + created.json()["id"]
    assert client.put(target, json=PAYLOAD).status_code == 428
    assert client.put(target, json=PAYLOAD, headers={"If-Match": '"stale"'}).status_code == 412
    saved = client.put(
        target,
        json={**PAYLOAD, "title": "New thought"},
        headers={"If-Match": created.headers["etag"]},
    )
    assert saved.status_code == 200
    assert saved.json()["revision_number"] == 2
    assert client.get(target).json()["title"] == "New thought"
    with tenant["engine"].connect() as conn:
        old = (
            conn.execute(select(revisions).where(revisions.c.id == created.json()["revision_id"]))
            .mappings()
            .one()
        )
        assert old["markdown_body"] == PAYLOAD["markdown_body"]
        assert old["title"] == PAYLOAD["title"]
    assert (
        client.put(target, json=PAYLOAD, headers={"If-Match": created.headers["etag"]}).status_code
        == 412
    )


def test_workspace_denial_and_forwarded_identity(tenant: dict[str, Any]) -> None:
    client = tenant["client"]
    with tenant["admin"].begin() as conn:
        other_note = write_note(
            conn, tenant["other"], tenant["other_user"], "Private", "Secret", key="other"
        )
    for workspace in [tenant["other"], tenant["workspace"]]:
        base = f"/api/v1/workspaces/{workspace}/notes"
        target = base + "/" + other_note["id"]
        assert client.get(target).status_code == 404
        assert client.put(target, json=PAYLOAD, headers={"If-Match": '"x"'}).status_code == 404
    other_base = f"/api/v1/workspaces/{tenant['other']}/notes"
    assert (
        client.get(other_base, headers={"X-Forwarded-User": tenant["other_user"]}).status_code
        == 404
    )
    assert (
        client.post(other_base, json=PAYLOAD, headers={"Idempotency-Key": "x"}).status_code == 404
    )
    assert client.get(f"/api/v1/workspaces/{tenant['workspace']}/notes").json()["items"] == []


def test_real_concurrent_writes_have_one_winner(tenant: dict[str, Any]) -> None:
    engine = tenant["engine"]
    with engine.begin() as conn:
        note = write_note(conn, tenant["workspace"], tenant["user"], "Initial", "", key="race")

    def save(title: str) -> int:
        try:
            with engine.begin() as conn:
                write_note(
                    conn,
                    tenant["workspace"],
                    tenant["user"],
                    title,
                    "Draft",
                    note_id=note["id"],
                    expected=f'"{note["revision_id"]}"',
                )
            return 200
        except DomainError as exc:
            return exc.status

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(save, ["First", "Second"])) == [200, 412]
    with engine.connect() as conn:
        assert (
            conn.scalar(
                select(func.count()).select_from(revisions).where(revisions.c.note_id == note["id"])
            )
            == 2
        )


def test_database_constraints_and_unprivileged_role(tenant: dict[str, Any]) -> None:
    engine = tenant["engine"]
    with engine.begin() as conn:
        assert (
            conn.scalar(text("SELECT rolsuper FROM pg_roles WHERE rolname = current_user")) is False
        )
        assert (
            conn.scalar(
                text("SELECT tableowner = current_user FROM pg_tables WHERE tablename = 'notes'")
            )
            is False
        )
        note = write_note(conn, tenant["workspace"], tenant["user"], "One", "Body", key="immutable")
    with pytest.raises(DBAPIError), engine.begin() as conn:
        conn.execute(
            update(revisions)
            .where(revisions.c.id == note["revision_id"])
            .values(markdown_body="Overwrite")
        )
    with pytest.raises(DBAPIError), engine.begin() as conn:
        conn.execute(
            insert(revisions).values(
                workspace_id=tenant["other"],
                note_id=note["id"],
                id="bad",
                revision_number=5,
                title="Invalid",
                markdown_body="",
                body_sha256="0" * 64,
                created_by=tenant["user"],
                created_at=now(),
            )
        )
    with pytest.raises(DBAPIError), engine.begin() as conn:
        conn.execute(
            update(notes)
            .where(notes.c.workspace_id == tenant["workspace"])
            .values(current_revision_id="missing")
        )


def test_origin_logout_expiry_revocation_and_validation(tenant: dict[str, Any]) -> None:
    client = tenant["client"]
    base = f"/api/v1/workspaces/{tenant['workspace']}/notes"
    assert (
        client.post(base, json=PAYLOAD, headers={"Origin": "https://untrusted.example"}).status_code
        == 403
    )
    assert client.post(base, content=b"x" * 1_000_001).status_code == 413
    assert client.post(base, json={**PAYLOAD, "workspace_id": "injected"}).status_code == 422
    assert client.get(base).headers["cache-control"] == "private, no-store"
    assert client.post("/api/v1/auth/local").status_code == 404
    with tenant["admin"].begin() as conn:
        conn.execute(
            update(memberships)
            .where(memberships.c.user_id == tenant["user"])
            .values(status="revoked")
        )
    assert client.get(base).status_code == 404
    with tenant["admin"].begin() as conn:
        conn.execute(
            update(memberships)
            .where(memberships.c.user_id == tenant["user"])
            .values(status="active")
        )
        conn.execute(
            update(sessions).where(sessions.c.id == tenant["sid"]).values(expires_at=now())
        )
    assert client.get(base).status_code == 401


def test_logout_rejects_replayed_session(tenant: dict[str, Any]) -> None:
    client = tenant["client"]
    assert client.post("/api/v1/auth/logout").status_code == 200
    client.cookies.set("fieldnotes_session", tenant["cookie"])
    assert client.get("/api/v1/me").status_code == 401


def test_scoped_paging_and_cursor_tampering(tenant: dict[str, Any]) -> None:
    with tenant["engine"].begin() as conn:
        for index in range(51):
            write_note(
                conn, tenant["workspace"], tenant["user"], f"Note {index}", "", key=str(index)
            )
    base = f"/api/v1/workspaces/{tenant['workspace']}/notes"
    first = tenant["client"].get(base).json()
    assert len(first["items"]) == 50 and first["has_more"] is True
    second = tenant["client"].get(base, params={"cursor": first["next_cursor"]}).json()
    assert len(second["items"]) == 1 and second["has_more"] is False
    assert second["items"][0]["id"] not in {note["id"] for note in first["items"]}
    assert tenant["client"].get(base, params={"cursor": "tampered"}).status_code == 400
    # Grant this actor membership in a second space to test cursor binding beyond authorization.
    with tenant["admin"].begin() as conn:
        conn.execute(
            insert(memberships).values(workspace_id=tenant["other"], user_id=tenant["user"])
        )
    other = f"/api/v1/workspaces/{tenant['other']}/notes"
    assert tenant["client"].get(other, params={"cursor": first["next_cursor"]}).status_code == 400


def test_chunked_body_limit_and_private_validation_errors(tenant: dict[str, Any]) -> None:
    base = f"/api/v1/workspaces/{tenant['workspace']}/notes"
    response = tenant["client"].post(
        base,
        content=(b"x" * 100_000 for _ in range(11)),
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == 413
    response = tenant["client"].post(base, json={"title": "private-sentinel", "markdown_body": 7})
    assert response.status_code == 422
    assert "private-sentinel" not in response.text
