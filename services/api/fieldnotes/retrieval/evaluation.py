"""Versioned retrieval labels and passage-level scoring; no model judge."""

import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from fieldnotes.domain.access import DomainError
from fieldnotes.ingestion.text import NORMALIZATION, canonicalize

ROOT = Path(__file__).resolve().parents[4]
EVALUATOR = "exact-gold-span-v1"
CUTOFFS = (5, 10, 20)
Kind = Literal["source", "note"]


class EvaluationError(ValueError):
    """A safe diagnostic without query/source text or database credentials."""


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Span(StrictModel):
    id: str
    start_char: int = Field(ge=0)
    end_char: int = Field(gt=0)
    quote: str


class Origin(StrictModel):
    url: str = Field(pattern=r"^https://github\.com/[^/]+/[^/]+/blob/[0-9a-f]{40}/.+$")
    license_url: str = Field(pattern=r"^https://github\.com/[^/]+/[^/]+/blob/[0-9a-f]{40}/.+$")
    license_path: str
    license_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    license: Literal["MIT", "PostgreSQL"]


class Document(StrictModel):
    id: str = Field(min_length=1, max_length=100)
    kind: Kind
    workspace_id: str
    title: str
    path: str
    revision_id: str
    generation_id: str | None
    sha256: str
    spans: list[Span]
    origin: Origin | None = None


class Corpus(StrictModel):
    schema_version: Literal["fieldnotes.retrieval-corpus.v1", "fieldnotes.retrieval-corpus.v2"]
    synthetic: bool
    documents: list[Document]
    collections: dict[str, list[str]]
    tags: dict[str, list[str]]


def all_types() -> list[Kind]:
    return ["source", "note"]


class Case(StrictModel):
    id: str = Field(pattern=r"^Q[0-9]{2,3}$")
    split: Literal["tuning", "holdout"]
    category: Literal[
        "exact",
        "paraphrase",
        "no-answer",
        "scope",
        "unicode",
        "identifier",
        "mixed-scope",
        "disagreement",
        "untrusted",
    ]
    workspace_id: str
    query: str = Field(min_length=1, max_length=1000)
    source_ids: list[str] = Field(default_factory=list)
    collection_ids: list[str] = Field(default_factory=list)
    tag_ids: list[str] = Field(default_factory=list)
    types: list[Kind] = Field(default_factory=all_types)
    expected_span_ids: list[str]
    answerable: bool
    adjudication: str

    def filters(self) -> dict[str, Any]:
        return {
            key: getattr(self, key)
            for key in [
                "source_ids",
                "collection_ids",
                "tag_ids",
                "types",
            ]
        }


class Cases(StrictModel):
    schema_version: Literal["fieldnotes.retrieval-cases.v1"]
    cases: list[Case]


@dataclass(frozen=True)
class Suite:
    corpus: Corpus
    cases: list[Case]
    bodies: dict[str, str]
    corpus_sha256: str
    cases_sha256: str

    @property
    def documents(self) -> dict[str, Document]:
        return {document.id: document for document in self.corpus.documents}

    @property
    def spans(self) -> dict[str, tuple[str, Span]]:
        return {
            span.id: (document.id, span)
            for document in self.corpus.documents
            for span in document.spans
        }


def allows(suite: Suite, case: Case, document: Document) -> bool:
    return (
        document.workspace_id == case.workspace_id
        and document.kind in case.types
        and (not case.source_ids or document.kind == "source" and document.id in case.source_ids)
        and all(document.id in suite.corpus.collections[label] for label in case.collection_ids)
        and all(document.id in suite.corpus.tags[label] for label in case.tag_ids)
    )


