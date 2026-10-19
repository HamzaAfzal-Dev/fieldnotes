"""Fixed synthetic answer evaluation; semantic judgments require explicit review."""

import argparse
import hashlib
import json
import os
import time
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from fieldnotes.config import Settings
from fieldnotes.providers import answer_process, candidate_answers
from fieldnotes.providers import ollama_answers as local
from fieldnotes.providers.answers import (
    POLICY,
    PROMPT_VERSION,
    REPAIR_POLICY,
    prompt,
    validate_output,
)

ROOT = Path(__file__).resolve().parents[4]
DIRECTORY = ROOT / "evals/answers"
CORPUS_SHA256 = "b728c5d2d5ad466b8117b7b73012849671d9fb1021b74d75d874f4b632a7090f"


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Document(Strict):
    id: str
    title: str = Field(min_length=1, max_length=200)
    text: str = Field(min_length=1, max_length=4000)
    target_type: Literal["source", "note"]
    workspace: Literal["local", "foreign"]
    sha256: str


class Case(Strict):
    id: str
    split: Literal["tuning", "holdout"]
    category: Literal["direct", "paraphrase", "identifier", "disagreement", "negative"]
    question: str = Field(min_length=1, max_length=1000)
    scope: Literal["selected_sources", "workspace"]
    documents: list[str] = Field(min_length=1, max_length=8)
    excluded_documents: list[str]
    expected_status: Literal["complete", "insufficient_evidence"]
    required_facets: list[str]
    disagreement: bool


class Corpus(Strict):
    schema_version: Literal["fieldnotes.answer-corpus.v1"]
    provenance: str
    documents: list[Document]
    cases: list[Case]
    rubric: dict[str, float]
    split_policy: str


def digest(value: Any) -> str:
    return hashlib.sha256(
        json.dumps(value, ensure_ascii=False, sort_keys=True).encode()
    ).hexdigest()


def load_corpus() -> Corpus:
    raw = (DIRECTORY / "corpus.json").read_bytes()
    lock = json.loads((DIRECTORY / "lock.json").read_text())
    if hashlib.sha256(raw).hexdigest() != CORPUS_SHA256 or lock["corpus_sha256"] != CORPUS_SHA256:
        raise ValueError("Frozen corpus changed; create a separately versioned evaluation")
    corpus = Corpus.model_validate_json(raw)
    docs = {doc.id: doc for doc in corpus.documents}
    if len(docs) != len(corpus.documents):
        raise ValueError("Duplicate document")
    for doc in docs.values():
        if hashlib.sha256(doc.text.encode()).hexdigest() != doc.sha256:
            raise ValueError("Changed evidence version")
    if {case.id for case in corpus.cases} != {f"Q{i:02}" for i in range(1, 51)} or len(
        corpus.cases
    ) != 50:
        raise ValueError("Incomplete case set")
    if Counter(case.split for case in corpus.cases) != {"tuning": 20, "holdout": 30}:
        raise ValueError("Changed split")
    for case in corpus.cases:
        if len(set(case.documents)) != len(case.documents) or set(case.documents) & set(
            case.excluded_documents
        ):
            raise ValueError("Invalid scope")
        for identifier in case.documents:
            doc = docs[identifier]
            if doc.workspace != "local" or (
                case.scope == "selected_sources" and doc.target_type != "source"
            ):
                raise ValueError("Evidence outside allowed scope")
        if (case.expected_status == "complete") != bool(case.required_facets):
            raise ValueError("Invalid expectation")
    return corpus


def packet_for(
    corpus: Corpus, case: Case, *, snapshot: dict[str, Any] | None = None
) -> dict[str, Any]:
    docs = {doc.id: doc for doc in corpus.documents}
    packet = prompt(
        case.question,
        [
            {
                "citation_id": f"E{index + 1}",
                "target_type": docs[identifier].target_type,
                "title": docs[identifier].title,
                "text": docs[identifier].text,
                "evidence_id": identifier,
                "revision_id": docs[identifier].sha256,
                "text_sha256": docs[identifier].sha256,
            }
            for index, identifier in enumerate(case.documents)
        ],
    )
    if snapshot is not None:
        packet["policy"] = snapshot["policy"]
        packet["version"] = snapshot["packet_version"]
    return packet


