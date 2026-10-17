"""Frozen synthetic stress suite v1: long evidence and >50 competing documents.

All writing is invented here; no downloads, private material or model-generated labels.
Changes alter the corpus/case digests and require explicit baseline review.
"""

import hashlib
import json
import tempfile
from pathlib import Path
from typing import Any, Literal, TypedDict

from fieldnotes.retrieval.evaluation import Suite, load_suite

TOPICS = [
    ("Irrigation trials", "drip emitters", "soil moisture", "valve pressure"),
    ("Bird counts", "reed warblers", "dawn transects", "observation distance"),
    ("Ceramic glazes", "kiln shelves", "firing temperature", "mineral pigments"),
    ("Lighthouse records", "lamp lenses", "visibility reports", "keeper shifts"),
    ("Bread experiments", "sourdough starters", "proofing temperature", "flour hydration"),
    ("Tram simulations", "station arrivals", "passenger counts", "platform dwell time"),
    ("Moth surveys", "light traps", "wing markings", "night temperature"),
    ("Seed catalogues", "germination trays", "seed provenance", "storage humidity"),
    ("Rain gauges", "collection funnels", "daily rainfall", "wind exposure"),
    ("Bookbinding trials", "linen thread", "paper grain", "spine flexibility"),
    ("Tidal observations", "harbour markers", "water height", "lunar phase"),
    ("Network measurements", "packet arrivals", "clock offsets", "transmission delay"),
]


class LongDocument(TypedDict):
    id: str
    title: str
    kind: Literal["source", "note"]
    context: str
    observations: str
    evidence: list[tuple[str, str]]
    phrase: str


# Each tuple defines the gold wording and independently authored recovery question.
LONG_DOCUMENTS: list[LongDocument] = [
    {
        "id": "wetland-protocol",
        "title": "Wetland field protocol",
        "kind": "source",
        "context": "pond samples, conductivity meters, inlet sediment and field notebooks",
        "observations": "The observer records water depth, wind direction and the sample location",
        "evidence": [
            (
                "The conductivity meter is checked against the sealed reference solution before "
                "the first pond sample; an unstable reading requires a second calibration.",
                "How do field workers check the instrument before measuring pond conductivity?",
            ),
            (
                "The reference pond is sampled before the inlet so that sediment disturbed at "
                "the inlet cannot alter the comparison.",
                "Why does the wetland team visit the comparison pond before the inlet?",
            ),
        ],
        "phrase": "sealed reference solution",
    },
    {
        "id": "archive-handbook",
        "title": "Archive recovery exercise",
        "kind": "note",
        "context": "photographic prints, drying racks, shelf maps and accession envelopes",
        "observations": "The recorder compares the shelf map with the accession envelope",
        "evidence": [
            (
                "Damp photographic prints in this fictional exercise are separated with "
                "polyester mesh; the accession envelope stays beside the drying rack.",
                "What keeps damp photographs apart while preserving their archive identity?",
            ),
            (
                "A pencil shelf map records each temporary location before any box leaves "
                "the storeroom, allowing the original arrangement to be reconstructed.",
                "How can archivists reconstruct the arrangement after moving boxes out?",
            ),
        ],
        "phrase": "polyester mesh",
    },
    {
        "id": "mesh-deployment",
        "title": "Field mesh deployment log",
        "kind": "source",
        "context": "radio relays, packet sequence numbers, battery readings and clock drift",
        "observations": "The technician records the relay location and the battery voltage",
        "evidence": [
            (
                "A relay rejects a packet whose sequence number precedes its persisted high-water "
                "mark, even when the sender presents a newer wall-clock timestamp.",
                "How does a relay reject an old packet when the sender clock says it is newer?",
            ),
            (
                "A spare battery is connected before the exhausted pack is disconnected, "
                "preserving the relay's volatile neighbour table during the exchange.",
                "How does the field team replace batteries without losing relay neighbours?",
            ),
        ],
        "phrase": "persisted high-water mark",
    },
    {
        "id": "oral-history-ledger",
        "title": "Oral history exercise ledger",
        "kind": "note",
        "context": (
            "interview recordings, participant pseudonyms, consent cards and transcript access"
        ),
        "observations": "The interviewer records the room identifier and the microphone position",
        "evidence": [
            (
                "The fictional interview ledger stores the participant's pseudonym beside the "
                "transcript; the name-to-pseudonym key is kept in a separate locked cabinet.",
                "How are interview transcripts separated from participants' real names?",
            ),
            (
                "A withdrawn interview is removed from the listening catalogue immediately; "
                "the pending transcript job checks the withdrawal ledger before publishing.",
                "What stops a transcript job from publishing an interview after withdrawal?",
            ),
        ],
        "phrase": "separate locked cabinet",
    },
]


