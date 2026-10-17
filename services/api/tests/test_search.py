import hashlib
from typing import Any

from sqlalchemy import select

from fieldnotes.persistence.schema import source_chunks, source_generations
from fieldnotes.retrieval.indexing import index_one
from tests.test_sources import base, run, upload


def find(tenant: dict[str, Any], query: str, **extra: Any) -> Any:
    return tenant["client"].post(base(tenant) + "/search", json={"query": query, **extra})


def test_atomic_chunks_search_and_pinned_evidence(tenant: dict[str, Any]) -> None:
    raw = (
        "# Retries\n\nCafé 𝄞 and 学習. A durable lease rejects stale delivery.\n\n"
        "<script>unsafe()</script>"
    )
    source = upload(tenant, data=raw.encode()).json()
    assert run(tenant)
    assert find(tenant, '"durable lease"').json()["items"] == []
    assert index_one(tenant["engine"], "source", tenant["workspace"])
    assert not index_one(tenant["engine"], "source", tenant["workspace"])
    response = find(tenant, '"durable lease"')
    assert response.status_code == 200
    items = response.json()["items"]
    assert len(items) == 1 and items[0]["target_id"] == source["id"]
    item = items[0]
    proof = tenant["client"].get(base(tenant) + "/evidence/source/" + item["evidence_id"])
    assert proof.status_code == 200
    text = proof.json()["text"]
    assert text == raw and hashlib.sha256(text.encode()).hexdigest() == proof.json()["text_sha256"]
    with tenant["engine"].connect() as conn:
        generation = (
            conn.execute(
                select(source_generations).where(source_generations.c.id == item["generation_id"])
            )
            .mappings()
            .one()
        )
        assert (
            generation["canonical_text"][item["excerpt_start_char"] : item["excerpt_end_char"]]
            == item["excerpt"]
        )
        assert conn.execute(
            select(source_chunks).where(source_chunks.c.id == item["evidence_id"])
        ).first()
    assert tenant["client"].get(base(tenant) + "/sources/" + source["id"]).json()["lexical_ready"]


def new_note(
    tenant: dict[str, Any], title: str, body: str = "", key: str | None = None
) -> dict[str, Any]:
    from uuid import uuid4

    response = tenant["client"].post(
        base(tenant) + "/notes",
        json={"title": title, "markdown_body": body},
        headers={"Idempotency-Key": key or str(uuid4())},
    )
    assert response.status_code == 201
    return dict(response.json())


def test_note_body_title_filters_and_old_revision_evidence(tenant: dict[str, Any]) -> None:
    client, url = tenant["client"], base(tenant)
    note = new_note(
        tenant, "Queue architecture", "An authored durable lease rejects stale delivery."
    )
    assert find(tenant, "durable lease").json()["pending_notes"] == 1
    assert index_one(tenant["engine"], "note", tenant["workspace"])
    hit = find(tenant, '"durable lease"').json()["items"][0]
    assert hit["origin"] == "authored" and hit["generation_id"] is None
    assert find(tenant, "architecture").json()["items"][0]["target_id"] == note["id"]
    collection = client.post(url + "/collections", json={"name": "Engineering"}).json()
    tag = client.post(url + "/tags", json={"name": "Queues"}).json()
    organization = client.get(url + "/notes/" + note["id"] + "/organization").json()
    response = client.put(
        url + "/notes/" + note["id"] + "/organization",
        json={"collection_ids": [collection["id"]], "tag_ids": [tag["id"]]},
        headers={"If-Match": '"' + organization["metadata_revision"] + '"'},
    )
    assert response.status_code == 200
    filters = {"types": ["note"], "collection_ids": [collection["id"]], "tag_ids": [tag["id"]]}
    assert len(find(tenant, "durable", filters=filters).json()["items"]) == 1
    saved = client.put(
        url + "/notes/" + note["id"],
        json={"title": "Queue architecture", "markdown_body": "A changed authored explanation."},
        headers={"If-Match": '"' + note["revision_id"] + '"'},
    )
    assert saved.status_code == 200
    assert find(tenant, "durable").json()["items"] == []
    old = client.get(url + "/evidence/note/" + hit["evidence_id"]).json()
    assert old["text"].startswith("An authored durable lease") and not old["is_current"]
    assert old["revision_id"] == note["revision_id"]
    assert index_one(tenant["engine"], "note", tenant["workspace"])
    assert find(tenant, "changed").json()["items"][0]["revision_id"] == saved.json()["revision_id"]