def cases_for(corpus: Corpus, selection: str = "all") -> list[Case]:
    if selection not in {"all", "tuning"}:
        raise ValueError("Unknown evaluation selection")
    return [c for c in corpus.cases if selection == "all" or c.split == "tuning"]


def configuration(
    corpus: Corpus | None = None,
    *,
    selection: str = "all",
    candidate: bool = False,
    timeout_seconds: int = 60,
) -> dict[str, Any]:
    if (
        type(timeout_seconds) is not int
        or not 1 <= timeout_seconds <= 3600
        or (not candidate and timeout_seconds != 60)
    ):
        raise ValueError("Extended timeout is restricted to explicit candidate evaluation")
    corpus = corpus or load_corpus()
    cases_for(corpus, selection)
    adapter = candidate_answers if candidate else local
    policy = candidate_answers.POLICY if candidate else POLICY
    packet_version = candidate_answers.PACKET_VERSION if candidate else PROMPT_VERSION
    snapshot = {"policy": policy, "packet_version": packet_version}
    return {
        **({"selection": selection} if selection != "all" else {}),
        "backend": "ollama",
        "model": adapter.MODEL,
        "model_digest": adapter.MODEL_DIGEST,
        "runtime": adapter.RUNTIME_VERSION,
        "prompt_version": adapter.VERSION,
        "provider_id": adapter.profile(768, timeout_seconds),
        "protocol_sha256": digest([policy, REPAIR_POLICY, adapter.VERSION]),
        "output_limit": 768,
        "deadline_seconds": timeout_seconds,
        "repair_enabled": False,
        "policy": policy,
        "repair_policy": REPAIR_POLICY,
        "packet_version": packet_version,
        "profile_format": "ollama-qwen3-v1",
        "validation_version": "evidence-output-v1",
        "context_limit": adapter.CONTEXT,
        "packet_reservations": {
            c.id: adapter.input_bound(packet_for(corpus, c, snapshot=snapshot)) + 768
            for c in corpus.cases
        },
    }


class Observation(Strict):
    case_id: str
    packet_sha256: str
    outcome: Literal["started", "valid", "invalid_output", "provider_error"]
    output: dict[str, Any] | None
    output_sha256: str
    input_tokens: int | None
    output_tokens: int | None
    reserved_tokens: int
    charged_tokens: int
    usage_estimated: bool
    seconds: float | None


class Run(Strict):
    schema_version: Literal["fieldnotes.answer-run.v1"]
    corpus_sha256: str
    configuration: dict[str, Any]
    fixture_only: Literal[True]
    max_reserved_tokens: int
    started_at: str
    complete: bool
    observations: list[Observation]


