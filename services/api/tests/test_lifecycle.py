"""Real persistence checks for portability, archive revocation and account erasure."""

import hashlib
import io
import json
import zipfile
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Event
from typing import Any

import pytest
from sqlalchemy import func, select, update
from sqlalchemy.exc import DBAPIError

from fieldnotes.domain import lifecycle
from fieldnotes.domain.access import DomainError
from fieldnotes.domain.deletions import cleanup_one
from fieldnotes.domain.identity import establish_session, provision, set_access
from fieldnotes.ingestion.jobs import process_one
from fieldnotes.persistence import schema as s
from fieldnotes.providers.blobs import LocalBlobStore
from tests.test_annotations import create as annotation
from tests.test_annotations import setup as annotated_source
from tests.test_search import new_note
from tests.test_source_replacement import replace
from tests.test_sources import base, remove, run, upload


def request(t: Any, key: str = "portable") -> Any:
    return t["client"].post(
        base(t) + "/exports", json={"consent": True}, headers={"Idempotency-Key": key}
    )


def build(t: Any) -> dict[str, Any]:
    response = request(t)
    assert response.status_code == 202, response.text
    assert lifecycle.export_one(t["engine"], t["settings"], t["workspace"])
    return t["client"].get(base(t) + "/exports/" + response.json()["id"]).json()


def download(t: Any, job: Any) -> Any:
    return t["client"].get(base(t) + "/exports/" + job["id"] + "/download")


def drain(t: Any) -> None:
    for _ in range(30):
        worked = lifecycle.export_one(t["engine"], t["settings"], t["workspace"])
        worked = cleanup_one(t["engine"], t["workspace"]) or worked
        worked = process_one(t["engine"], t["store"], t["settings"], t["workspace"]) or worked
        worked = lifecycle.erasure_one(t["engine"], t["settings"], t["workspace"]) or worked
        if not worked:
            return
    raise AssertionError("Cleanup did not settle")


def test_portable_archive_preserves_revisions_originals_and_quote_provenance(tenant: Any) -> None:
    t = tenant
    source, payload = annotated_source(t)
    note = new_note(t, "Authored <script>title</script>", "# My words\nCafé 学習.")
    saved = annotation(t, payload | {"note_id": note["id"]}).json()
    response = t["client"].put(
        base(t) + "/notes/" + note["id"],
        json={"title": "Revised", "markdown_body": "# Revised body"},
        headers={"If-Match": f'"{note["revision_id"]}"'},
    )
    assert response.status_code == 200
    assert (
        replace(t, source, data=b"Second immutable original", filename="second.txt").status_code
        == 202
    )
    assert run(t)
    job = build(t)
    assert job["status"] == "ready"
    response = download(t, job)
    assert response.status_code == 200
    assert response.headers["cache-control"] == "private, no-store"
    assert hashlib.sha256(response.content).hexdigest() == job["sha256"]
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        manifest = json.loads(archive.read("manifest.json"))
        assert manifest["schema_version"] == "fieldnotes.export.v1"
        assert set(archive.namelist()) == {"manifest.json", *(f["path"] for f in manifest["files"])}
        for item in manifest["files"]:
            body = archive.read(item["path"])
            assert (
                len(body) == item["byte_count"]
                and hashlib.sha256(body).hexdigest() == item["sha256"]
            )
            assert not item["path"].startswith("/") and ".." not in item["path"].split("/")
        tables = json.loads(archive.read("workspace.json"))["tables"]
        assert len(tables["note_revisions"]) == len(tables["source_revisions"]) == 2
        assert len(tables["source_generations"]) == 2
        quote = next(a for a in tables["annotations"] if a["id"] == saved["id"])
        generation = next(
            g for g in tables["source_generations"] if g["id"] == quote["generation_id"]
        )
        assert (
            generation["canonical_text"][quote["start_char"] : quote["end_char"]]
            == quote["exact_quote"]
        )
        assert quote["commentary"] == payload["commentary"]
        for rev in tables["note_revisions"]:
            assert (
                archive.read(rev["markdown_path"]).decode() == rev["markdown_body"]
                and rev["origin"] == "authored"
            )
        for rev in tables["source_revisions"]:
            assert (
                hashlib.sha256(archive.read(rev["original_path"])).hexdigest()
                == rev["original_sha256"]
            )
            assert "original_blob_id" not in rev
        assert not {"sessions", "memberships", "source_embeddings"} & set(tables)
    assert request(t).json()["id"] == job["id"]