def test_chunk_coverage_boundaries_determinism_and_pdf_pages() -> None:
    from fieldnotes.retrieval.chunks import split_chunks

    body = "# Heading\n\n" + ("Café 𝄞 学習 lease words " * 600) + "\n\n    return evidence\n"
    first = split_chunks(body)
    assert first == split_chunks(body) and len(first) > 1
    covered = set()
    for item in first:
        assert item.text == body[item.start_char : item.end_char]
        assert item.text_sha256 == hashlib.sha256(item.text.encode()).hexdigest()
        assert len(item.text) <= 4000
        covered.update(range(item.start_char, item.end_char))
    assert len(covered) == len(body)
    pages = [
        {"page": 1, "start_char": 0, "end_char": 5},
        {"page": 2, "start_char": 7, "end_char": 13},
    ]
    pieces = split_chunks("First\n\nSecond", pages)
    assert [(p.text, p.page_number) for p in pieces] == [("First", 1), ("Second", 2)]
    assert split_chunks(" " * 200000)[0].text == ""


def test_pagination_scope_stability_expiry_and_deleted_items(tenant: dict[str, Any]) -> None:
    from datetime import timedelta

    from sqlalchemy import update

    from fieldnotes.persistence.schema import now, search_snapshots
    from tests.test_sources import remove

    for number in range(4):
        assert (
            upload(
                tenant,
                key=f"capture-{number}",
                data=f"A durable lease passage number {number}.".encode(),
            ).status_code
            == 202
        )
        assert run(tenant)
        assert index_one(tenant["engine"], "source", tenant["workspace"])
    first = find(tenant, "durable", limit=1).json()
    assert first["has_more"]
    cursor = first["next_cursor"]
    assert find(tenant, "different", limit=1, cursor=cursor).status_code == 400
    assert find(tenant, "durable", limit=2, cursor=cursor).status_code == 400
    assert find(tenant, "durable", cursor="tampered").status_code == 400
    # A new higher-ranked document cannot perturb this result set.
    assert upload(tenant, key="later", data=b"durable durable durable durable").status_code == 202
    assert run(tenant)
    assert index_one(tenant["engine"], "source", tenant["workspace"])
    page = find(tenant, "durable", limit=1, cursor=cursor).json()
    doomed_id = page["items"][0]["target_id"]
    source = tenant["client"].get(base(tenant) + "/sources/" + doomed_id).json()
    remove(tenant, source)
    replay = find(tenant, "durable", limit=1, cursor=cursor).json()
    assert replay["items"][0]["target_id"] != doomed_id
    assert replay["query_snapshot_id"] == first["query_snapshot_id"]
    assert (
        tenant["client"]
        .get(base(tenant) + "/evidence/source/" + page["items"][0]["evidence_id"])
        .status_code
        == 404
    )
    with tenant["admin"].begin() as conn:
        conn.execute(
            update(search_snapshots)
            .where(search_snapshots.c.id == first["query_snapshot_id"])
            .values(expires_at=now() - timedelta(seconds=1))
        )
    assert find(tenant, "durable", limit=1, cursor=cursor).status_code == 410


