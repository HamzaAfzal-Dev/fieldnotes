from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy import func, select, update

from fieldnotes.domain.sources import change_source
from fieldnotes.ingestion.jobs import claim, fail, publish, renew
from fieldnotes.persistence.schema import now, source_generations, source_jobs, source_revisions
from fieldnotes.retrieval.indexing import index_one
from tests.test_annotations import create, setup
from tests.test_sources import RAW, base, remove, run, upload


def current(t: dict[str, Any], source: dict[str, Any]) -> dict[str, Any]:
    return t["client"].get(base(t) + "/sources/" + source["id"]).json()


def replace(
    t: dict[str, Any],
    source: dict[str, Any],
    key: str = "replace",
    data: bytes = b"Updated synthetic reading.",
    filename: str = "updated.txt",
    expected: str | None = None,
) -> Any:
    return t["client"].post(
        base(t) + "/sources/" + source["id"] + "/revisions",
        files={
            "file": (
                filename,
                data,
                "application/pdf" if filename.endswith(".pdf") else "text/plain",
            )
        },
        headers={
            "Idempotency-Key": key,
            "If-Match": expected or '"' + source["current_revision_id"] + '"',
        },
    )


def reprocess(t: dict[str, Any], source: dict[str, Any], key: str = "reprocess") -> Any:
    return t["client"].post(
        base(t) + "/sources/" + source["id"] + "/reprocess",
        headers={"Idempotency-Key": key, "If-Match": '"' + source["current_revision_id"] + '"'},
    )


def test_replacement_preserves_exact_evidence_original_and_search_until_atomic_switch(
    tenant: dict[str, Any],
) -> None:
    t = tenant
    source, payload = setup(t)
    saved = create(t, payload).json()
    assert index_one(t["engine"], "source", t["workspace"])
    path = base(t) + "/sources/" + source["id"]
    hits = (
        t["client"]
        .post(base(t) + "/search", json={"query": "Exact", "filters": {"types": ["source"]}})
        .json()["items"]
    )
    assert hits
    old_evidence = hits[0]["evidence_id"]
    before = current(t, source)
    # Existing organization and relations are independent of content version.
    label = t["client"].post(base(t) + "/tags", json={"name": "Retained"}).json()
    organization = t["client"].get(path + "/organization")
    assert (
        t["client"]
        .put(
            path + "/organization",
            json={"collection_ids": [], "tag_ids": [label["id"]]},
            headers={"If-Match": organization.headers["etag"]},
        )
        .status_code
        == 200
    )
    accepted = replace(t, source)
    assert accepted.status_code == 202
    pending = accepted.json()
    assert pending["current_revision_id"] != source["current_revision_id"]
    assert (
        pending["active_generation_id"] == before["active_generation_id"]
        and pending["lexical_ready"]
    )
    assert t["client"].get(path + "/text").json()["generation_id"] == payload["generation_id"]
    assert t["client"].get(path + "/download").content == b"Updated synthetic reading."
    old = t["client"].get(path + "/download", params={"revision_id": source["current_revision_id"]})
    assert old.content.startswith(b"# Original")
    assert replace(t, source).json()["current_revision_id"] == pending["current_revision_id"]
    assert replace(t, source, data=b"Changed key payload").status_code == 409
    assert replace(t, source, key="stale-tab").status_code == 412
    assert (
        t["client"]
        .post(base(t) + "/search", json={"query": "Exact", "filters": {"types": ["source"]}})
        .json()["items"]
    )
    assert run(t)
    assert (
        not t["client"]
        .post(base(t) + "/search", json={"query": "Exact", "filters": {"types": ["source"]}})
        .json()["items"]
    )
    assert (
        t["client"]
        .post(base(t) + "/search", json={"query": "Updated", "filters": {"types": ["source"]}})
        .json()["items"]
    )
    evidence = t["client"].get(base(t) + "/evidence/source/" + old_evidence).json()
    assert not evidence["is_current"] and "Exact source evidence." in evidence["text"]
    after = current(t, source)
    assert after["lexical_ready"] and after["processing_state"] == "ready"
    assert after["active_generation_id"] != before["active_generation_id"]
    reader = t["client"].get(path + "/text").json()
    assert reader["text"] == "Updated synthetic reading." and reader["filename"] == "updated.txt"
    assert (
        t["client"]
        .get(path + "/text", params={"generation_id": payload["generation_id"]})
        .json()["text"]
        .startswith("# Original")
    )
    annotation = t["client"].get(base(t) + "/annotations/" + saved["id"]).json()
    assert annotation["exact_quote"] == payload["exact_quote"] and not annotation["is_current"]
    assert t["client"].get(path + "/organization").json()["tag_ids"] == [label["id"]]
    assert t["client"].get(path + "/generations").json()["items"].__len__() == 2
    assert t["client"].get(path + "/download", params={"revision_id": "missing"}).status_code == 404


