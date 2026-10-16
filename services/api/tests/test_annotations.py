import hashlib
from typing import Any

from sqlalchemy import select

from fieldnotes.persistence.schema import annotations
from tests.test_search import new_note
from tests.test_sources import base, run, upload
from tests.test_sources import remove as remove_source


def setup(tenant: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    raw = "# Original\n\nCafé 𝄞 学習. Exact source evidence.\n\n<script>unsafe()</script>"
    source = upload(tenant, data=raw.encode()).json()
    assert run(tenant)
    reader = tenant["client"].get(base(tenant) + "/sources/" + source["id"] + "/text").json()
    quote = "𝄞 学習. Exact source evidence."
    start = reader["text"].index(quote)
    return source, {
        "source_id": source["id"],
        "generation_id": reader["generation_id"],
        "start_char": start,
        "end_char": start + len(quote),
        "exact_quote": quote,
        "commentary": "My interpretation stays separate.",
        "note_id": None,
    }


def create(
    tenant: dict[str, Any], payload: dict[str, Any], key: str = "synthetic-annotation"
) -> Any:
    return tenant["client"].post(
        base(tenant) + "/annotations", json=payload, headers={"Idempotency-Key": key}
    )


def test_quote_commentary_note_reference_replay_and_revision_conflict(
    tenant: dict[str, Any],
) -> None:
    source, payload = setup(tenant)
    note = new_note(tenant, "Authored interpretation", "My authored words.")
    payload["note_id"] = note["id"]
    response = create(tenant, payload)
    assert response.status_code == 201
    saved = response.json()
    assert saved["quote_sha256"] == hashlib.sha256(payload["exact_quote"].encode()).hexdigest()
    assert saved["prefix"].endswith("Café ") and saved["suffix"].startswith("\n\n<script>")
    assert create(tenant, payload).json()["id"] == saved["id"]
    assert create(tenant, payload | {"commentary": "Changed retry"}).status_code == 409
    url = base(tenant) + "/annotations/" + saved["id"]
    assert tenant["client"].get(url).headers["etag"] == response.headers["etag"]
    assert tenant["client"].put(url, json={"commentary": "New"}).status_code == 428
    updated = tenant["client"].put(
        url,
        json={"commentary": "A saved interpretation.", "note_id": note["id"]},
        headers={"If-Match": response.headers["etag"]},
    )
    assert updated.status_code == 200
    assert (
        tenant["client"]
        .put(
            url, json={"commentary": "Losing draft"}, headers={"If-Match": response.headers["etag"]}
        )
        .status_code
        == 412
    )
    listing = (
        tenant["client"].get(base(tenant) + "/annotations", params={"note_id": note["id"]}).json()
    )
    assert listing["items"][0]["commentary"] == "A saved interpretation."
    assert (
        tenant["client"].get(base(tenant) + "/notes/" + note["id"]).json()["revision_id"]
        == note["revision_id"]
    )
    assert source["id"] in saved["reader_url"] and saved["generation_id"] in saved["reader_url"]


def test_source_deletion_redacts_quote_and_commentary_before_cleanup(
    tenant: dict[str, Any],
) -> None:
    source, payload = setup(tenant)
    note = new_note(tenant, "Independent authored note", "Keep my authored writing.")
    saved = create(tenant, payload | {"note_id": note["id"]}).json()
    remove_source(tenant, source)
    url = base(tenant) + "/annotations/" + saved["id"]
    assert tenant["client"].get(url).status_code == 404
    assert (
        tenant["client"]
        .put(
            url,
            json={"commentary": "Late edit"},
            headers={"If-Match": '"' + saved["revision_id"] + '"'},
        )
        .status_code
        == 404
    )
    assert create(tenant, payload | {"note_id": note["id"]}).status_code == 410
    note_list = tenant["client"].get(base(tenant) + "/annotations", params={"note_id": note["id"]})
    assert note_list.json()["items"] == [{"id": saved["id"], "state": "source_deleted"}]
    with tenant["engine"].connect() as conn:
        row = (
            conn.execute(select(annotations).where(annotations.c.id == saved["id"]))
            .mappings()
            .one()
        )
        assert all(row[key] == "" for key in ["exact_quote", "prefix", "suffix", "commentary"])
        assert row["generation_id"] is None
    assert run(tenant)
    assert tenant["client"].get(url).status_code == 404
    assert (
        tenant["client"].get(base(tenant) + "/notes/" + note["id"]).json()["markdown_body"]
        == "Keep my authored writing."
    )


def test_remove_preconditions_retry_and_note_deletion_detachment(tenant: dict[str, Any]) -> None:
    from fieldnotes.domain.deletions import cleanup_one

    source, payload = setup(tenant)
    note = new_note(tenant, "Temporary note")
    saved = create(tenant, payload | {"note_id": note["id"]}).json()
    assert (
        tenant["client"]
        .delete(
            base(tenant) + "/notes/" + note["id"],
            headers={"If-Match": '"' + note["revision_id"] + '"'},
        )
        .status_code
        == 202
    )
    assert cleanup_one(tenant["engine"], tenant["workspace"])
    url = base(tenant) + "/annotations/" + saved["id"]
    current = tenant["client"].get(url)
    assert (
        current.json()["note_id"] is None
        and current.json()["exact_quote"] == payload["exact_quote"]
    )
    assert tenant["client"].delete(url).status_code == 428
    assert (
        tenant["client"]
        .delete(url, headers={"If-Match": '"' + saved["revision_id"] + '"'})
        .status_code
        == 412
    )
    for _ in range(2):
        assert (
            tenant["client"].delete(url, headers={"If-Match": current.headers["etag"]}).status_code
            == 204
        )
    assert tenant["client"].get(url).status_code == 404
    assert create(tenant, payload | {"note_id": note["id"]}).status_code == 410
    assert (
        tenant["client"]
        .get(base(tenant) + "/annotations", params={"source_id": source["id"]})
        .json()["items"]
        == []
    )


def test_all_annotation_routes_deny_other_workspace_and_forged_references(
    tenant: dict[str, Any],
) -> None:
    from sqlalchemy import update

    from fieldnotes.persistence.schema import memberships

    _, payload = setup(tenant)
    saved = create(tenant, payload).json()
    client, url = tenant["client"], base(tenant)
    alien = base(tenant, tenant["other"]) + "/annotations"
    for method, suffix, data in [
        ("GET", "?source_id=" + payload["source_id"], None),
        ("GET", "/note-candidates", None),
        ("GET", "/" + saved["id"], None),
        ("POST", "", payload),
        ("PUT", "/" + saved["id"], {"commentary": "No"}),
        ("DELETE", "/" + saved["id"], None),
    ]:
        response = client.request(
            method,
            alien + suffix,
            json=data,
            headers={"Idempotency-Key": "foreign", "If-Match": '"' + saved["revision_id"] + '"'},
        )
        assert response.status_code == 404
        assert "Exact source evidence" not in response.text
    assert client.get(url + "/annotations", params={"source_id": "missing"}).status_code == 404
    assert client.get(url + "/annotations", params={"note_id": "missing"}).status_code == 404
    assert create(tenant, payload | {"source_id": "missing"}, "missing").status_code == 404
    assert create(tenant, payload | {"generation_id": "missing"}, "generation").status_code == 404
    assert create(tenant, payload | {"note_id": "missing"}, "note").status_code == 404
    assert (
        create(tenant, payload | {"exact_quote": "Invented quotation"}, "quote").status_code == 422
    )
    assert create(tenant, payload | {"end_char": 2_000_000}, "range").status_code == 422
    assert create(tenant, payload | {"commentary": "x" * 5001}, "long").status_code == 422
    assert create(tenant, payload | {"start_char": True}, "bool").status_code == 422
    assert client.post(url + "/annotations", json=payload).status_code == 400
    assert (
        client.post(
            url + "/annotations", json=payload, headers={"Origin": "https://untrusted.test"}
        ).status_code
        == 403
    )
    with tenant["admin"].begin() as conn:
        conn.execute(
            update(memberships)
            .where(memberships.c.workspace_id == tenant["workspace"])
            .values(status="revoked")
        )
    assert client.get(url + "/annotations/" + saved["id"]).status_code == 404
    assert create(tenant, payload).status_code == 404


def test_database_anchor_guard_rollback_and_concurrent_revision_edits(
    tenant: dict[str, Any],
) -> None:
    from concurrent.futures import ThreadPoolExecutor

    import pytest
    from sqlalchemy import func, update
    from sqlalchemy.exc import DBAPIError

    from fieldnotes.domain.access import DomainError
    from fieldnotes.domain.annotations import create as create_domain
    from fieldnotes.domain.annotations import edit

    _, payload = setup(tenant)
    with pytest.raises(RuntimeError), tenant["engine"].begin() as conn:
        create_domain(conn, tenant["user"], tenant["workspace"], payload, "rollback")
        raise RuntimeError("synthetic crash before commit")
    with tenant["engine"].connect() as conn:
        assert (
            conn.scalar(
                select(func.count())
                .select_from(annotations)
                .where(annotations.c.workspace_id == tenant["workspace"])
            )
            == 0
        )
    saved = create(tenant, payload).json()
    with pytest.raises(DBAPIError), tenant["engine"].begin() as conn:
        conn.execute(
            update(annotations)
            .where(
                annotations.c.workspace_id == tenant["workspace"], annotations.c.id == saved["id"]
            )
            .values(exact_quote="Forged")
        )

    def save(comment: str) -> int:
        try:
            with tenant["engine"].begin() as conn:
                edit(
                    conn,
                    tenant["user"],
                    tenant["workspace"],
                    saved["id"],
                    '"' + saved["revision_id"] + '"',
                    comment,
                    None,
                )
            return 200
        except DomainError as exc:
            return exc.status

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(save, ["First interpretation", "Second interpretation"])) == [
            200,
            412,
        ]