def load_stress_suite() -> Suite:
    starter = load_suite()
    # Preserve the frozen v1 byte identity when v2 adds public-source attribution.
    corpus = starter.corpus.model_dump(exclude={"documents": {"__all__": {"origin"}}})
    cases = [case.model_dump() for case in starter.cases]
    bodies = {document.path: starter.bodies[document.id] for document in starter.corpus.documents}

    def add_document(
        identifier: str, title: str, body: str, kind: str, workspace: str, quotes: list[str]
    ) -> dict[str, Any]:
        path = f"evals/notes/{identifier}.md"
        bodies[path] = body
        document = {
            "id": identifier,
            "title": title,
            "kind": kind,
            "workspace_id": workspace,
            "path": path,
            "revision_id": identifier + "-rev-1",
            "generation_id": identifier + "-gen-1" if kind == "source" else None,
            "sha256": hashlib.sha256(body.encode()).hexdigest(),
            "spans": [
                {
                    "id": f"{identifier}:evidence-{i}",
                    "quote": quote,
                    "start_char": body.index(quote),
                    "end_char": body.index(quote) + len(quote),
                }
                for i, quote in enumerate(quotes)
            ],
        }
        corpus["documents"].append(document)
        return document

    for topic_number, (title, subject, measure, condition) in enumerate(TOPICS):
        for sample in range(7):
            identifier = f"stress-{topic_number:02}-{sample}"
            body = (
                f"# {title}: station {sample}\n\nSynthetic observation series {identifier}.\n\n"
                f"This notebook compares {subject} using {measure}. The recorder varies "
                f"{condition} at station {sample} and keeps the original measurements. "
                "A missing observation remains blank rather than being filled "
                "from another station.\n\n"
                f"The morning reading was {sample + 11}; the afternoon reading was {sample + 17}. "
                "These invented numbers describe only this exercise "
                "and establish no general result.\n"
            )
            add_document(
                identifier,
                f"{title}: station {sample}",
                body,
                "note" if sample % 3 == 0 else "source",
                "ws_beta" if sample == 6 else "ws_alpha",
                [],
            )

    for spec in LONG_DOCUMENTS:
        identifier, kind = str(spec["id"]), str(spec["kind"])
        quotes = [pair[0] for pair in spec["evidence"]]
        body = f"# {spec['title']}\n\nInvented training document; not operational advice.\n\n"
        for section in range(3):
            body += f"## Observation block {section + 1}\n\n"
            for observation in range(24):
                body += (
                    f"{spec['observations']} at position {observation + 1} in block {section + 1}. "
                    f"The surrounding record concerns {spec['context']}. "
                    "The original entry is retained with its time and station identifier.\n\n"
                )
            if section < 2:
                body += f"## Decision {section + 1}\n\n{quotes[section]}\n\n"
        document = add_document(identifier, str(spec["title"]), body, kind, "ws_alpha", quotes)
        label = identifier + "-collection"
        tag = identifier + "-tag"
        corpus["collections"][label] = [identifier]
        corpus["tags"][tag] = [identifier]
        requests = [
            (str(spec["evidence"][0][1]), 0, "paraphrase", {}),
            (str(spec["evidence"][1][1]), 1, "paraphrase", {}),
            ('"' + str(spec["phrase"]) + '"', 0, "exact", {}),
            (
                str(spec["evidence"][1][1]),
                1,
                "scope",
                {"source_ids": [identifier]}
                if kind == "source"
                else {"types": ["note"], "collection_ids": [label], "tag_ids": [tag]},
            ),
        ]
        for query, span_index, category, filters in requests:
            cases.append(
                {
                    "id": f"Q{len(cases) + 1:02}",
                    "workspace_id": "ws_alpha",
                    "query": query,
                    "split": "holdout" if len(cases) % 3 == 1 else "tuning",
                    "category": category,
                    "expected_span_ids": [document["spans"][span_index]["id"]],
                    "answerable": True,
                    "adjudication": "The quoted decision explicitly supplies the fact.",
                    **filters,
                }
            )
    for identifier in ["wetland-protocol", "oral-history-ledger"]:
        document = next(d for d in corpus["documents"] if d["id"] == identifier)
        cases.append(
            {
                "id": f"Q{len(cases) + 1:02}",
                "workspace_id": "ws_alpha",
                "query": document["spans"][0]["quote"].split(";", 1)[0],
                "split": "holdout",
                "category": "mixed-scope",
                "types": [document["kind"]],
                "collection_ids": [identifier + "-collection"],
                "tag_ids": [identifier + "-tag"],
                "expected_span_ids": [document["spans"][0]["id"]],
                "answerable": True,
                "adjudication": "Both labels select only this document and its exact decision.",
            }
        )
    for query in [
        "What colour was the wetland team's helicopter?",
        "Which interview participant won the synthetic astronomy prize?",
    ]:
        cases.append(
            {
                "id": f"Q{len(cases) + 1:02}",
                "workspace_id": "ws_alpha",
                "query": query,
                "split": "tuning",
                "category": "no-answer",
                "answerable": False,
                "expected_span_ids": [],
                "adjudication": "No fixture states the requested fact.",
            }
        )

    with tempfile.TemporaryDirectory(prefix="fieldnotes-stress-fixtures-") as temporary:
        root = Path(temporary)
        for path, body in bodies.items():
            destination = root / path
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_text(body)
        (root / "evals/corpus.json").write_text(json.dumps(corpus, sort_keys=True))
        (root / "evals/cases.json").write_text(
            json.dumps(
                {
                    "schema_version": "fieldnotes.retrieval-cases.v1",
                    "cases": cases,
                },
                sort_keys=True,
            )
        )
        return load_suite(root)