def test_reprocess_creates_distinct_generation_of_same_original_and_replay_cannot_requeue(
    tenant: dict[str, Any],
) -> None:
    t = tenant
    source = upload(t).json()
    assert reprocess(t, source).status_code == 409
    assert run(t)
    first = current(t, source)
    result = reprocess(t, source)
    assert result.status_code == 202
    job = result.json()["job_id"]
    assert job != source["job_id"]
    assert reprocess(t, source).json()["job_id"] == job
    assert run(t)
    second = current(t, source)
    assert second["current_revision_id"] == first["current_revision_id"]
    assert second["active_generation_id"] != first["active_generation_id"]
    assert reprocess(t, source).json()["job_id"] == job and not run(t)
    assert t["client"].get(base(t) + "/sources/" + source["id"] + "/download").content == RAW
    # A stale old cancel URL cannot cancel the latest run, even for the same revision.
    assert t["client"].post(base(t) + "/jobs/" + source["job_id"] + "/cancel").status_code == 409
    with t["engine"].connect() as conn:
        assert (
            conn.scalar(
                select(func.count())
                .select_from(source_revisions)
                .where(source_revisions.c.source_id == source["id"])
            )
            == 1
        )


def test_stale_workers_cannot_publish_or_change_new_job_state_after_replace_and_reprocess(
    tenant: dict[str, Any],
) -> None:
    t = tenant
    source = upload(t).json()
    old = claim(t["engine"], t["workspace"])
    assert old
    replacement = replace(t, source).json()
    with t["engine"].begin() as conn:
        assert not publish(conn, old, "Stale original") and not renew(conn, old)
    fail(t["engine"], old, "original_unavailable", True)
    assert current(t, source)["job_id"] == replacement["job_id"]
    assert current(t, source)["processing_state"] == "queued"
    assert run(t)
    accepted = reprocess(t, replacement).json()
    lease = claim(t["engine"], t["workspace"])
    assert lease and lease["id"] == accepted["job_id"]
    cancelled = t["client"].post(base(t) + "/jobs/" + lease["id"] + "/cancel").json()
    newer = reprocess(t, cancelled, "new-action").json()
    with t["engine"].begin() as conn:
        assert not publish(conn, lease, "Stale same-revision extraction")
    assert current(t, source)["job_id"] == newer["job_id"]
    assert run(t)


def test_failed_or_cancelled_update_keeps_published_reader_and_search(
    tenant: dict[str, Any],
) -> None:
    t = tenant
    source = upload(t).json()
    assert run(t)
    first = current(t, source)
    replacement = replace(t, first).json()
    assert index_one(t["engine"], "source", t["workspace"])
    assert current(t, source)["processing_state"] == "queued"
    lease = claim(t["engine"], t["workspace"])
    assert lease
    fail(t["engine"], lease, "original_unavailable", False)
    failed = current(t, source)
    assert failed["error_code"] == "original_unavailable" and failed["lexical_ready"]
    assert failed["active_generation_id"] == first["active_generation_id"]
    assert (
        t["client"]
        .get(base(t) + "/sources/" + source["id"] + "/text")
        .json()["text"]
        .startswith("# Imported reading")
    )
    assert t["client"].post(base(t) + "/sources/" + source["id"] + "/retry").status_code == 202
    assert run(t)
    assert current(t, source)["current_revision_id"] == replacement["current_revision_id"]


def test_replacement_then_delete_removes_every_original_and_blocks_replay(
    tenant: dict[str, Any],
) -> None:
    t = tenant
    source = upload(t).json()
    assert run(t)
    second = replace(t, source).json()
    assert run(t)
    third = replace(t, second, "third", b"Third synthetic original.").json()
    lease = claim(t["engine"], t["workspace"])
    assert lease
    assert len(list(t["store"].objects(t["workspace"]))) == 3
    remove(t, third)
    with t["engine"].begin() as conn:
        assert not publish(conn, lease, "Late deleted update")
    assert replace(t, source).status_code == 404
    assert reprocess(t, third).status_code == 404
    for suffix in [
        "/generations",
        "/download?revision_id=" + source["current_revision_id"],
        "/text?generation_id=" + second.get("active_generation_id", ""),
    ]:
        assert t["client"].get(base(t) + "/sources/" + source["id"] + suffix).status_code == 404
    cleanup = claim(t["engine"], t["workspace"])
    assert cleanup and len(cleanup["originals"]) == 3
    t["store"].remove(t["workspace"], cleanup["originals"][0])
    with t["admin"].begin() as conn:
        conn.execute(
            update(source_jobs)
            .where(source_jobs.c.id == cleanup["id"])
            .values(lease_expires_at=now() - timedelta(seconds=1))
        )
    assert run(t)
    assert list(t["store"].objects(t["workspace"])) == []
    with t["engine"].connect() as conn:
        for table in [source_generations, source_revisions]:
            assert (
                conn.scalar(
                    select(func.count()).select_from(table).where(table.c.source_id == source["id"])
                )
                == 0
            )


