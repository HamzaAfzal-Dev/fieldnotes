"""Fixed twenty-case Qwen3.5 tuning trial; no fresh holdout or acceptance."""

import argparse
import hashlib
import json
import os
import time
from pathlib import Path

from fieldnotes.config import Settings
from fieldnotes.providers import answer_models as models
from fieldnotes.providers import answer_process
from fieldnotes.providers import ollama_answers as local
from fieldnotes.providers import qwen35_answers as candidate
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
reservation = sum(candidate.input_bound(packet) + 768 for _, packet in packets)
if reservation > 180000 or any(
    candidate.input_bound(packet) + 768 > 8192 for _, packet in packets
):
    raise ValueError("Smoke token reservation exceeds the explicit budget")
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--output", type=Path, required=True)
path = parser.parse_args().output
empty = {"question": "", "evidence": []}
prefix, suffix = candidate.raw_prompt(empty).split(local.encoded(empty))
material = json.loads(
    Path("evals/answers/model-qwen35-tuning/protocol.json").read_text()
)["profile_material"]
material[4] = candidate.VERSION
material[5] = hashlib.sha256(candidate.raw_prompt(empty).encode()).hexdigest()
material[11] = candidate.FORMAT
protocol = {
    "schema_version": "fieldnotes.local-model-protocol.v1",
    "profile_material": material,
    "prompt_prefix": prefix,
    "prompt_suffix": suffix,
    "response_schemas": {
        case.id: candidate.response_schema(packet) for case, packet in packets
    },
    "wire_sha256": {
        case.id: hashlib.sha256(candidate.raw_prompt(packet).encode()).hexdigest()
        for case, packet in packets
    },
}
record = {
    "schema_version": "fieldnotes.local-model-tuning.v1",
    "scope": "full synthetic tuning diagnostic only",
    "corpus_sha256": CORPUS_SHA256,
    "model_name": config.answer_model,
    "model_digest": models.MODELS[config.answer_model],
    "tag_manifest": models.TAG_MANIFEST,
    "runtime_version": "0.40.4",
    "provider_id": "local-choice-"
    + hashlib.sha256(local.encoded(material).encode()).hexdigest()[:40],
    "prompt_version": candidate.VERSION,
    "protocol": protocol,
    "timeout_seconds": config.answer_timeout_seconds,
    "output_limit": 768,
    "configured_runtime_options": models.RUNTIME_OPTIONS,
    "response_format": candidate.FORMAT,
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
        "reserved_tokens": candidate.input_bound(packet) + 768,
    }
    record["cases"].append(row)
    save()
    started = time.monotonic()
    try:
        result = answer_process.generate(
            packet, config, lambda: True, qwen35_candidate=True
        )
        row.update(
            input_tokens=result["input_tokens"],
            output_tokens=result["output_tokens"],
            used_tokens=result["input_tokens"] + result["output_tokens"],
            usage_estimated=False,
        )
        row["output"] = validate_output(
            result["output"], packet, max_bytes=candidate.OUTPUT_BYTES
        )
        row["selection"] = result.get("selection")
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
