import os
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy import func, select, update
from sqlalchemy.exc import DBAPIError

from fieldnotes.domain.sources import admit_source
from fieldnotes.ingestion.jobs import claim, fail, process_one, publish, renew, sweep_orphans
from fieldnotes.ingestion.text import canonicalize, digest
from fieldnotes.persistence.schema import (
    memberships,
    now,
    source_generations,
    source_jobs,
    source_revisions,
    sources,
)

RAW = (
    "\ufeff# Imported reading\r\n\r\nCafe\u0301, 🌿 and 学習.\r\n"
    "  Preserve indentation.\r\n<script>window.injected = true</script>"
).encode("utf-8")


def base(tenant: dict[str, Any], workspace: str | None = None) -> str:
    return f"/api/v1/workspaces/{workspace or tenant['workspace']}"


def upload(
    tenant: dict[str, Any], key: str = "import", data: bytes = RAW, filename: str = "reading.md"
) -> Any:
    return tenant["client"].post(
        base(tenant) + "/imports",
        files={"file": (filename, data, "text/plain")},
        data={"title": "Imported reading"},
        headers={"Idempotency-Key": key},
    )


def run(tenant: dict[str, Any]) -> bool:
    return process_one(tenant["engine"], tenant["store"], tenant["settings"], tenant["workspace"])


def remove(tenant: dict[str, Any], source: dict[str, Any]) -> dict[str, Any]:
    response = tenant["client"].delete(
        base(tenant) + "/sources/" + source["id"],
        headers={"If-Match": '"' + source["current_revision_id"] + '"'},
    )
    assert response.status_code == 202
    return response.json()


def test_capture_process_read_ranges_and_original_provenance(tenant: dict[str, Any]) -> None:
    response = upload(tenant)
    assert response.status_code == 202
    source = response.json()
    url = base(tenant)
    assert source["processing_state"] == "queued" and source["active_generation_id"] is None
    assert "original_blob_id" not in response.text
    assert upload(tenant).json() == source
    assert tenant["client"].get(url + "/jobs/" + source["job_id"]).json()["status"] == "queued"
    assert run(tenant)
    ready = tenant["client"].get(url + "/sources/" + source["id"]).json()
    assert ready["processing_state"] == "readable_pending_index"
    assert not ready["lexical_ready"] and not ready["semantic_ready"]
    expected = canonicalize(RAW)
    assembled = ""
    while True:
        part = (
            tenant["client"]
            .get(
                url + "/sources/" + source["id"] + "/text",
                params={
                    "generation_id": ready["active_generation_id"],
                    "start_char": len(assembled),
                    "limit": 13,
                },
            )
            .json()
        )
        assert part["start_char"] == len(assembled)
        assert part["revision_id"] == source["current_revision_id"]
        assert part["canonical_sha256"] == digest(expected.encode())
        assembled += part["text"]
        assert part["end_char"] == len(assembled)
        if not part["has_more"]:
            break
    assert assembled == expected and "Café" in expected and "  Preserve" in expected
    downloaded = tenant["client"].get(url + "/sources/" + source["id"] + "/download")
    assert (
        downloaded.content == RAW
        and downloaded.headers["content-type"] == "application/octet-stream"
    )
    assert downloaded.headers["content-disposition"].startswith("attachment;")
    assert downloaded.headers["cache-control"] == "private, no-store"
    assert not run(tenant)
    assert (
        tenant["client"]
        .get(url + "/sources/" + source["id"] + "/text", params={"start_char": len(expected) + 1})
        .status_code
        == 416
    )


