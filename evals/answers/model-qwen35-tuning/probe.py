"""Fixed twenty-case Qwen3.5 tuning trial; no fresh holdout or acceptance."""

import argparse
import json
import os
import time
from pathlib import Path

from fieldnotes.config import Settings
from fieldnotes.providers import answer_models as models
from fieldnotes.providers import answer_process
from fieldnotes.providers.answers import validate_output
from fieldnotes.providers.ollama_answers import GenerationUnavailable
from fieldnotes.retrieval.answer_evaluation import (
    CORPUS_SHA256,
    digest,
    load_corpus,
    packet_for,
)
from fieldnotes.retrieval.answer_evaluation import (
    save as atomic_save,
)

config = Settings(
    _env_file=None,
    environment="test",
    answer_backend="ollama",
    answer_models=",".join(models.MODELS),
    answer_model="qwen3.5:4b",
    answer_timeout_seconds=3600,
)
corpus = load_corpus()
cases = [c for c in corpus.cases if c.split == "tuning"]
if len(cases) != 20 or any(c.split != "tuning" for c in cases):
    raise ValueError("Only the twenty frozen tuning cases may be used")
packets = [(case, packet_for(corpus, case)) for case in cases]
reservation = sum(models.input_bound(packet) + 768 for _, packet in packets)
if reservation > 180000:
    raise ValueError("Smoke token reservation exceeds the explicit budget")
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--output", type=Path, required=True)
path = parser.parse_args().output
record = {
    "schema_version": "fieldnotes.local-model-tuning.v1",
    "scope": "full synthetic tuning diagnostic only",
    "corpus_sha256": CORPUS_SHA256,
    "model_name": config.answer_model,
    "model_digest": models.MODELS[config.answer_model],
    "tag_manifest": models.TAG_MANIFEST,
    "runtime_version": "0.40.4",
    "provider_id": models.identity(config),
    "timeout_seconds": config.answer_timeout_seconds,
    "output_limit": 768,
    "configured_runtime_options": models.RUNTIME_OPTIONS,
    "response_format": "json",
    "maximum_reserved_tokens": 180000,
    "reserved_tokens": reservation,
    "cases": [],
}


def save(mode="w"):
    if mode != "x":
        atomic_save(path, record)
        return
    with open(path, mode, opener=lambda p, flags: os.open(p, flags, 0o600)) as stream:
        json.dump(record, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())


path.parent.mkdir(parents=True, exist_ok=True)
save("x")
for case, packet in packets:
    row = {
        "case_id": case.id,
        "question": case.question,
        "expected_status": case.expected_status,
        "required_facets": case.required_facets,
        "packet": packet,
        "packet_sha256": digest(packet),
        "state": "started",
        "reserved_tokens": models.input_bound(packet) + 768,
    }
    record["cases"].append(row)
    save()
    started = time.monotonic()
    try:
        result = answer_process.generate(packet, config, lambda: True)
        row.update(
            input_tokens=result["input_tokens"],
            output_tokens=result["output_tokens"],
            used_tokens=result["input_tokens"] + result["output_tokens"],
            usage_estimated=False,
        )
        row["output"] = validate_output(result["output"], packet)
        row["output_sha256"] = digest(row["output"])
        row["state"] = "validated"
    except KeyboardInterrupt:
        row.update(
            state="operator_cancelled",
            used_tokens=row.get("used_tokens", row["reserved_tokens"]),
            usage_estimated="input_tokens" not in row,
        )
        raise
    except (GenerationUnavailable, ValueError, TypeError, KeyError):
        row.update(
            state="unavailable_or_invalid",
            used_tokens=row.get("used_tokens", row["reserved_tokens"]),
            usage_estimated="input_tokens" not in row,
        )
    finally:
        row["elapsed_seconds"] = round(time.monotonic() - started, 3)
        save()
        print(case.id, row["state"], row["elapsed_seconds"], flush=True)
record["finished"] = True
save()