@pytest.mark.parametrize("ready", [False, True])
@pytest.mark.parametrize("reason", ["note", "source", "membership"])
def test_erasure_and_revocation_disable_archives_before_private_cleanup(
    tenant: Any, ready: bool, reason: str
) -> None:
    t = tenant
    note = new_note(t, "Portable", "Private text")
    source = upload(t).json()
    job = build(t) if ready else request(t).json()
    with t["engine"].connect() as conn:
        blob = conn.scalar(select(s.exports.c.blob_id).where(s.exports.c.id == job["id"]))
    if reason == "note":
        assert (
            t["client"]
            .delete(
                base(t) + "/notes/" + note["id"], headers={"If-Match": f'"{note["revision_id"]}"'}
            )
            .status_code
            == 202
        )
    elif reason == "source":
        remove(t, source)
    else:
        with t["admin"].begin() as conn:
            conn.execute(
                update(s.memberships)
                .where(s.memberships.c.workspace_id == t["workspace"])
                .values(status="revoked")
            )
    assert download(t, job).status_code in {404, 410}
    assert lifecycle.export_one(t["engine"], t["settings"], t["workspace"])
    assert not lifecycle.archive_store(t["settings"]).path(t["workspace"], blob).exists()


def test_scope_recent_sign_in_expiry_origin_and_export_quota(tenant: Any) -> None:
    t = tenant
    assert t["client"].get(base(t, t["other"]) + "/settings").status_code == 404
    assert (
        t["client"]
        .post(
            base(t, t["other"]) + "/exports",
            json={"consent": True},
            headers={"Idempotency-Key": "foreign"},
        )
        .status_code
        == 404
    )
    assert t["client"].post(base(t) + "/exports", json={"consent": False}).status_code == 422
    assert t["client"].post(base(t) + "/exports", json={"consent": True}).status_code == 400
    assert (
        t["client"]
        .post(
            base(t) + "/exports",
            json={"consent": True},
            headers={"Origin": "https://wrong.invalid"},
        )
        .status_code
        == 403
    )
    job = build(t)
    assert (
        t["client"].get(base(t, t["other"]) + "/exports/" + job["id"] + "/download").status_code
        == 404
    )
    with t["admin"].begin() as conn:
        conn.execute(
            update(s.sessions)
            .where(s.sessions.c.id == t["sid"])
            .values(authenticated_at=s.now() - timedelta(minutes=16))
        )
    assert download(t, job).status_code == 401 and request(t, "old").status_code == 401
    with t["admin"].begin() as conn:
        conn.execute(
            update(s.sessions).where(s.sessions.c.id == t["sid"]).values(authenticated_at=s.now())
        )
        conn.execute(
            update(s.exports)
            .where(s.exports.c.id == job["id"])
            .values(expires_at=s.now() - timedelta(seconds=1))
        )
    assert download(t, job).status_code == 410
    assert lifecycle.export_one(t["engine"], t["settings"], t["workspace"])
    for n in range(3):
        assert request(t, str(n)).status_code == 202
    assert request(t, "fourth").status_code == 429 and request(t, "0").status_code == 202


def test_crash_after_fsync_rolls_back_and_retry_replaces_owned_object(
    tenant: Any, monkeypatch: Any
) -> None:
    t = tenant
    job = request(t).json()
    original = LocalBlobStore.put

    def interrupted(store: Any, *args: Any) -> None:
        original(store, *args)
        raise RuntimeError("synthetic crash after fsync")

    monkeypatch.setattr(LocalBlobStore, "put", interrupted)
    with pytest.raises(RuntimeError):
        lifecycle.export_one(t["engine"], t["settings"], t["workspace"])
    assert t["client"].get(base(t) + "/exports/" + job["id"]).json()["status"] == "queued"
    monkeypatch.setattr(LocalBlobStore, "put", original)
    assert lifecycle.export_one(t["engine"], t["settings"], t["workspace"])
    assert download(t, job).status_code == 200