def test_search_and_evidence_deny_other_workspace_and_invalid_scope(tenant: dict[str, Any]) -> None:
    from fieldnotes.domain.sources import admit_source

    with tenant["engine"].begin() as conn:
        source = admit_source(
            conn,
            tenant["store"],
            tenant["settings"],
            tenant["other_user"],
            tenant["other"],
            "Secret other title",
            "other.txt",
            "text/plain",
            b"Secret other private durable lease body.",
            "other",
        )
    from fieldnotes.ingestion.jobs import process_one

    assert process_one(tenant["engine"], tenant["store"], tenant["settings"], tenant["other"])
    assert index_one(tenant["engine"], "source", tenant["other"])
    with tenant["engine"].connect() as conn:
        handle = conn.scalar(
            select(source_chunks.c.id).where(source_chunks.c.source_id == source["id"])
        )
    client, url = tenant["client"], base(tenant)
    assert find(tenant, "durable").json()["items"] == []
    assert (
        client.post(
            base(tenant).replace(tenant["workspace"], tenant["other"]) + "/search",
            json={"query": "durable"},
        ).status_code
        == 404
    )
    assert client.get(url + "/evidence/source/" + handle).status_code == 404
    assert client.get(url + "/evidence/note/" + handle).status_code == 404
    for filters in [
        {"source_ids": [source["id"]]},
        {"collection_ids": ["missing"]},
        {"tag_ids": ["missing"]},
    ]:
        response = find(tenant, "durable", filters=filters)
        assert response.status_code == 404 and "Secret other" not in response.text
    assert find(tenant, "x" * 1001).status_code == 422
    assert find(tenant, "   ").status_code == 422
    assert find(tenant, "x", mode="unsupported").status_code == 422
    assert find(tenant, "x", filters={"types": ["source", "source"]}).status_code == 422
    assert find(tenant, '" -- ! OR ???').status_code == 200
    assert (
        client.post(
            url + "/search", json={"query": "durable"}, headers={"Origin": "https://untrusted.test"}
        ).status_code
        == 403
    )


def test_index_rollback_concurrent_workers_revocation_and_erasure(tenant: dict[str, Any]) -> None:
    from concurrent.futures import ThreadPoolExecutor

    import pytest
    from sqlalchemy import func, update
    from sqlalchemy.exc import DBAPIError

    from fieldnotes.persistence.schema import memberships, source_indexes
    from fieldnotes.retrieval.indexing import publish_index
    from tests.test_sources import remove

    source = upload(tenant, data=b"Immutable canonical evidence with durable lease.").json()
    assert run(tenant)
    ready = tenant["client"].get(base(tenant) + "/sources/" + source["id"]).json()
    generation = ready["active_generation_id"]
    with pytest.raises(RuntimeError), tenant["engine"].begin() as conn:
        publish_index(
            conn,
            "source",
            tenant["workspace"],
            source["id"],
            generation,
            "Immutable canonical evidence with durable lease.",
        )
        raise RuntimeError("crash before publication")
    assert find(tenant, "durable").json()["items"] == []
    with ThreadPoolExecutor(max_workers=2) as pool:
        done = list(
            pool.map(lambda _: index_one(tenant["engine"], "source", tenant["workspace"]), range(2))
        )
    assert sum(done) == 1
    with pytest.raises(DBAPIError), tenant["engine"].begin() as conn:
        conn.execute(
            update(source_chunks)
            .where(source_chunks.c.source_id == source["id"])
            .values(text="changed")
        )
    remove(tenant, source)
    assert find(tenant, "durable").json()["items"] == []
    assert run(tenant)
    with tenant["engine"].connect() as conn:
        assert (
            conn.scalar(
                select(func.count())
                .select_from(source_chunks)
                .where(source_chunks.c.source_id == source["id"])
            )
            == 0
        )
        assert (
            conn.scalar(
                select(func.count())
                .select_from(source_indexes)
                .where(source_indexes.c.source_id == source["id"])
            )
            == 0
        )
    pending = upload(
        tenant, key="revocation", data=b"Index only with active workspace access."
    ).json()
    assert run(tenant)
    with tenant["admin"].begin() as conn:
        conn.execute(
            update(memberships)
            .where(memberships.c.user_id == tenant["user"])
            .values(status="revoked")
        )
    assert not index_one(tenant["engine"], "source", tenant["workspace"])
    assert find(tenant, "durable").status_code == 404
    assert pending["id"]