def load_suite(root: Path = ROOT, *, dataset: Literal["starter", "public"] = "starter") -> Suite:
    root = root.resolve()
    directory = root / ("evals/public" if dataset == "public" else "evals")
    corpus_bytes = (directory / "corpus.json").read_bytes()
    cases_bytes = (directory / "cases.json").read_bytes()
    corpus = Corpus.model_validate_json(corpus_bytes)
    cases = Cases.model_validate_json(cases_bytes).cases
    public = dataset == "public"
    expected_schema = (
        "fieldnotes.retrieval-corpus.v2" if public else "fieldnotes.retrieval-corpus.v1"
    )
    if corpus.schema_version != expected_schema or corpus.synthetic == public:
        raise EvaluationError("Corpus origin/schema does not match the selected dataset")
    bodies: dict[str, str] = {}
    fingerprint = hashlib.sha256(corpus_bytes)
    seen_spans: set[str] = set()
    for document in corpus.documents:
        path = (root / document.path).resolve()
        allowed = (
            [root / "evals/public/sources"]
            if public
            else [root / "examples/sources", root / "evals/notes"]
        )
        if not path.is_relative_to(root) or not any(path.is_relative_to(p) for p in allowed):
            raise EvaluationError("Unsafe evaluation fixture path")
        if public:
            origin = document.origin
            if origin is None or document.kind != "source":
                raise EvaluationError("Public documents require source attribution")
            license_path = (root / origin.license_path).resolve()
            if (
                not license_path.is_relative_to(root / "evals/public/licenses")
                or not license_path.is_relative_to(root)
                or origin.url.split("/")[:7] != origin.license_url.split("/")[:7]
            ):
                raise EvaluationError("Unsafe or inconsistent public license attribution")
            license_bytes = license_path.read_bytes()
            if hashlib.sha256(license_bytes).hexdigest() != origin.license_sha256:
                raise EvaluationError("Public license hash changed")
            fingerprint.update(license_bytes)
        elif document.origin is not None:
            raise EvaluationError("Synthetic documents cannot claim public attribution")
        data = path.read_bytes()
        body = data.decode("utf-8")
        if hashlib.sha256(data).hexdigest() != document.sha256:
            raise EvaluationError("Evaluation fixture hash changed; review the labels")
        try:
            canonical = canonicalize(data)
        except DomainError:
            raise EvaluationError("Invalid canonical evaluation fixture") from None
        if canonical != body:
            raise EvaluationError("Gold offsets require canonical NFC/LF fixture text")
        if document.id in bodies or bool(document.generation_id) != (document.kind == "source"):
            raise EvaluationError("Duplicate document or invalid typed version")
        bodies[document.id] = body
        fingerprint.update(data)
        for span in document.spans:
            if (
                span.id in seen_spans
                or not 0 <= span.start_char < span.end_char <= len(body)
                or body[span.start_char : span.end_char] != span.quote
            ):
                raise EvaluationError("Duplicate or inconsistent gold span")
            seen_spans.add(span.id)
    suite = Suite(
        corpus, cases, bodies, fingerprint.hexdigest(), hashlib.sha256(cases_bytes).hexdigest()
    )
    for labels in [corpus.collections, corpus.tags]:
        for members in labels.values():
            if (
                not members
                or len(set(members)) != len(members)
                or any(member not in suite.documents for member in members)
                or len({suite.documents[member].workspace_id for member in members}) != 1
            ):
                raise EvaluationError("Invalid or cross-workspace fixture organization")
    seen: set[str] = set()
    for case in cases:
        if case.id in seen or case.answerable != bool(case.expected_span_ids):
            raise EvaluationError("Duplicate case or inconsistent answerability")
        seen.add(case.id)
        if (
            not case.types
            or len(set(case.types)) != len(case.types)
            or len(set(case.expected_span_ids)) != len(case.expected_span_ids)
        ):
            raise EvaluationError("Invalid case types or duplicate gold labels")
        for key, labels in [("collection_ids", corpus.collections), ("tag_ids", corpus.tags)]:
            ids = getattr(case, key)
            if len(set(ids)) != len(ids) or any(label not in labels for label in ids):
                raise EvaluationError("Invalid case label scope")
            for label in ids:
                if suite.documents[labels[label][0]].workspace_id != case.workspace_id:
                    raise EvaluationError("Inaccessible case label scope")
        if (
            case.workspace_id not in {d.workspace_id for d in corpus.documents}
            or len(set(case.source_ids)) != len(case.source_ids)
            or any(
                source not in suite.documents
                or suite.documents[source].kind != "source"
                or suite.documents[source].workspace_id != case.workspace_id
                for source in case.source_ids
            )
        ):
            raise EvaluationError("Invalid case workspace/source scope")
        for span_id in case.expected_span_ids:
            if span_id not in suite.spans or not allows(
                suite, case, suite.documents[suite.spans[span_id][0]]
            ):
                raise EvaluationError("Gold evidence falls outside the requested scope")
    if len(cases) < 50 or {c.split for c in cases} != {"tuning", "holdout"}:
        raise EvaluationError("Versioned suites require at least fifty cases and both splits")
    return suite


