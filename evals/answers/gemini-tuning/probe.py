"""Explicit bounded Gemini trial of twenty unchanged synthetic tuning packets."""

import argparse
import json
import os
import subprocess
import time
from pathlib import Path

from fieldnotes.providers import gemini_candidate as gemini
from fieldnotes.retrieval.answer_evaluation import (
    CORPUS_SHA256,
    digest,
    load_corpus,
    packet_for,
    save,
)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--model", choices=gemini.MODELS, default=gemini.MODEL)
    args = parser.parse_args()
    corpus = load_corpus()
    packets = [
        (case, packet_for(corpus, case))
        for case in corpus.cases
        if case.split == "tuning"
    ]
    reserved = sum(gemini.input_bound(packet) + gemini.MAXIMUM for _, packet in packets)
    if len(packets) != 20 or reserved > 180000 or not gemini.available():
        raise ValueError("Budget, corpus or private credential unavailable")
    record = {
        "scope": "Twenty synthetic seen tuning cases; no application integration or fresh acceptance",
        "corpus_sha256": CORPUS_SHA256,
        "provider_id": gemini.identity(args.model),
        "model_name": args.model,
        "prompt_version": gemini.VERSION,
        "model_digest": None,
        "endpoint": gemini.endpoint(args.model),
        "output_limit": gemini.MAXIMUM,
        "timeout_seconds": gemini.TIMEOUT,
        "context_limit": gemini.CONTEXT,
        "maximum_reserved_tokens": 180000,
        "reserved_tokens": reserved,
        "minimum_seconds_between_call_starts": 12,
        "repair_enabled": False,
        "cases": [],
        "finished": False,
    }
    args.output.parent.mkdir(exist_ok=True, parents=True)
    with open(
        args.output, "x", opener=lambda p, flags: os.open(p, flags, 0o600)
    ) as stream:
        json.dump(record, stream, indent=2)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())
    previous = None
    for case, packet in packets:
        if previous is not None:
            time.sleep(max(0, 12 - (time.monotonic() - previous)))
        previous = time.monotonic()
        request = gemini.payload(packet)
        row = {
            "case_id": case.id,
            "packet": packet,
            "packet_sha256": digest(packet),
            "request": request,
            "request_sha256": digest(request),
            "reserved_tokens": gemini.input_bound(packet) + gemini.MAXIMUM,
            "state": "started",
        }
        record["cases"].append(row)
        save(args.output, record)
        started = time.monotonic()
        try:
            result = gemini.generate(packet, model=args.model)
            incoming, outgoing = result["input_tokens"], result["output_tokens"]
            if (
                type(incoming) is not int
                or type(outgoing) is not int
                or not 0 < incoming <= gemini.input_bound(packet)
                or not 0 < outgoing <= gemini.MAXIMUM
            ):
                raise ValueError("Invalid usage")
            row.update(result)
            row.update(used_tokens=incoming + outgoing, usage_estimated=False)
            row["state"] = (
                "validated" if result["output"] is not None else "invalid_output"
            )
            row["output_sha256"] = digest(result["output"])
        except gemini.CandidateUnavailable as exc:
            row.update(state="provider_error", error_code=str(exc))
        except (ValueError, KeyError, TypeError, subprocess.TimeoutExpired):
            row.update(state="provider_error", error_code="unverified_child_response")
        except KeyboardInterrupt:
            row["state"] = "operator_cancelled"
            raise
        finally:
            row.setdefault("used_tokens", row["reserved_tokens"])
            row.setdefault("usage_estimated", True)
            row["elapsed_seconds"] = round(time.monotonic() - started, 3)
            save(args.output, record)
            print(
                case.id,
                row["state"],
                row.get("error_code", ""),
                row["elapsed_seconds"],
                flush=True,
            )
        if row["usage_estimated"]:
            break
    record["finished"] = len(record["cases"]) == len(packets) and all(
        row["state"] == "validated" for row in record["cases"]
    )
    save(args.output, record)


if __name__ == "__main__":
    main()