def test_pdf_search_opens_original_page_and_same_generation(tenant: dict[str, Any]) -> None:
    from urllib.parse import parse_qs, urlsplit

    from tests.pdf_fixtures import research_pdf
    from tests.test_pdf import upload_pdf

    source = upload_pdf(tenant, research_pdf(blank_middle=True))
    assert run(tenant) and index_one(tenant["engine"], "source", tenant["workspace"])
    item = find(tenant, '"Second reading"').json()["items"][0]
    assert item["page_number"] == 3
    proof = tenant["client"].get(base(tenant) + "/evidence/source/" + item["evidence_id"]).json()
    reader = urlsplit(proof["reader_url"])
    assert reader.path == "/sources/" + source["id"]
    params = parse_qs(reader.query)
    assert params["generation_id"] == [proof["generation_id"]]
    assert params["page_number"] == ["3"]
    opened = (
        tenant["client"]
        .get(
            base(tenant) + reader.path + "/text",
            params={key: value[0] for key, value in params.items()},
        )
        .json()
    )
    assert opened["text"].startswith(proof["text"])
    assert "<script>" in proof["text"]


def test_failed_index_does_not_block_reader_or_note_save(
    tenant: dict[str, Any], monkeypatch: Any
) -> None:
    import pytest

    from fieldnotes.retrieval import indexing

    source = upload(tenant, data=b"Resilient canonical original remains readable.").json()
    assert run(tenant)
    real_publish = indexing.publish_index

    def crash(*args: Any, **kwargs: Any) -> None:
        real_publish(*args, **kwargs)
        raise OSError("synthetic interrupted publication")

    with monkeypatch.context() as patch:
        patch.setattr(indexing, "publish_index", crash)
        with pytest.raises(OSError):
            index_one(tenant["engine"], "source", tenant["workspace"])
        reader = tenant["client"].get(base(tenant) + "/sources/" + source["id"] + "/text")
        assert reader.status_code == 200 and "Resilient canonical" in reader.json()["text"]
        note = new_note(tenant, "Resilient authored note", "Saved while indexing is unavailable.")
        assert note["revision_id"]
        assert find(tenant, "Resilient").json()["items"] == []
    assert index_one(tenant["engine"], "source", tenant["workspace"])
    assert index_one(tenant["engine"], "note", tenant["workspace"])
    assert len(find(tenant, "Resilient").json()["items"]) == 2


def test_delete_waits_for_publication_then_hides_and_erases_evidence(
    tenant: dict[str, Any], monkeypatch: Any
) -> None:
    import threading
    from concurrent.futures import ThreadPoolExecutor

    from sqlalchemy import func

    from fieldnotes.retrieval import indexing
    from tests.test_sources import remove

    source = upload(tenant, data=b"Deletion fences publication of immutable evidence.").json()
    assert run(tenant)
    publishing, release, deleting = threading.Event(), threading.Event(), threading.Event()
    real_publish = indexing.publish_index

    def paused(*args: Any, **kwargs: Any) -> None:
        real_publish(*args, **kwargs)
        publishing.set()
        assert release.wait(5)

    def erase() -> None:
        deleting.set()
        remove(tenant, source)

    with monkeypatch.context() as patch, ThreadPoolExecutor(max_workers=2) as pool:
        patch.setattr(indexing, "publish_index", paused)
        publication = pool.submit(index_one, tenant["engine"], "source", tenant["workspace"])
        assert publishing.wait(5)
        deletion = pool.submit(erase)
        assert deleting.wait(5)
        release.set()
        assert publication.result(timeout=5)
        deletion.result(timeout=5)
    assert find(tenant, "Deletion").json()["items"] == []
    assert not index_one(tenant["engine"], "source", tenant["workspace"])
    assert run(tenant)
    with tenant["engine"].connect() as conn:
        assert (
            conn.scalar(
                select(func.count())
                .select_from(source_chunks)
                .where(source_chunks.c.source_id == source["id"])
            )
            == 0
        )