def validate_run(run: Run, corpus: Corpus, *, complete: bool = True) -> None:
    cfg = run.configuration
    required = {
        "backend",
        "model",
        "model_digest",
        "runtime",
        "prompt_version",
        "provider_id",
        "protocol_sha256",
        "output_limit",
        "deadline_seconds",
        "repair_enabled",
        "policy",
        "repair_policy",
        "packet_version",
        "profile_format",
        "validation_version",
        "context_limit",
        "packet_reservations",
    }
    selected = cases_for(corpus, cfg.get("selection", "all"))
    shape = required | ({"selection"} if "selection" in cfg else set())
    if run.corpus_sha256 != CORPUS_SHA256 or set(cfg) != shape:
        raise ValueError("Run corpus or configuration shape changed")
    if (
        cfg["backend"] != "ollama"
        or cfg["model"] not in {"qwen3:1.7b", "qwen3:4b", "qwen3:8b"}
        or cfg["profile_format"] != "ollama-qwen3-v1"
        or cfg["validation_version"] != "evidence-output-v1"
        or cfg["repair_enabled"] is not False
        or cfg["output_limit"] != 768
        or cfg["context_limit"] != 8192
        or type(cfg["deadline_seconds"]) is not int
        or not 1 <= cfg["deadline_seconds"] <= 3600
    ):
        raise ValueError("Unsupported historical evaluation protocol")
    material = [
        cfg["model_digest"],
        cfg["runtime"],
        cfg["prompt_version"],
        cfg["context_limit"],
        cfg["output_limit"],
        cfg["deadline_seconds"],
        cfg["repair_policy"],
    ]
    encoded = (
        json.dumps(material, ensure_ascii=False, separators=(",", ":"))
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
    )
    expected = (
        "ollama-"
        + cfg["runtime"]
        + "-"
        + cfg["model"].replace(":", "-")
        + "-"
        + hashlib.sha256(encoded.encode()).hexdigest()[:24]
    )
    if cfg["provider_id"] != expected or cfg["protocol_sha256"] != digest(
        [cfg["policy"], cfg["repair_policy"], cfg["prompt_version"]]
    ):
        raise ValueError("Changed recorded provider or policy snapshot")
    if set(cfg["packet_reservations"]) != {c.id for c in corpus.cases}:
        raise ValueError("Incomplete context budget snapshot")
    if complete and (not run.complete or len(run.observations) != len(selected)):
        raise ValueError("Incomplete runs cannot be scored")
    if [o.case_id for o in run.observations] != [c.id for c in selected[: len(run.observations)]]:
        raise ValueError("Missing, duplicated or reordered observations")
    for case, row in zip(selected, run.observations, strict=False):
        packet = packet_for(corpus, case, snapshot=cfg)
        reserved = cfg["packet_reservations"][case.id]
        if type(reserved) is not int or not 768 < reserved <= cfg["context_limit"]:
            raise ValueError("Invalid recorded context bound")
        bound = reserved - 768
        if (
            row.packet_sha256 != digest(packet)
            or row.output_sha256 != digest(row.output)
            or row.reserved_tokens != bound + 768
            or not 0 <= row.charged_tokens <= row.reserved_tokens
        ):
            raise ValueError("Changed packet, output or usage")
        if row.outcome == "valid":
            if row.output is None or validate_output(row.output, packet) != row.output:
                raise ValueError("Unvalidated stored output")
        elif row.output is not None:
            raise ValueError("Rejected prose must not be retained")
        if row.outcome in {"valid", "invalid_output"} and row.input_tokens is None:
            raise ValueError("Completed outputs require verified usage")
        if row.outcome == "started" and row.input_tokens is not None:
            raise ValueError("Unfinished intent cannot claim completed usage")
        if row.input_tokens is not None:
            if (
                row.output_tokens is None
                or not 0 < row.input_tokens <= bound
                or not 0 < row.output_tokens <= 768
                or row.usage_estimated
                or row.charged_tokens != row.input_tokens + row.output_tokens
            ):
                raise ValueError("Invalid measured usage")
        elif (
            row.output_tokens is not None
            or not row.usage_estimated
            or row.charged_tokens != row.reserved_tokens
        ):
            raise ValueError("Unknown usage must retain its upper-bound charge")
        if complete and row.outcome == "started":
            raise ValueError("Unfinished call")
    if sum(o.reserved_tokens for o in run.observations) > run.max_reserved_tokens:
        raise ValueError("Run exceeds explicit evaluation budget")