def test_concurrent_replacement_converges_and_different_keys_use_revision_precondition(
    tenant: dict[str, Any],
) -> None:
    t = tenant
    source = upload(t).json()
    with ThreadPoolExecutor(max_workers=2) as pool:
        same = list(pool.map(lambda _: replace(t, source), range(2)))
    assert [r.status_code for r in same] == [202, 202]
    assert same[0].json()["current_revision_id"] == same[1].json()["current_revision_id"]
    accepted = same[0].json()
    with ThreadPoolExecutor(max_workers=2) as pool:
        race = list(pool.map(lambda key: replace(t, accepted, key), ["race-a", "race-b"]))
    assert sorted(r.status_code for r in race) == [202, 412]


def test_replacement_admission_bounds_rollback_quota_and_preconditions(
    tenant: dict[str, Any],
) -> None:
    t = tenant
    source = upload(t).json()
    path = base(t) + "/sources/" + source["id"]
    assert (
        t["client"]
        .post(
            path + "/revisions",
            files={"file": ("a.txt", b"Synthetic")},
            headers={"Idempotency-Key": "missing-precondition"},
        )
        .status_code
        == 428
    )
    assert t["client"].post(path + "/reprocess").status_code == 400
    assert replace(t, source, data=b"\x00", filename="bad.txt").status_code == 415
    assert replace(t, source, data=b"a" * (t["settings"].upload_max_bytes + 1)).status_code == 413
    t["settings"].source_workspace_bytes = len(RAW)
    assert replace(t, source).status_code == 409
    t["settings"].source_workspace_bytes = 100_000_000
    with pytest.raises(RuntimeError), t["engine"].begin() as conn:
        change_source(
            conn,
            t["store"],
            t["settings"],
            t["user"],
            t["workspace"],
            source["id"],
            '"' + source["current_revision_id"] + '"',
            "rollback",
            ("rollback.txt", "text/plain", b"Rollback synthetic original."),
        )
        raise RuntimeError("Simulated rollback")
    assert current(t, source)["current_revision_id"] == source["current_revision_id"]
    # Replacing an active job uses its slot, including at full capacity.
    assert upload(t, "second").status_code == 202 and upload(t, "third").status_code == 202
    assert replace(t, source).status_code == 202


def test_new_routes_deny_cross_workspace_origins_and_foreign_revision_downloads(
    tenant: dict[str, Any],
) -> None:
    t = tenant
    source = upload(t).json()
    path = base(t, t["other"]) + "/sources/" + source["id"]
    assert (
        t["client"].post(path + "/revisions", files={"file": ("a.txt", b"Synthetic")}).status_code
        == 404
    )
    assert t["client"].post(path + "/reprocess").status_code == 404
    assert t["client"].get(path + "/generations").status_code == 404
    assert (
        t["client"]
        .get(path + "/download", params={"revision_id": source["current_revision_id"]})
        .status_code
        == 404
    )
    assert (
        t["client"]
        .post(
            base(t) + "/sources/" + source["id"] + "/reprocess",
            headers={"Origin": "https://untrusted.test"},
        )
        .status_code
        == 403
    )
    another = upload(t, "another").json()
    assert (
        t["client"]
        .get(
            base(t) + "/sources/" + another["id"] + "/download",
            params={"revision_id": source["current_revision_id"]},
        )
        .status_code
        == 404
    )


def test_pdf_replacement_and_text_replacement_keep_original_page_provenance(
    tenant: dict[str, Any],
) -> None:
    from tests.pdf_fixtures import research_pdf

    t = tenant
    source = upload(t).json()
    assert run(t)
    raw = research_pdf(blank_middle=True)
    pdf = replace(t, source, data=raw, filename="replacement.pdf").json()
    assert pdf["kind"] == "pdf" and run(t)
    path = base(t) + "/sources/" + source["id"]
    reader = t["client"].get(path + "/text").json()
    assert reader["media_type"] == "application/pdf" and len(reader["pages"]) == 3
    newer = replace(t, pdf, "back-to-text").json()
    # Current source kind never controls how an older PDF generation is read.
    older = (
        t["client"]
        .get(path + "/text", params={"generation_id": reader["generation_id"], "page_number": 3})
        .json()
    )
    assert older["media_type"] == "application/pdf" and older["page_number"] == 3
    assert (
        t["client"].get(path + "/download", params={"revision_id": reader["revision_id"]}).content
        == raw
    )
    assert run(t)
    assert t["client"].get(path + "/text").json()["revision_id"] == newer["current_revision_id"]
    remove(t, newer)
    assert run(t) and list(t["store"].objects(t["workspace"])) == []