def test_note_cursor_rechecks_revision_and_deletion_cascades(tenant: dict[str, Any]) -> None:
    from sqlalchemy import func

    from fieldnotes.domain.deletions import cleanup_one
    from fieldnotes.persistence.schema import note_chunks, note_indexes

    for number in range(3):
        new_note(tenant, f"Authored lease {number}", "Distinct durable authored evidence.")
        assert index_one(tenant["engine"], "note", tenant["workspace"])
    first = find(tenant, "durable", limit=1).json()
    second = find(tenant, "durable", limit=1, cursor=first["next_cursor"]).json()["items"][0]
    client, url = tenant["client"], base(tenant)
    note = client.get(url + "/notes/" + second["target_id"]).json()
    saved = client.put(
        url + "/notes/" + note["id"],
        json={"title": note["title"], "markdown_body": "A different saved explanation."},
        headers={"If-Match": '"' + note["revision_id"] + '"'},
    ).json()
    replay = find(tenant, "durable", limit=1, cursor=first["next_cursor"]).json()
    assert all(hit["target_id"] != note["id"] for hit in replay["items"])
    handle = url + "/evidence/note/" + second["evidence_id"]
    assert client.get(handle).json()["text"] == "Distinct durable authored evidence."
    assert (
        client.delete(
            url + "/notes/" + note["id"], headers={"If-Match": '"' + saved["revision_id"] + '"'}
        ).status_code
        == 202
    )
    assert client.get(handle).status_code == 404
    assert cleanup_one(tenant["engine"])
    with tenant["engine"].connect() as conn:
        for table in [note_chunks, note_indexes]:
            assert (
                conn.scalar(
                    select(func.count()).select_from(table).where(table.c.note_id == note["id"])
                )
                == 0
            )


def test_literal_query_syntax_scope_and_empty_authored_evidence(tenant: dict[str, Any]) -> None:
    empty = new_note(tenant, "Titleonly sentinel")
    code = new_note(tenant, "Code identifiers", "def publish_index():\n    return durable_lease\n")
    for _ in range(2):
        assert index_one(tenant["engine"], "note", tenant["workspace"])
    assert find(tenant, "TITLEONLY").json()["items"][0]["target_id"] == empty["id"]
    blank = find(tenant, "sentinel").json()["items"][0]
    proof = tenant["client"].get(base(tenant) + "/evidence/note/" + blank["evidence_id"]).json()
    assert proof["text"] == "" and proof["start_char"] == proof["end_char"] == 0
    assert find(tenant, "publish_index").json()["items"][0]["target_id"] == code["id"]
    assert len(find(tenant, "sentinel OR publish_index").json()["items"]) == 2
    assert find(tenant, "sentinel publish_index").json()["items"] == []
    assert find(tenant, "-sentinel").json()["items"] == []
    assert find(tenant, "sentinel -titleonly").json()["items"] == []
    assert upload(tenant, data=b"Scoped sentinel source.").status_code == 202
    assert run(tenant) and index_one(tenant["engine"], "source", tenant["workspace"])
    hit = find(tenant, "sentinel", filters={"types": ["source"]}).json()["items"][0]
    scoped = find(tenant, "sentinel", filters={"source_ids": [hit["target_id"]]}).json()["items"]
    assert len(scoped) == 1 and scoped[0]["target_type"] == "source"