@pytest.mark.parametrize(
    "filename,data,media,status",
    [
        ("reading.pdf", b"not a PDF", "application/pdf", 415),
        ("reading.txt", b"%PDF-1.7", "text/plain", 415),
        ("reading.txt", b"\x89PNG\x00", "text/plain", 415),
        ("reading.txt", b"\xff\xfe", "text/plain", 415),
        ("reading.txt", b"a\x00b", "text/plain", 415),
        ("reading.txt", b" \n\t", "text/plain", 422),
        ("../reading.txt", b"text", "text/plain", 422),
        ("reading.txt", b"text", "text/html", 415),
    ],
)
def test_actual_content_suffix_and_metadata_admission(
    tenant: dict[str, Any], filename: str, data: bytes, media: str, status: int
) -> None:
    response = tenant["client"].post(
        base(tenant) + "/imports",
        files={"file": (filename, data, media)},
        headers={"Idempotency-Key": "invalid"},
    )
    assert response.status_code == status
    assert tenant["client"].get(base(tenant) + "/sources").json()["items"] == []
    assert list(tenant["store"].objects(tenant["workspace"])) == []


def test_bounds_fields_quota_origin_and_idempotency(tenant: dict[str, Any]) -> None:
    client, url = tenant["client"], base(tenant)
    assert client.post(url + "/imports", files={"file": ("a.txt", b"text")}).status_code == 400
    assert upload(tenant).status_code == 202
    assert upload(tenant, data=b"Different private body").status_code == 409
    assert "Different private body" not in upload(tenant, data=b"Different private body").text
    assert upload(tenant, "second").status_code == 202  # explicit separate source, no silent merge
    assert upload(tenant, "third").status_code == 202
    assert upload(tenant, "fourth").status_code == 429
    assert upload(tenant).status_code == 202  # retries do not consume another slot
    assert (
        client.post(
            url + "/imports",
            files={"file": ("a.txt", b"text")},
            headers={"Origin": "https://untrusted.test"},
        ).status_code
        == 403
    )
    assert (
        upload(
            tenant, "large", b"a" * (tenant["settings"].upload_max_bytes + 1), "a.txt"
        ).status_code
        == 413
    )
    assert (
        client.post(
            url + "/imports",
            content=(b"x" * 100000 for _ in range(22)),
            headers={"Content-Type": "multipart/form-data; boundary=fake"},
        ).status_code
        == 413
    )
    assert (
        client.post(
            url + "/imports",
            files=[("file", ("a.txt", b"text")), ("file", ("b.txt", b"text"))],
            headers={"Idempotency-Key": "two"},
        ).status_code
        == 422
    )
    assert (
        client.post(
            url + "/imports",
            files={"file": ("a.txt", b"text")},
            data={"arbitrary_blob_key": "injected"},
            headers={"Idempotency-Key": "extra"},
        ).status_code
        == 422
    )


def test_all_routes_deny_other_workspace_and_cross_generation(tenant: dict[str, Any]) -> None:
    mine = upload(tenant).json()
    assert run(tenant)
    with tenant["engine"].begin() as conn:
        other = admit_source(
            conn,
            tenant["store"],
            tenant["settings"],
            tenant["other_user"],
            tenant["other"],
            "Other private title",
            "other.txt",
            "text/plain",
            b"Other private body",
            "other",
        )
    assert process_one(tenant["engine"], tenant["store"], tenant["settings"], tenant["other"])
    with tenant["engine"].connect() as conn:
        generation = conn.scalar(
            select(sources.c.active_generation_id).where(sources.c.id == other["id"])
        )
    for workspace in [tenant["workspace"], tenant["other"]]:
        url = base(tenant, workspace)
        for suffix in ["", "/text", "/download"]:
            denied = tenant["client"].get(url + "/sources/" + other["id"] + suffix)
            assert denied.status_code == 404 and "Other private" not in denied.text
        assert tenant["client"].get(url + "/jobs/" + other["job_id"]).status_code == 404
        assert (
            tenant["client"].post(url + "/jobs/" + other["job_id"] + "/cancel").status_code == 404
        )
        assert tenant["client"].post(url + "/sources/" + other["id"] + "/retry").status_code == 404
        assert tenant["client"].delete(url + "/sources/" + other["id"]).status_code == 404
    for suffix in ["/sources", "/imports/capabilities"]:
        assert tenant["client"].get(base(tenant, tenant["other"]) + suffix).status_code == 404
    assert (
        tenant["client"]
        .post(
            base(tenant, tenant["other"]) + "/imports",
            files={"file": ("a.txt", b"text")},
            headers={"Idempotency-Key": "cross"},
        )
        .status_code
        == 404
    )
    assert (
        tenant["client"]
        .get(
            base(tenant) + "/sources/" + mine["id"] + "/text", params={"generation_id": generation}
        )
        .status_code
        == 404
    )