def test_old_generation_pinning_survives_active_pointer_change(tenant: dict[str, Any]) -> None:
    from sqlalchemy import insert, update

    from fieldnotes.persistence.schema import source_generations, sources, uid

    source, payload = setup(tenant)
    saved = create(tenant, payload).json()
    with tenant["admin"].begin() as conn:
        original = dict(
            conn.execute(
                select(source_generations).where(
                    source_generations.c.id == payload["generation_id"]
                )
            )
            .mappings()
            .one()
        )
        original.update(
            id=uid(),
            canonical_text="Replacement extraction with different wording.",
            canonical_sha256=hashlib.sha256(
                b"Replacement extraction with different wording."
            ).hexdigest(),
            canonical_length=len("Replacement extraction with different wording."),
            pipeline_version="synthetic-replacement-v2",
        )
        conn.execute(insert(source_generations).values(**original))
        conn.execute(
            update(sources)
            .where(sources.c.workspace_id == tenant["workspace"], sources.c.id == source["id"])
            .values(active_generation_id=original["id"])
        )
    pinned = tenant["client"].get(base(tenant) + "/annotations/" + saved["id"]).json()
    assert not pinned["is_current"] and pinned["exact_quote"] == payload["exact_quote"]
    assert pinned["generation_id"] == payload["generation_id"]
    text = (
        tenant["client"]
        .get(
            base(tenant) + "/sources/" + source["id"] + "/text",
            params={"generation_id": pinned["generation_id"], "start_char": pinned["start_char"]},
        )
        .json()
    )
    assert text["text"].startswith(pinned["exact_quote"])