def test_snapshot_bounds_expiration_and_actor_binding(tenant: dict[str, Any]) -> None:
    import base64
    import json
    from datetime import timedelta

    from itsdangerous import TimestampSigner
    from sqlalchemy import func, insert, update

    from fieldnotes.persistence.schema import memberships, now, search_snapshots, sessions, uid
    from fieldnotes.retrieval.indexing import expire_snapshots

    for number in range(2):
        new_note(tenant, f"Snapshot {number}", "A durable result.")
        assert index_one(tenant["engine"], "note", tenant["workspace"])
    first = find(tenant, "durable", limit=1).json()
    sid = uid()
    with tenant["admin"].begin() as conn:
        conn.execute(
            insert(memberships).values(
                workspace_id=tenant["workspace"], user_id=tenant["other_user"]
            )
        )
        conn.execute(
            insert(sessions).values(
                id=sid, user_id=tenant["other_user"], expires_at=now() + timedelta(hours=1)
            )
        )
    cookie = (
        TimestampSigner(tenant["settings"].session_secret)
        .sign(base64.b64encode(json.dumps({"sid": sid}).encode()))
        .decode()
    )
    tenant["client"].cookies.set("fieldnotes_session", cookie)
    assert find(tenant, "durable", limit=1, cursor=first["next_cursor"]).status_code == 400
    assert find(tenant, "durable").status_code == 200
    tenant["client"].cookies.set("fieldnotes_session", tenant["cookie"])
    for _ in range(22):
        assert find(tenant, "durable").status_code == 200
    with tenant["engine"].connect() as conn:
        assert (
            conn.scalar(
                select(func.count())
                .select_from(search_snapshots)
                .where(
                    search_snapshots.c.workspace_id == tenant["workspace"],
                    search_snapshots.c.actor_id == tenant["user"],
                )
            )
            == 20
        )
    assert find(tenant, "durable", limit=1, cursor=first["next_cursor"]).status_code == 410
    with tenant["admin"].begin() as conn:
        conn.execute(
            update(search_snapshots)
            .where(
                search_snapshots.c.workspace_id == tenant["workspace"],
                search_snapshots.c.actor_id == tenant["user"],
            )
            .values(expires_at=now() - timedelta(seconds=1))
        )
    expire_snapshots(tenant["engine"])
    with tenant["engine"].connect() as conn:
        remaining = (
            conn.execute(
                select(search_snapshots).where(
                    search_snapshots.c.workspace_id == tenant["workspace"]
                )
            )
            .mappings()
            .all()
        )
        assert len(remaining) == 1 and remaining[0]["actor_id"] == tenant["other_user"]
        assert set(remaining[0]["entries"][0]) == {"id", "target_type"}


def test_database_rejects_forged_ranges_and_cross_workspace_manifest(
    tenant: dict[str, Any],
) -> None:
    import pytest
    from sqlalchemy import func
    from sqlalchemy.exc import DBAPIError

    from fieldnotes.persistence.schema import note_indexes
    from fieldnotes.retrieval.indexing import publish_index

    note = new_note(tenant, "Immutable boundary", "Café 𝄞 canonical authored words.")
    with pytest.raises(DBAPIError), tenant["engine"].begin() as conn:
        publish_index(
            conn,
            "note",
            tenant["workspace"],
            note["id"],
            note["revision_id"],
            "Forged canonical quotation.",
        )
    with pytest.raises(DBAPIError), tenant["engine"].begin() as conn:
        publish_index(
            conn,
            "note",
            tenant["other"],
            note["id"],
            note["revision_id"],
            "Café 𝄞 canonical authored words.",
        )
    with tenant["engine"].connect() as conn:
        assert (
            conn.scalar(
                select(func.count())
                .select_from(note_indexes)
                .where(note_indexes.c.note_id == note["id"])
            )
            == 0
        )
    assert index_one(tenant["engine"], "note", tenant["workspace"])
    assert find(tenant, "canonical").json()["items"][0]["target_id"] == note["id"]