def test_expired_lease_reclaim_heartbeat_and_duplicate_publication(tenant: dict[str, Any]) -> None:
    source = upload(tenant).json()
    first = claim(tenant["engine"], tenant["workspace"])
    assert first
    with tenant["engine"].begin() as conn:
        assert renew(conn, first)
    with tenant["admin"].begin() as conn:
        conn.execute(
            update(source_jobs)
            .where(source_jobs.c.id == first["id"])
            .values(lease_expires_at=now() - timedelta(seconds=1))
        )
    with tenant["engine"].begin() as conn:
        assert not publish(conn, first, "Stale text") and not renew(conn, first)
    second = claim(tenant["engine"], tenant["workspace"])
    assert second and first["lease_token"] != second["lease_token"]
    with tenant["engine"].begin() as conn:
        assert not publish(conn, first, "Stale text")
        assert publish(conn, second, canonicalize(RAW))
        assert not publish(conn, second, "Duplicate")
    with tenant["engine"].connect() as conn:
        assert (
            conn.scalar(
                select(func.count())
                .select_from(source_generations)
                .where(source_generations.c.source_id == source["id"])
            )
            == 1
        )


def test_simultaneous_claims_and_cancel_retry_cannot_restore_lost_lease(
    tenant: dict[str, Any],
) -> None:
    source = upload(tenant).json()
    with ThreadPoolExecutor(max_workers=2) as pool:
        claims = list(pool.map(lambda _: claim(tenant["engine"], tenant["workspace"]), range(2)))
    assert sum(item is not None for item in claims) == 1
    lease = next(item for item in claims if item)
    url = base(tenant)
    assert tenant["client"].post(url + "/jobs/" + source["job_id"] + "/cancel").status_code == 202
    assert tenant["client"].post(url + "/sources/" + source["id"] + "/retry").status_code == 202
    with tenant["engine"].begin() as conn:
        assert not publish(conn, lease, "Late cancelled text")
    assert run(tenant)


def test_deletion_during_processing_hides_then_cleans_and_fences_stale_work(
    tenant: dict[str, Any],
) -> None:
    source = upload(tenant).json()
    lease = claim(tenant["engine"], tenant["workspace"])
    assert lease
    client, url = tenant["client"], base(tenant)
    assert client.delete(url + "/sources/" + source["id"]).status_code == 428
    assert (
        client.delete(url + "/sources/" + source["id"], headers={"If-Match": '"stale"'}).status_code
        == 412
    )
    job = remove(tenant, source)
    assert remove(tenant, source) == job
    assert client.get(url + "/sources").json()["items"] == []
    for suffix in ["", "/text", "/download"]:
        assert client.get(url + "/sources/" + source["id"] + suffix).status_code == 404
    assert client.get(url + "/jobs/" + source["job_id"]).status_code == 404
    assert upload(tenant).status_code == 404
    with tenant["engine"].begin() as conn:
        assert not publish(conn, lease, "Late deleted text")
    assert run(tenant)
    status = client.get(url + "/deletions/" + job["id"]).json()
    assert status["status"] == "complete" and status["target_type"] == "source"
    assert list(tenant["store"].objects(tenant["workspace"])) == []
    with tenant["engine"].connect() as conn:
        assert (
            conn.scalar(
                select(func.count())
                .select_from(source_revisions)
                .where(source_revisions.c.source_id == source["id"])
            )
            == 0
        )
        assert (
            conn.scalar(
                select(func.count())
                .select_from(source_generations)
                .where(source_generations.c.source_id == source["id"])
            )
            == 0
        )
    assert client.get(base(tenant, tenant["other"]) + "/deletions/" + job["id"]).status_code == 404
    assert client.post(url + "/jobs/" + job["id"] + "/cancel").status_code == 409