def score_case(case: Case, hits: list[dict[str, Any]], suite: Suite) -> dict[str, Any]:
    covered: set[str] = set()
    reciprocal = 0.0
    recalls: dict[str, float | None] = {}
    duplicate_count = 0
    for rank, hit in enumerate(hits, 1):
        matched = {
            span_id
            for span_id in case.expected_span_ids
            if suite.spans[span_id][0] == hit["document_id"]
            and hit["start_char"] <= suite.spans[span_id][1].start_char
            and hit["end_char"] >= suite.spans[span_id][1].end_char
        }
        covered |= matched
        if matched and not reciprocal:
            reciprocal = 1 / rank
        if any(
            previous["text_sha256"] == hit["text_sha256"]
            or (
                previous["document_id"] == hit["document_id"]
                and previous["start_char"] < hit["end_char"]
                and hit["start_char"] < previous["end_char"]
            )
            for previous in hits[: rank - 1]
        ):
            duplicate_count += 1
        if rank in CUTOFFS:
            recalls[str(rank)] = (
                len(covered) / len(case.expected_span_ids) if case.answerable else None
            )
    for cutoff in CUTOFFS:
        recalls.setdefault(
            str(cutoff), len(covered) / len(case.expected_span_ids) if case.answerable else None
        )
    return {
        "id": case.id,
        "split": case.split,
        "category": case.category,
        "answerable": case.answerable,
        "recall": recalls,
        "reciprocal_rank": reciprocal if case.answerable else None,
        "covered_span_ids": sorted(covered),
        "returned": len(hits),
        "duplicate_burden": duplicate_count / len(hits) if hits else 0.0,
        "ranking": hits,
    }


def aggregate(rows: list[dict[str, Any]]) -> dict[str, Any]:
    def mean(values: list[float]) -> float | None:
        return sum(values) / len(values) if values else None

    positive = [row for row in rows if row["answerable"]]
    negative = [row for row in rows if not row["answerable"]]
    return {
        "cases": len(rows),
        "answerable_cases": len(positive),
        "no_answer_cases": len(negative),
        "recall": {str(k): mean([r["recall"][str(k)] for r in positive]) for k in CUTOFFS},
        "mrr": mean([r["reciprocal_rank"] for r in positive]),
        "duplicate_burden": mean([r["duplicate_burden"] for r in rows]),
        "no_answer_cases_with_candidates": sum(row["returned"] > 0 for row in negative),
    }


def quality_report(
    suite: Suite, rows: list[dict[str, Any]], retriever: str, chunker: str
) -> dict[str, Any]:
    report = {
        "schema_version": "fieldnotes.retrieval-report.v1",
        "evaluator_version": EVALUATOR,
        "corpus_sha256": suite.corpus_sha256,
        "cases_sha256": suite.cases_sha256,
        "retriever_version": retriever,
        "chunker_version": chunker,
        "normalization_version": NORMALIZATION,
        "embedding_profile": None,
        "mode": "keyword",
        "scope_violations": 0,
        "provenance_errors": 0,
        "summary": aggregate(rows),
        "splits": {
            split: aggregate([row for row in rows if row["split"] == split])
            for split in ["tuning", "holdout"]
        },
        "categories": {
            category: aggregate([row for row in rows if row["category"] == category])
            for category in sorted({row["category"] for row in rows})
        },
        "cases": rows,
    }
    if not suite.corpus.synthetic:
        report["corpus_kind"] = "public-technical-documents"
        report["label_review"] = "agent-authored; independent review pending"
    return report


def check_baseline(actual: dict[str, Any], baseline: dict[str, Any]) -> None:
    for field in [
        "schema_version",
        "evaluator_version",
        "corpus_sha256",
        "cases_sha256",
        "chunker_version",
        "normalization_version",
        "mode",
        "embedding_profile",
    ]:
        if actual.get(field) != baseline.get(field):
            raise EvaluationError("Baseline identity changed; record and review a new baseline")
    if actual["scope_violations"] or actual["provenance_errors"]:
        raise EvaluationError("Retrieval violated scope or exact provenance")
    expected = {row["id"]: row for row in baseline["cases"]}
    if set(expected) != {row["id"] for row in actual["cases"]}:
        raise EvaluationError("Baseline case coverage changed")
    for row in actual["cases"]:
        before = expected[row["id"]]
        if row["answerable"]:
            values = [(row["recall"][str(k)], before["recall"][str(k)]) for k in CUTOFFS]
            values.append((row["reciprocal_rank"], before["reciprocal_rank"]))
            if any(now + 1e-12 < previous for now, previous in values):
                raise EvaluationError("Retrieval quality regressed on case " + row["id"])