def test_pdf_annotation_preserves_original_page_and_rejects_cross_page(
    tenant: dict[str, Any],
) -> None:
    from tests.pdf_fixtures import research_pdf
    from tests.test_pdf import upload_pdf

    source = upload_pdf(tenant, research_pdf(blank_middle=True))
    assert run(tenant)
    client, url = tenant["client"], base(tenant)
    page = client.get(url + "/sources/" + source["id"] + "/text", params={"page_number": 3}).json()
    quote = "Second reading"
    payload = {
        "source_id": source["id"],
        "generation_id": page["generation_id"],
        "start_char": page["start_char"],
        "end_char": page["start_char"] + len(quote),
        "exact_quote": quote,
    }
    result = create(tenant, payload)
    assert result.status_code == 201
    assert result.json()["page_number"] == 3 and "page_number=3" in result.json()["reader_url"]
    with tenant["engine"].connect() as conn:
        from fieldnotes.persistence.schema import source_generations

        canonical = conn.scalar(
            select(source_generations.c.canonical_text).where(
                source_generations.c.id == page["generation_id"]
            )
        )
    start = page["start_char"] - 2
    cross = payload | {"start_char": start, "exact_quote": canonical[start : payload["end_char"]]}
    assert create(tenant, cross, "cross").status_code == 422