def test_revocation_blocks_publication_but_not_authorized_erasure(tenant: dict[str, Any]) -> None:
    source = upload(tenant).json()
    lease = claim(tenant["engine"], tenant["workspace"])
    assert lease
    with tenant["admin"].begin() as conn:
        conn.execute(
            update(memberships)
            .where(memberships.c.user_id == tenant["user"])
            .values(status="revoked")
        )
    with tenant["engine"].begin() as conn:
        assert not publish(conn, lease, "Must never publish")
    with tenant["admin"].begin() as conn:
        conn.execute(
            update(memberships)
            .where(memberships.c.user_id == tenant["user"])
            .values(status="active")
        )
    remove(tenant, source)
    with tenant["admin"].begin() as conn:
        conn.execute(
            update(memberships)
            .where(memberships.c.user_id == tenant["user"])
            .values(status="revoked")
        )
    assert run(tenant)
    assert list(tenant["store"].objects(tenant["workspace"])) == []


def test_retry_budget_integrity_and_private_file_permissions(tenant: dict[str, Any]) -> None:
    source = upload(tenant).json()
    lease = claim(tenant["engine"], tenant["workspace"])
    assert lease
    path = tenant["store"].path(tenant["workspace"], lease["original_blob_id"])
    assert path.stat().st_mode & 0o777 == 0o600
    assert path.parent.stat().st_mode & 0o777 == 0o700
    for attempt in range(3):
        assert lease["attempt_count"] == attempt + 1
        fail(tenant["engine"], lease, "original_unavailable", True)
        with tenant["admin"].begin() as conn:
            conn.execute(
                update(source_jobs)
                .where(source_jobs.c.id == lease["id"])
                .values(next_attempt_at=now() - timedelta(seconds=1))
            )
        if attempt < 2:
            lease = claim(tenant["engine"], tenant["workspace"])
            assert lease
    assert not claim(tenant["engine"], tenant["workspace"])
    assert (
        tenant["client"].post(base(tenant) + "/sources/" + source["id"] + "/retry").status_code
        == 202
    )
    path.write_bytes(b"corrupted original")
    assert run(tenant)
    failed = tenant["client"].get(base(tenant) + "/sources/" + source["id"]).json()
    assert failed["error_code"] == "original_mismatch" and not failed["can_retry"]


def test_db_immutability_foreign_keys_and_atomic_publication_rollback(
    tenant: dict[str, Any],
) -> None:
    source = upload(tenant).json()
    lease = claim(tenant["engine"], tenant["workspace"])
    assert lease
    with pytest.raises(RuntimeError), tenant["engine"].begin() as conn:
        assert publish(conn, lease, canonicalize(RAW))
        raise RuntimeError("simulate crash before commit")
    with tenant["engine"].begin() as conn:
        assert publish(conn, lease, canonicalize(RAW))
    for table in [source_revisions, source_generations]:
        with pytest.raises(DBAPIError), tenant["engine"].begin() as conn:
            conn.execute(
                update(table)
                .where(table.c.source_id == source["id"])
                .values(
                    **(
                        {"filename": "changed.txt"}
                        if table is source_revisions
                        else {"canonical_text": "changed"}
                    )
                )
            )
    with pytest.raises(DBAPIError), tenant["engine"].begin() as conn:
        conn.execute(
            update(sources)
            .where(sources.c.id == source["id"])
            .values(active_generation_id="missing")
        )
    remove(tenant, source)
    with pytest.raises(DBAPIError), tenant["engine"].begin() as conn:
        conn.execute(
            update(sources)
            .where(sources.c.id == source["id"])
            .values(
                deleted_at=None, title="Restore", current_revision_id=source["current_revision_id"]
            )
        )