def test_history_pages_bind_source_and_purpose_without_private_bodies(
    tenant: dict[str, Any],
) -> None:
    t = tenant
    source = upload(t).json()
    assert run(t)
    for index in range(50):
        assert reprocess(t, source, "generation-" + str(index)).status_code == 202
        assert run(t)
    path = base(t) + "/sources/" + source["id"]
    first = t["client"].get(path + "/generations").json()
    assert len(first["items"]) == 50 and first["has_more"]
    second = t["client"].get(path + "/generations", params={"cursor": first["next_cursor"]}).json()
    assert len(second["items"]) == 1 and not second["has_more"]
    assert len({g["id"] for g in first["items"] + second["items"]}) == 51
    assert all(
        set(g) == {"id", "revision_id", "filename", "published_at", "pipeline_version"}
        for g in first["items"]
    )
    another = upload(t, "another").json()
    assert (
        t["client"]
        .get(
            base(t) + "/sources/" + another["id"] + "/generations",
            params={"cursor": first["next_cursor"]},
        )
        .status_code
        == 400
    )
    assert (
        t["client"].get(base(t) + "/sources", params={"cursor": first["next_cursor"]}).status_code
        == 400
    )
    assert t["client"].get(path + "/generations", params={"cursor": "tampered"}).status_code == 400


def test_delete_serializes_with_replacement_and_revocation_blocks_new_work(
    tenant: dict[str, Any],
) -> None:
    from sqlalchemy import update

    from fieldnotes.persistence.schema import memberships

    t = tenant
    source = upload(t).json()
    # Keep replacement uncommitted while another transaction attempts old-revision deletion.
    with ThreadPoolExecutor(max_workers=1) as pool:
        with t["engine"].begin() as conn:
            accepted = change_source(
                conn,
                t["store"],
                t["settings"],
                t["user"],
                t["workspace"],
                source["id"],
                '"' + source["current_revision_id"] + '"',
                "transaction-race",
                ("replacement.txt", "text/plain", b"Committed replacement."),
            )
            deleting = pool.submit(
                lambda: t["client"].delete(
                    base(t) + "/sources/" + source["id"],
                    headers={"If-Match": '"' + source["current_revision_id"] + '"'},
                )
            )
        assert deleting.result().status_code == 412
    assert current(t, source)["current_revision_id"] == accepted["current_revision_id"]
    with t["admin"].begin() as conn:
        conn.execute(
            update(memberships)
            .where(memberships.c.workspace_id == t["workspace"])
            .values(status="revoked")
        )
    assert replace(t, accepted, "revoked").status_code == 404
    assert reprocess(t, accepted).status_code == 404
    assert t["client"].get(base(t) + "/sources/" + source["id"] + "/generations").status_code == 404


def test_lease_expiring_during_index_build_rolls_back_whole_generation(
    tenant: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    from fieldnotes.ingestion import jobs

    t = tenant
    source = upload(t).json()
    assert run(t)
    before = current(t, source)
    assert reprocess(t, source).status_code == 202
    lease = claim(t["engine"], t["workspace"])
    assert lease
    # Simulate CPU/DB work taking longer than the accepted lease, using a deterministic
    # clock only after the real index has been written into the publication transaction.
    publish_index = jobs.publish_index

    def delayed_index(*args: Any, **kwargs: Any) -> None:
        publish_index(*args, **kwargs)
        monkeypatch.setattr(jobs, "now", lambda: lease["lease_expires_at"] + timedelta(seconds=1))

    monkeypatch.setattr(jobs, "publish_index", delayed_index)
    with t["engine"].begin() as conn:
        assert not publish(conn, lease, "Overdue synthetic extraction.")
    assert current(t, source)["active_generation_id"] == before["active_generation_id"]
    with t["engine"].connect() as conn:
        assert (
            conn.scalar(
                select(func.count())
                .select_from(source_generations)
                .where(source_generations.c.source_id == source["id"])
            )
            == 1
        )
    monkeypatch.undo()
    with t["admin"].begin() as conn:
        conn.execute(
            update(source_jobs)
            .where(source_jobs.c.id == lease["id"])
            .values(lease_expires_at=now() - timedelta(seconds=1))
        )
    assert run(t)
    assert current(t, source)["active_generation_id"] != before["active_generation_id"]