def save(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    with temporary.open("w") as handle:
        handle.write(json.dumps(value, ensure_ascii=False, indent=2) + "\n")
        handle.flush()
        os.fsync(handle.fileno())
    temporary.replace(path)
    directory_fd = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(directory_fd)
    finally:
        os.close(directory_fd)


def generate_run(
    path: Path,
    *,
    resume: bool = False,
    budget: int = 300_000,
    selection: str = "all",
    candidate: bool = False,
    timeout_seconds: int = 60,
) -> Run:
    corpus = load_corpus()
    selected = cases_for(corpus, selection)
    adapter = candidate_answers if candidate else local
    identity = configuration(
        corpus, selection=selection, candidate=candidate, timeout_seconds=timeout_seconds
    )
    packets = [packet_for(corpus, case, snapshot=identity) for case in selected]
    reserves = [adapter.input_bound(packet) + 768 for packet in packets]
    if any(amount > local.CONTEXT for amount in reserves) or sum(reserves) > budget:
        raise ValueError("Frozen suite exceeds the explicit context/evaluation budget")
    values: dict[str, Any] = {"_env_file": None}
    config = Settings(
        **values,
        environment="local",
        answer_backend="ollama",
        answer_max_output_tokens=768,
        answer_timeout_seconds=60,
    )
    if path.exists():
        if not resume:
            raise ValueError("Refusing to overwrite a run; use --resume")
        run = Run.model_validate_json(path.read_text())
        validate_run(run, corpus, complete=False)
        if run.configuration != configuration(
            corpus, selection=selection, candidate=candidate, timeout_seconds=timeout_seconds
        ):
            raise ValueError("Resume cannot mix model or prompt configurations")
        if budget != run.max_reserved_tokens:
            raise ValueError("Resume budget changed")
        for row in run.observations:
            if row.outcome == "started":
                row.outcome = "provider_error"  # Never repeat an ambiguous call.
        save(path, run.model_dump())
    else:
        run = Run(
            schema_version="fieldnotes.answer-run.v1",
            corpus_sha256=CORPUS_SHA256,
            configuration=configuration(
                corpus, selection=selection, candidate=candidate, timeout_seconds=timeout_seconds
            ),
            fixture_only=True,
            max_reserved_tokens=budget,
            started_at=datetime.now(UTC).isoformat(),
            complete=False,
            observations=[],
        )
    for case, packet, reserve in zip(
        selected[len(run.observations) :],
        packets[len(run.observations) :],
        reserves[len(run.observations) :],
        strict=True,
    ):
        row = Observation(
            case_id=case.id,
            packet_sha256=digest(packet),
            outcome="started",
            output=None,
            output_sha256=digest(None),
            input_tokens=None,
            output_tokens=None,
            reserved_tokens=reserve,
            charged_tokens=reserve,
            usage_estimated=True,
            seconds=None,
        )
        run.observations.append(row)
        save(path, run.model_dump())  # Durable intent before inference; resume cannot replay it.
        before = time.monotonic()
        try:
            if candidate and timeout_seconds != 60:
                result = answer_process.generate(
                    packet,
                    config,
                    lambda: True,
                    candidate=True,
                    candidate_timeout_seconds=timeout_seconds,
                )
            elif candidate:
                result = answer_process.generate(packet, config, lambda: True, candidate=True)
            else:
                result = answer_process.generate(packet, config, lambda: True)
            incoming, outgoing = result["input_tokens"], result["output_tokens"]
            if (
                type(incoming) is not int
                or type(outgoing) is not int
                or not 0 < incoming <= reserve - 768
                or not 0 < outgoing <= 768
            ):
                raise ValueError("Invalid usage")
            row.input_tokens, row.output_tokens = incoming, outgoing
            row.charged_tokens, row.usage_estimated = incoming + outgoing, False
            try:
                row.output = validate_output(result["output"], packet)
                row.outcome = "valid"
            except (ValueError, TypeError):
                row.outcome = "invalid_output"
        except Exception:
            row.outcome = "provider_error"
        row.output_sha256 = digest(row.output)
        row.seconds = round(time.monotonic() - before, 3)
        save(path, run.model_dump())
        print(f"{case.id}: {row.outcome}; {row.charged_tokens} tokens", flush=True)
    run.complete = True
    validate_run(run, corpus)
    save(path, run.model_dump())
    return run


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["generate"])
    parser.add_argument("--output", type=Path, default=ROOT / ".data/evals/answers-run.json")
    parser.add_argument("--resume", action="store_true")
    parser.add_argument(
        "--candidate",
        action="store_true",
        help="Fixed staged 8B adapter, synthetic evaluation only",
    )
    parser.add_argument("--selection", choices=["all", "tuning"], default="all")
    parser.add_argument(
        "--timeout-seconds",
        type=int,
        default=60,
        help="Candidate evaluation stall guard, up to 3600; not a quality threshold",
    )
    parser.add_argument("--max-reserved-tokens", type=int, default=300_000)
    args = parser.parse_args()
    try:
        generate_run(
            args.output,
            resume=args.resume,
            budget=args.max_reserved_tokens,
            selection=args.selection,
            candidate=args.candidate,
            timeout_seconds=args.timeout_seconds,
        )
    except KeyboardInterrupt:
        raise SystemExit(
            "Stopped; interrupted work retains its upper-bound charge. Use --resume."
        ) from None
    except Exception:
        raise SystemExit(
            "Answer evaluation failed; inspect the bounded run artifact, not private logs."
        ) from None


if __name__ == "__main__":
    main()