def test_orphan_grace_and_rollback_reclaim_never_remove_attached_originals(
    tenant: dict[str, Any],
) -> None:
    source = upload(tenant).json()
    store = tenant["store"]
    with tenant["engine"].connect() as conn:
        original = conn.scalar(
            select(source_revisions.c.original_blob_id).where(
                source_revisions.c.source_id == source["id"]
            )
        )
    old = (now() - timedelta(days=2)).timestamp()
    os.utime(store.path(tenant["workspace"], original), (old, old))
    with pytest.raises(RuntimeError), tenant["engine"].begin() as conn:
        admit_source(
            conn,
            store,
            tenant["settings"],
            tenant["user"],
            tenant["workspace"],
            "Rolled back",
            "rollback.txt",
            "text/plain",
            b"Synthetic orphan body",
            "rollback",
        )
        raise RuntimeError("simulate source transaction failure")
    objects = list(store.objects(tenant["workspace"]))
    assert len(objects) == 2
    orphan = next(key for key, _ in objects if key != original)
    assert sweep_orphans(tenant["engine"], store) == 0
    os.utime(store.path(tenant["workspace"], orphan), (old, old))
    assert sweep_orphans(tenant["engine"], store) == 1
    assert store.get(tenant["workspace"], original) == RAW


def test_original_storage_quota_waits_for_erasure_and_text_bound_is_enforced(
    tenant: dict[str, Any],
) -> None:
    tenant["settings"].source_workspace_bytes = len(RAW)
    source = upload(tenant).json()
    assert upload(tenant, "over-quota").status_code == 409
    remove(tenant, source)
    assert upload(tenant, "over-quota").status_code == 409
    assert run(tenant)
    assert upload(tenant, "over-quota").status_code == 202
    tenant["settings"].source_max_chars = 2
    assert upload(tenant, "too-many-characters", data=b"three").status_code == 413


def test_source_cursor_pages_and_rejects_tampering(tenant: dict[str, Any]) -> None:
    expected = set()
    for index in range(51):
        result = upload(tenant, f"source-{index}")
        assert result.status_code == 202
        expected.add(result.json()["id"])
        assert run(tenant)
    client, url = tenant["client"], base(tenant)
    first = client.get(url + "/sources").json()
    assert len(first["items"]) == 50 and first["has_more"]
    second = client.get(url + "/sources", params={"cursor": first["next_cursor"]}).json()
    assert len(second["items"]) == 1 and not second["has_more"]
    assert {item["id"] for item in first["items"] + second["items"]} == expected
    assert client.get(url + "/sources", params={"cursor": "tampered"}).status_code == 400


def test_cleanup_fences_expired_owner_and_recovers_after_original_removal_crash(
    tenant: dict[str, Any],
) -> None:
    from sqlalchemy import text

    source = upload(tenant).json()
    assert run(tenant)
    remove(tenant, source)
    first = claim(tenant["engine"], tenant["workspace"])
    assert first and first["kind"] == "cleanup"
    tenant["store"].remove(tenant["workspace"], first["original_blob_id"])
    # Simulate a crash after durable object removal but before database completion.
    with pytest.raises(RuntimeError), tenant["engine"].begin() as conn:
        assert conn.scalar(
            text("SELECT public.finish_source_cleanup(:space, :job, :token)"),
            {"space": tenant["workspace"], "job": first["id"], "token": first["lease_token"]},
        )
        raise RuntimeError("rollback completion")
    with tenant["admin"].begin() as conn:
        conn.execute(
            update(source_jobs)
            .where(source_jobs.c.id == first["id"])
            .values(lease_expires_at=now() - timedelta(seconds=1))
        )
    with tenant["engine"].begin() as conn:
        assert not conn.scalar(
            text("SELECT public.finish_source_cleanup(:space, :job, :token)"),
            {"space": tenant["workspace"], "job": first["id"], "token": first["lease_token"]},
        )
        assert (
            conn.scalar(
                select(func.count())
                .select_from(source_generations)
                .where(source_generations.c.source_id == source["id"])
            )
            == 1
        )
    assert run(tenant)  # Missing original is idempotent; a new lease completes erasure.
    with tenant["engine"].connect() as conn:
        assert (
            conn.scalar(
                select(func.count())
                .select_from(source_generations)
                .where(source_generations.c.source_id == source["id"])
            )
            == 0
        )
