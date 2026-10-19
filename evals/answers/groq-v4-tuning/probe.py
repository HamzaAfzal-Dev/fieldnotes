"""Fixed Groq v4 comparison-completeness tuning trial; never fresh acceptance."""

import argparse
import hashlib
import json
import os
import time
from pathlib import Path

from fieldnotes.config import Settings
from fieldnotes.providers import answer_process
from fieldnotes.providers import groq_answers as groq
from fieldnotes.providers.answers import validate_output
from fieldnotes.retrieval.answer_evaluation import digest, load_corpus, packet_for, save

PROMPT_VERSION = "groq-evidence-draft-v4"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    config = Settings(_env_file=None, answer_backend="groq")
    corpus = load_corpus()
    cases = [case for case in corpus.cases if case.split == "tuning"]
    if len(cases) != 20:
        raise ValueError("Expected exactly twenty frozen tuning cases")
    packets = [(case, packet_for(corpus, case)) for case in cases]
    reserved = sum(
        groq.input_bound(packet, version=PROMPT_VERSION)
        + config.answer_max_output_tokens
        for _, packet in packets
    )
    if reserved > 180000 or not groq.available(config):
        raise ValueError("Offline budget or local credential unavailable")
    record = {
        "scope": "Twenty already-seen synthetic tuning cases; replacement diagnostic, not fresh acceptance",
        "provider_id": groq.identity(config, version=PROMPT_VERSION),
        "model_name": groq.MODEL,
        "model_digest": None,
        "prompt_version": PROMPT_VERSION,
        "maximum_reserved_tokens": 180000,
        "repair_enabled": False,
        "minimum_seconds_between_call_starts": 12,
        "reserved_tokens": reserved,
        "output_limit": config.answer_max_output_tokens,
        "timeout_seconds": config.answer_timeout_seconds,
        "endpoint": groq.ENDPOINT,
        "schema": groq.output_schema(PROMPT_VERSION),
        "cases": [],
        "finished": False,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with open(
        args.output, "x", opener=lambda p, flags: os.open(p, flags, 0o600)
    ) as stream:
        json.dump(record, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())
    previous_start = None
    for case, packet in packets:
        if previous_start is not None:
            time.sleep(max(0, 12 - (time.monotonic() - previous_start)))
        previous_start = time.monotonic()
        row = {
            "case_id": case.id,
            "packet": packet,
            "packet_sha256": digest(packet),
            "request": groq.payload(
                packet, config.answer_max_output_tokens, version=PROMPT_VERSION
            ),
            "request_sha256": hashlib.sha256(
                json.dumps(
                    groq.payload(
                        packet, config.answer_max_output_tokens, version=PROMPT_VERSION
                    ),
                    ensure_ascii=False,
                    sort_keys=True,
                ).encode()
            ).hexdigest(),
            "reserved_tokens": groq.input_bound(packet, version=PROMPT_VERSION)
            + config.answer_max_output_tokens,
            "state": "started",
        }
        record["cases"].append(row)
        save(args.output, record)
        started = time.monotonic()
        try:
            result = answer_process.generate(
                packet, config, lambda: True, groq_prompt_version=PROMPT_VERSION
            )
            incoming, outgoing = result["input_tokens"], result["output_tokens"]
            if (
                type(incoming) is not int
                or type(outgoing) is not int
                or not 0 < incoming <= groq.input_bound(packet, version=PROMPT_VERSION)
                or not 0 < outgoing <= config.answer_max_output_tokens
            ):
                raise ValueError("Unverified usage")
            row.update(
                input_tokens=incoming,
                output_tokens=outgoing,
                used_tokens=incoming + outgoing,
                usage_estimated=False,
            )
            row["provider_output"] = result.get("provider_output")
            row["output"] = validate_output(result["output"], packet)
            row["output_sha256"] = digest(row["output"])
            row["state"] = "validated"
        except KeyboardInterrupt:
            row["state"] = "operator_cancelled"
            raise
        except (groq.GenerationUnavailable, ValueError, TypeError, KeyError):
            row["state"] = "unavailable_or_invalid"
        finally:
            row.setdefault("used_tokens", row["reserved_tokens"])
            row.setdefault("usage_estimated", True)
            row["elapsed_seconds"] = round(time.monotonic() - started, 3)
            save(args.output, record)
            print(case.id, row["state"], row["elapsed_seconds"], flush=True)
        if row["usage_estimated"]:
            break  # Do not repeat uncertainty or continue spending after failure.
    record["finished"] = len(record["cases"]) == len(cases) and all(
        row["state"] == "validated" for row in record["cases"]
    )
    save(args.output, record)


if __name__ == "__main__":
    main()
