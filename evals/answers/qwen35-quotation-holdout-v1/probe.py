"""Single-use frozen quotation holdout; subsequent runs are explicitly regression only."""

import argparse
import hashlib
import json
import os
import subprocess
import time
from pathlib import Path

from fieldnotes.config import Settings
from fieldnotes.providers import answer_models as models
from fieldnotes.providers import answer_process
from fieldnotes.providers import ollama_answers as local
from fieldnotes.providers import qwen35_answers as quoted
from fieldnotes.retrieval.answer_evaluation import Corpus, digest, packet_for, save

FOLDER = Path(__file__).resolve().parent
CORPUS_SHA256 = "7262a358065bb36eddaf8bc5f810fd02229c05e2c2edad0db1acb3ed0c489616"


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--regression-output", type=Path)
    args = parser.parse_args()
    lock = json.loads((FOLDER / "lock.json").read_text())
    if (
        sha(FOLDER / "corpus.json") != CORPUS_SHA256
        or lock["corpus_sha256"] != CORPUS_SHA256
    ):
        raise ValueError("Frozen corpus changed")
    if sha(FOLDER / "adjudication.json") != lock["adjudication_sha256"]:
        raise ValueError("Frozen annotations changed")
    corpus = Corpus.model_validate_json((FOLDER / "corpus.json").read_text())
    if len(corpus.cases) != 50 or any(case.split != "holdout" for case in corpus.cases):
        raise ValueError("Expected fifty held-out cases")
    docs = {doc.id: doc for doc in corpus.documents}
    for doc in docs.values():
        if hashlib.sha256(doc.text.encode()).hexdigest() != doc.sha256:
            raise ValueError("Evidence changed")
    for case in corpus.cases:
        if any(docs[key].workspace != "local" for key in case.documents):
            raise ValueError("Excluded evidence entered a packet")
    config = Settings(
        _env_file=None,
        environment="test",
        answer_backend="ollama",
        answer_models=",".join(models.MODELS),
        answer_model="qwen3.5:4b",
        answer_timeout_seconds=3600,
    )
    if (
        models.identity(config) != lock["provider_id"]
        or quoted.VERSION != lock["prompt_version"]
    ):
        raise ValueError("Holdout cannot qualify a different model profile")
    packets = [(case, packet_for(corpus, case)) for case in corpus.cases]
    reservation = sum(quoted.input_bound(packet) + 768 for _, packet in packets)
    if reservation > lock["maximum_reserved_tokens"] or any(
        quoted.input_bound(packet) + 768 > 8192
        or any(len(item["text"]) > quoted.PASSAGE_CHARS for item in packet["evidence"])
        for _, packet in packets
    ):
        raise ValueError("Offline/context/quotation budget exceeded")
    revision = subprocess.run(
        ["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=True
    ).stdout.strip()
    empty = {"question": "", "evidence": []}
    prefix, suffix = quoted.raw_prompt(empty).split(local.encoded(empty))
    record = {
        "schema_version": "fieldnotes.quotation-holdout-run.v1",
        "scope": "Synthetic fixed-evidence quotation selection; author reviewed",
        "fresh_holdout": args.regression_output is None,
        "freeze_git_revision": revision,
        "corpus_sha256": CORPUS_SHA256,
        "lock_sha256": sha(FOLDER / "lock.json"),
        "adjudication_sha256": sha(FOLDER / "adjudication.json"),
        "model_name": config.answer_model,
        "model_digest": models.MODELS[config.answer_model],
        "tag_manifest": models.TAG_MANIFEST,
        "runtime_version": local.RUNTIME_VERSION,
        "provider_id": models.identity(config),
        "prompt_version": quoted.VERSION,
        "prompt_prefix": prefix,
        "prompt_suffix": suffix,
        "response_format": quoted.FORMAT,
        "runtime_options": models.RUNTIME_OPTIONS,
        "output_limit": 768,
        "timeout_seconds": 3600,
        "maximum_reserved_tokens": lock["maximum_reserved_tokens"],
        "reserved_tokens": reservation,
        "cases": [],
        "finished": False,
    }
    path = args.regression_output or FOLDER / lock["first_run_output"]
    if (
        args.regression_output is not None
        and path.resolve() == (FOLDER / "run.json").resolve()
    ):
        raise ValueError("Regression cannot overwrite holdout")
    with open(path, "x", opener=lambda p, flags: os.open(p, flags, 0o600)) as stream:
        json.dump(record, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())
    for case, packet in packets:
        row = {
            "case_id": case.id,
            "packet": packet,
            "packet_sha256": digest(packet),
            "wire_sha256": hashlib.sha256(
                quoted.raw_prompt(packet).encode()
            ).hexdigest(),
            "response_schema": quoted.response_schema(packet),
            "reserved_tokens": quoted.input_bound(packet) + 768,
            "state": "started",
        }
        record["cases"].append(row)
        save(path, record)
        started = time.monotonic()
        try:
            result = answer_process.generate(packet, config, lambda: True)
            incoming, outgoing = result["input_tokens"], result["output_tokens"]
            if (
                type(incoming) is not int
                or type(outgoing) is not int
                or not 0 < incoming <= quoted.input_bound(packet)
                or not 0 < outgoing <= 768
            ):
                raise ValueError("Unverified usage")
            row.update(
                input_tokens=incoming,
                output_tokens=outgoing,
                used_tokens=incoming + outgoing,
                usage_estimated=False,
            )
            row["output"] = quoted.validate_output(result["output"], packet)
            row["output_sha256"] = digest(row["output"])
            row["state"] = "validated"
        except KeyboardInterrupt:
            row["state"] = "operator_cancelled"
            raise
        except (local.GenerationUnavailable, ValueError, TypeError, KeyError):
            row["state"] = "unavailable_or_invalid"
        finally:
            row.setdefault("used_tokens", row["reserved_tokens"])
            row.setdefault("usage_estimated", True)
            row["elapsed_seconds"] = round(time.monotonic() - started, 3)
            save(path, record)
            print(case.id, row["state"], row["elapsed_seconds"], flush=True)
    record["finished"] = True
    save(path, record)


if __name__ == "__main__":
    main()