def test_delete_during_build_cannot_publish_a_usable_archive(tenant: Any, monkeypatch: Any) -> None:
    t = tenant
    note = new_note(t, "Race", "Private race text")
    job = request(t).json()
    entered, release = Event(), Event()
    original = lifecycle.build_archive

    def building(*args: Any) -> bytes:
        entered.set()
        assert release.wait(5)
        return original(*args)

    monkeypatch.setattr(lifecycle, "build_archive", building)
    with ThreadPoolExecutor(max_workers=2) as pool:
        worker = pool.submit(lifecycle.export_one, t["engine"], t["settings"], t["workspace"])
        assert entered.wait(5)
        removal = pool.submit(
            t["client"].delete,
            base(t) + "/notes/" + note["id"],
            headers={"If-Match": f'"{note["revision_id"]}"'},
        )
        release.set()
        assert worker.result(10) and removal.result(10).status_code == 202
    assert download(t, job).status_code == 410


@pytest.mark.parametrize("account", [False, True])
def test_erasure_removes_visibility_and_content_and_blocks_restore(
    tenant: Any, account: bool
) -> None:
    t = tenant
    note = new_note(t, "Erase", "Body must disappear")
    source, payload = annotated_source(t)
    annotation(t, payload)
    build(t)
    path = "/api/v1/account/erase" if account else base(t) + "/erase"
    confirmation = "DELETE MY ACCOUNT" if account else "Test"
    assert t["client"].post(path, json={"confirmation": "wrong"}).status_code == 422
    assert (
        t["client"].post(base(t, t["other"]) + "/erase", json={"confirmation": "Test"}).status_code
        == 404
    )
    response = t["client"].post(path, json={"confirmation": confirmation})
    assert response.status_code == 202, response.text
    assert t["client"].get(base(t) + "/notes/" + note["id"]).status_code == 404
    assert t["client"].get(base(t) + "/sources/" + source["id"] + "/download").status_code == 404
    assert (
        t["client"]
        .post(
            base(t) + "/notes",
            json={"title": "Late", "markdown_body": "Late"},
            headers={"Idempotency-Key": "late"},
        )
        .status_code
        == 404
    )
    assert t["client"].post(path, json={"confirmation": confirmation}).status_code == 202
    drain(t)
    receipt = t["client"].get("/api/v1/account/erasure").json()
    assert receipt["workspaces"][0]["status"] == "complete"
    if account:
        assert receipt["account"]["status"] == "complete"
        with t["engine"].begin() as conn, pytest.raises(DomainError):
            establish_session(conn, t["user"], None)
        with t["engine"].begin() as conn, pytest.raises(DomainError):
            provision(conn, "test", t["user"], "Restored", "New")
    with t["engine"].begin() as conn, pytest.raises(DomainError):
        set_access(conn, "test", t["user"], True)
    with pytest.raises(DBAPIError), t["engine"].begin() as conn:
        conn.execute(
            update(s.memberships)
            .where(s.memberships.c.workspace_id == t["workspace"])
            .values(status="active")
        )
    with t["engine"].connect() as conn:
        for table in (
            s.revisions,
            s.source_revisions,
            s.source_generations,
            s.source_chunks,
            s.note_chunks,
        ):
            assert (
                conn.scalar(
                    select(func.count())
                    .select_from(table)
                    .where(table.c.workspace_id == t["workspace"])
                )
                == 0
            )
        assert (
            conn.scalar(select(s.workspaces.c.name).where(s.workspaces.c.id == t["other"]))
            == "Test"
        )
    assert (
        list(t["store"].objects(t["workspace"]))
        == list(lifecycle.archive_store(t["settings"]).objects(t["workspace"]))
        == []
    )


def test_pause_cancels_active_runs_and_blocks_new_generation(tenant: Any) -> None:
    from tests.test_answers import get, setup, start

    t = tenant
    _, handle = setup(t)
    pending = start(t, handle).json()
    response = t["client"].patch(base(t) + "/settings", json={"ai_enabled": False})
    assert response.status_code == 200 and not response.json()["ai_enabled"]
    assert get(t, pending["id"])["status"] == "cancelled"
    assert start(t, handle, key="disabled").status_code == 409
    assert "groq_api_key" not in response.text
    assert t["client"].patch(base(t) + "/settings", json={"ai_enabled": True}).status_code == 200
    assert start(t, handle, key="enabled").status_code == 202