def test_scoped_cursor_pagination_and_title_only_note_choices(tenant: dict[str, Any]) -> None:
    from fieldnotes.domain.notes import write_note

    _, payload = setup(tenant)
    url, client = base(tenant) + "/annotations", tenant["client"]
    for number in range(51):
        assert (
            create(
                tenant, payload | {"commentary": str(number)}, "annotation-" + str(number)
            ).status_code
            == 201
        )
    first = client.get(url, params={"source_id": payload["source_id"]}).json()
    assert len(first["items"]) == 50 and first["has_more"]
    second = client.get(
        url, params={"source_id": payload["source_id"], "cursor": first["next_cursor"]}
    ).json()
    assert len(second["items"]) == 1 and not second["has_more"]
    assert first["items"][0]["id"] != second["items"][0]["id"]
    with tenant["engine"].begin() as conn:
        for number in range(51):
            write_note(
                conn,
                tenant["workspace"],
                tenant["user"],
                f"Synthetic choice {number}",
                "Private body must not be listed.",
                key="choice-" + str(number),
            )
    choices = client.get(url + "/note-candidates").json()
    assert len(choices["items"]) == 50 and choices["has_more"]
    assert all(set(item) == {"id", "title"} for item in choices["items"])
    assert "Private body" not in str(choices)
    assert (
        len(
            client.get(url + "/note-candidates", params={"cursor": choices["next_cursor"]}).json()[
                "items"
            ]
        )
        == 1
    )
    assert (
        client.get(url + "/note-candidates", params={"cursor": first["next_cursor"]}).status_code
        == 400
    )
    assert (
        client.get(
            url, params={"note_id": choices["items"][0]["id"], "cursor": first["next_cursor"]}
        ).status_code
        == 400
    )
    assert (
        client.get(
            url, params={"source_id": payload["source_id"], "cursor": "tampered"}
        ).status_code
        == 400
    )


def test_create_delete_race_cannot_resurrect_quotation(tenant: dict[str, Any]) -> None:
    import threading
    from concurrent.futures import ThreadPoolExecutor, TimeoutError

    import pytest

    from fieldnotes.domain.annotations import create as create_domain
    from fieldnotes.domain.sources import delete_source

    source, payload = setup(tenant)
    published, deleting, release = threading.Event(), threading.Event(), threading.Event()

    def publish() -> dict[str, Any]:
        with tenant["engine"].begin() as conn:
            result = create_domain(
                conn, tenant["user"], tenant["workspace"], payload, "racing-create"
            )
            published.set()
            assert release.wait(5)
        return result

    def erase() -> None:
        deleting.set()
        with tenant["engine"].begin() as conn:
            delete_source(
                conn,
                tenant["user"],
                tenant["workspace"],
                source["id"],
                '"' + source["current_revision_id"] + '"',
            )

    with ThreadPoolExecutor(max_workers=2) as pool:
        creating = pool.submit(publish)
        assert published.wait(5)
        deletion = pool.submit(erase)
        assert deleting.wait(5)
        try:
            with pytest.raises(TimeoutError):
                deletion.result(timeout=0.05)
        finally:
            release.set()
        saved = creating.result(timeout=5)
        deletion.result(timeout=5)
    assert tenant["client"].get(base(tenant) + "/annotations/" + saved["id"]).status_code == 404
    assert create(tenant, payload, "racing-create").status_code == 410
    with tenant["engine"].connect() as conn:
        row = (
            conn.execute(select(annotations).where(annotations.c.id == saved["id"]))
            .mappings()
            .one()
        )
        assert row["state"] == "source_deleted" and row["exact_quote"] == row["commentary"] == ""
    assert run(tenant)


def test_foreign_note_and_generation_references_and_raw_fk_guard(tenant: dict[str, Any]) -> None:
    import pytest
    from sqlalchemy import insert
    from sqlalchemy.exc import DBAPIError

    from fieldnotes.domain.notes import write_note
    from fieldnotes.persistence.schema import uid

    _, payload = setup(tenant)
    with tenant["engine"].begin() as conn:
        alien = write_note(
            conn,
            tenant["other"],
            tenant["other_user"],
            "Other private note",
            "Other private body.",
            key="foreign-note",
        )
    assert create(tenant, payload | {"note_id": alien["id"]}, "foreign-note").status_code == 404
    second = upload(tenant, key="second-source", data=b"Another source body.").json()
    assert run(tenant)
    assert create(tenant, payload | {"source_id": second["id"]}, "wrong-parent").status_code == 404
    saved = create(tenant, payload).json()
    with tenant["engine"].connect() as conn:
        stored = dict(
            conn.execute(select(annotations).where(annotations.c.id == saved["id"]))
            .mappings()
            .one()
        )
    for changes in [
        {"note_id": alien["id"]},
        {"source_id": second["id"]},
        {"exact_quote": "Forged", "end_char": payload["start_char"] + 6},
    ]:
        with pytest.raises(DBAPIError), tenant["engine"].begin() as conn:
            conn.execute(insert(annotations).values(**(stored | {"id": uid()} | changes)))
