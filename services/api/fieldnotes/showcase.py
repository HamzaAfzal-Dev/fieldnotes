"""Add a fictional research library through the running loopback app; never reset data."""

import argparse
import getpass
import json
import sys
import time
from pathlib import Path
from typing import Any

import httpx

ORIGIN = "http://localhost:5183"
ROOT = Path(__file__).resolve().parents[3]
PREFIX = "/api/v1/workspaces/local-workspace"


def pdf(body: str) -> bytes:
    """Small text-only multipage PDF, with standard Helvetica and ASCII escaping."""
    import textwrap

    lines = [part for line in body.splitlines() for part in (textwrap.wrap(line, 86) or [""])]
    pages = [lines[i : i + 46] for i in range(0, len(lines), 46)]
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    children = []
    for page in pages:
        page_id = len(objects) + 1
        children.append(f"{page_id} 0 R")
        objects.append(
            (
                "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
                "/Resources << /Font << /F1 3 0 R >> >> "
                f"/Contents {page_id + 1} 0 R >>"
            ).encode()
        )
        content = b"BT /F1 10 Tf 45 750 Td 14 TL\n"
        for line in page:
            escaped = (
                line.encode("ascii", "replace")
                .replace(b"\\", b"\\\\")
                .replace(b"(", b"\\(")
                .replace(b")", b"\\)")
            )
            content += b"(" + escaped + b") Tj T*\n"
        content += b"ET"
        objects.append(
            f"<< /Length {len(content)} >>\nstream\n".encode() + content + b"\nendstream"
        )
    objects[1] = f"<< /Type /Pages /Count {len(pages)} /Kids [{' '.join(children)}] >>".encode()
    output = b"%PDF-1.4\n"
    offsets = [0]
    for i, obj in enumerate(objects, 1):
        offsets.append(len(output))
        output += f"{i} 0 obj\n".encode() + obj + b"\nendobj\n"
    start = len(output)
    output += f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode()
    output += b"".join(f"{offset:010d} 00000 n \n".encode() for offset in offsets[1:])
    return (
        output
        + f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{start}\n%%EOF\n".encode()
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--answers",
        action="store_true",
        help="Opt in to up to three real Groq calls using only fictional showcase sources",
    )
    args = parser.parse_args()
    dataset = json.loads((ROOT / "examples/showcase/library.json").read_text())
    version = dataset["version"]
    with httpx.Client(
        base_url=ORIGIN, headers={"Origin": ORIGIN}, timeout=30, trust_env=False
    ) as client:

        def call(method: str, path: str, **kwargs: Any) -> Any:
            response = client.request(method, path, **kwargs)
            if response.is_error:
                # Do not echo response bodies; the app may contain the user's private data.
                raise RuntimeError(f"Showcase request failed: {method} {response.status_code}")
            return response.json()

        def keyed(method: str, path: str, key: str, **kwargs: Any) -> Any:
            return call(method, path, headers={"Idempotency-Key": f"{version}-{key}"}, **kwargs)

        def wait(path: str, field: str, done: set[str], failed: set[str]) -> Any:
            deadline = time.monotonic() + 180
            while time.monotonic() < deadline:
                result = call("GET", path)
                if result[field] in done:
                    return result
                if result[field] in failed:
                    raise RuntimeError(
                        "Showcase processing failed; inspect the application's job status"
                    )
                time.sleep(0.5)
            raise RuntimeError(
                "Showcase processing remains pending; rerun safely after the worker recovers"
            )

        auth = call("GET", "/api/v1/auth/config")
        if auth.get("password_login"):
            if not sys.stdin.isatty():
                raise SystemExit(
                    "Password-protected deployment: run this command in a terminal "
                    "to sign in privately."
                )
            email = input(
                "Owner email (" + auth.get("contact_email", "") + "): "
            ).strip() or auth.get("contact_email", "")
            password = getpass.getpass("Owner password (not displayed): ")
            call("POST", "/api/v1/auth/password", json={"email": email, "password": password})
            password = ""
            if "local-workspace" not in {
                row["id"] for row in call("GET", "/api/v1/me")["workspaces"]
            }:
                raise SystemExit(
                    "This additive showcase targets only the owner's built local workspace."
                )
        else:
            call("POST", "/api/v1/auth/local")
        labels: dict[str, dict[str, str]] = {}
        for kind, field in (("collections", "collection"), ("tags", "tags")):
            labels[kind] = {}
            cursor = None
            while True:
                page = call("GET", PREFIX + "/" + kind, params={"cursor": cursor} if cursor else {})
                labels[kind].update({r["name"]: r["id"] for r in page["items"]})
                cursor = page.get("next_cursor")
                if not cursor:
                    break
            names = (
                {x[field] for x in dataset["sources"] + dataset["notes"]}
                if field == "collection"
                else {name for x in dataset["sources"] + dataset["notes"] for name in x["tags"]}
            )
            for name in sorted(names):
                if name not in labels[kind]:
                    labels[kind][name] = call("POST", PREFIX + "/" + kind, json={"name": name})[
                        "id"
                    ]

        def organize(kind: str, item_id: str, item: Any) -> None:
            path = f"{PREFIX}/{kind}/{item_id}/organization"
            current = call("GET", path)
            # Merge labels, preserving any user additions when the command is rerun.
            collections = set(current["collection_ids"]) | {
                labels["collections"][item["collection"]]
            }
            tags = set(current["tag_ids"]) | {labels["tags"][name] for name in item["tags"]}
            if collections == set(current["collection_ids"]) and tags == set(current["tag_ids"]):
                return
            call(
                "PUT",
                path,
                headers={"If-Match": f'"{current["metadata_revision"]}"'},
                json={"collection_ids": sorted(collections), "tag_ids": sorted(tags)},
            )

        notes = {}
        for item in dataset["notes"]:
            note = keyed(
                "POST",
                PREFIX + "/notes",
                "note-" + item["key"],
                json={"title": item["title"], "markdown_body": item["body"]},
            )
            notes[item["key"]] = note["id"]
            organize("notes", note["id"], item)
        print(f"Showcase notes accepted: {len(notes)}", flush=True)
        sources = {}
        for item in dataset["sources"]:
            is_pdf = item["format"] == "pdf"
            data = pdf(item["body"]) if is_pdf else item["body"].encode()
            imported = keyed(
                "POST",
                PREFIX + "/imports",
                "source-" + item["key"],
                data={"title": item["title"]},
                files={
                    "file": (
                        item["key"] + (".pdf" if is_pdf else ".md"),
                        data,
                        "application/pdf" if is_pdf else "text/markdown",
                    )
                },
            )
            source_id = imported["id"]
            wait(
                f"{PREFIX}/sources/{source_id}",
                "processing_state",
                {"ready"},
                {"failed", "cancelled", "deleted"},
            )
            sources[item["key"]] = source_id
            organize("sources", source_id, item)
            text = call("GET", f"{PREFIX}/sources/{source_id}/text", params={"limit": 16000})
            # PDF line wrapping inserts newlines; choose a short exact phrase that remains intact.
            quote = (
                item["quote"]
                if not is_pdf
                else item["quote"].split(" in this")[0].split(" and ")[0][:60].rstrip()
            )
            start = text["text"].find(quote)
            if start < 0:
                # For PDF quotations use an exact extracted line, never reconstructed source text.
                quote = next(
                    line.strip()
                    for line in text["text"].splitlines()
                    if len(line.strip()) > 45 and not line.startswith("#")
                )
                start = text["text"].index(quote)
            existing = call("GET", PREFIX + "/annotations", params={"source_id": source_id})
            if not any(row.get("note_id") == notes[item["key"]] for row in existing["items"]):
                keyed(
                    "POST",
                    PREFIX + "/annotations",
                    "quote-" + item["key"],
                    json={
                        "source_id": source_id,
                        "generation_id": text["generation_id"],
                        "start_char": start,
                        "end_char": start + len(quote),
                        "exact_quote": quote,
                        "note_id": notes[item["key"]],
                        "commentary": (
                            "Showcase commentary: inspect the limitations "
                            "before generalizing this fictional observation."
                        ),
                    },
                )
            keyed(
                "POST",
                PREFIX + "/source-links",
                "source-note-" + item["key"],
                json={
                    "from_kind": "source",
                    "from_id": source_id,
                    "to_kind": "note",
                    "to_id": notes[item["key"]],
                    "relation_type": "related",
                    "explanation": (
                        "This fictional observation is the evidence "
                        "discussed in the attached authored interpretation."
                    ),
                },
            )
            print("Source processed and annotated: " + item["key"], flush=True)
        for left, right, relation in [
            ("retrieval", "counter", "contrasts"),
            ("retry", "lease", "extends"),
            ("shade", "coolroof", "contrasts"),
            ("quotes", "revisions", "related"),
            ("deletion", "lease", "extends"),
            ("water", "equity", "related"),
        ]:
            keyed(
                "POST",
                PREFIX + "/links",
                f"note-link-{left}-{right}",
                json={
                    "from_note_id": notes[left],
                    "to_note_id": notes[right],
                    "relation_type": relation,
                    "explanation": (
                        "Compare the evidence, assumptions and "
                        "limits in these two authored interpretations."
                    ),
                },
            )
            keyed(
                "POST",
                PREFIX + "/source-links",
                f"source-link-{left}-{right}",
                json={
                    "from_kind": "source",
                    "from_id": sources[left],
                    "to_kind": "source",
                    "to_id": sources[right],
                    "relation_type": relation,
                    "explanation": (
                        "These fictional reports address a "
                        "connected question from different perspectives."
                    ),
                },
            )
        # Publish a second actual original after attaching the first-generation quotation.
        history_path = f"{PREFIX}/sources/{sources['revisions']}"
        history = call("GET", history_path + "/generations")["items"]
        if len(history) == 1:
            item = next(row for row in dataset["sources"] if row["key"] == "revisions")
            current = call("GET", history_path)
            if current["current_revision_id"] == history[0]["revision_id"]:
                updated = item["body"] + (
                    "\n## Revision two: follow-up\n\n"
                    "This fictional follow-up clarifies that the three-day recommendation "
                    "applies to temporary processing files, not authored research notes. "
                    "The original report remains available in reader history.\n"
                )
                call(
                    "POST",
                    history_path + "/revisions",
                    headers={
                        "Idempotency-Key": f"{version}-replacement",
                        "If-Match": f'"{history[0]["revision_id"]}"',
                    },
                    files={"file": ("revisions-v2.md", updated.encode(), "text/markdown")},
                )
                wait(history_path, "processing_state", {"ready"}, {"failed", "cancelled"})
                print("Source history published; original quotation remains pinned", flush=True)
        if args.answers:
            usage = call("GET", PREFIX + "/settings")["answers"]
            if usage["backend"] != "groq" or not usage["provider_id"]:
                raise RuntimeError(
                    "A configured Groq provider is required for real showcase answers"
                )
            for index, (question, keys, query) in enumerate(
                [
                    (
                        "What protects publication when a worker lease expires?",
                        ["lease", "retry"],
                        "lease",
                    ),
                    (
                        (
                            "What limitations prevent the bus-stop survey "
                            "from proving that trees caused cooler pavement?"
                        ),
                        ["shade"],
                        "pavement",
                    ),
                    (
                        "Does the cool-roof report establish a reduction in heat-related illness?",
                        ["coolroof"],
                        "illness",
                    ),
                ]
            ):
                hits = call(
                    "POST",
                    PREFIX + "/search",
                    json={
                        "query": query,
                        "mode": "keyword",
                        "limit": 8,
                        "filters": {
                            "types": ["source"],
                            "source_ids": [sources[key] for key in keys],
                        },
                    },
                )["items"]
                if not hits:
                    raise RuntimeError("Showcase evidence is not indexed yet; rerun after indexing")
                run = keyed(
                    "POST",
                    PREFIX + "/answers",
                    f"answer-passages-{index}",
                    json={
                        "question": question,
                        "evidence": [
                            {"target_type": hit["target_type"], "evidence_id": hit["evidence_id"]}
                            for hit in hits
                        ],
                        "consent": True,
                        "allow_repair": False,
                        "provider_id": usage["provider_id"],
                    },
                )
                result = wait(
                    PREFIX + "/answers/" + run["id"],
                    "status",
                    {"complete", "insufficient_evidence"},
                    {"failed", "cancelled"},
                )
                print("Real Groq showcase answer: " + result["status"], flush=True)
        call("POST", "/api/v1/auth/logout")
        print(
            f"Showcase ready: {len(sources)} sources, {len(notes)} notes, "
            "12 pinned annotations, 24 connections; existing data preserved."
        )


if __name__ == "__main__":
    main()
