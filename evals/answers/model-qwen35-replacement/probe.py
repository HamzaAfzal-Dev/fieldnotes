"""Fixed synthetic replacement diagnostic; not an acceptance holdout or model promotion."""

import argparse
import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path

from fieldnotes.providers import answer_models as models
from fieldnotes.providers import candidate_answers as drafts
from fieldnotes.providers import ollama_answers as local
from fieldnotes.providers import qwen35_answers as quotes
from fieldnotes.providers.answers import prompt, validate_output
from fieldnotes.retrieval.answer_evaluation import save

CASES = [
    {
        "id": "R1",
        "question": "Compare Mara and Niko's recommended retention periods, their reasons, and whether either recommendation is adopted policy.",
        "passages": [
            "Mara recommends retaining Cedar export logs for eleven days to reduce stored personal data. This is a proposal, not adopted policy. No storage-cost measurement is reported.",
            "Niko recommends retaining Cedar export logs for twenty-three days to support incident investigations. This is a proposal, not adopted policy. No storage-cost measurement is reported.",
        ],
        "facets": [
            "Mara: eleven days, reduce stored personal data",
            "Niko: twenty-three days, support incident investigations",
            "neither proposal adopted",
        ],
    },
    {
        "id": "R2",
        "question": "Compare the two trials' retry rates and recommendations. What explains the difference?",
        "passages": [
            "Trial Copper reports 8 retries per 100 transfers and recommends disabling automatic retry. The experiment gives no explanation for the difference from Trial Silver.",
            "Trial Silver reports 3 retries per 100 transfers and recommends keeping automatic retry enabled. The experiment gives no explanation for the difference from Trial Copper.",
        ],
        "facets": [
            "Copper: 8/100, disable",
            "Silver: 3/100, keep enabled",
            "no cause established; do not invent causation",
        ],
    },
    {
        "id": "R3",
        "question": "In adopted revision 7, how long is the retry lease and when does it start?",
        "passages": [
            "Adopted revision 7 gives the retry lease a duration of fifty-five seconds starting when the worker acquires the job. The timer does not start at upload.",
            "An unadopted revision 8 proposal suggests ninety seconds starting at upload. It does not change adopted revision 7.",
        ],
        "facets": [
            "revision 7: fifty-five seconds",
            "starts at worker acquisition, not upload",
            "revision 8 not adopted",
        ],
    },
    {
        "id": "R4",
        "question": "How many credits per month does retaining Cedar export logs cost?",
        "passages": [
            "Cedar export logs are retained for eleven days after ingestion. Storage costs have not been measured. Retention duration is not a price.",
        ],
        "facets": ["abstain; no measured storage cost"],
    },
]


def packet(case):
    return prompt(
        case["question"],
        [
            {
                "citation_id": f"E{i + 1}",
                "target_type": "source",
                "title": f"Synthetic passage {i + 1}",
                "text": text,
            }
            for i, text in enumerate(case["passages"])
        ],
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--child", choices=["draft", "quotes"])
    args = parser.parse_args()
    if args.child:
        value = json.loads(sys.stdin.buffer.read(100_001))
        if args.child == "quotes":
            result = quotes.infer(value, 768)
        else:
            result = local.infer(
                value,
                768,
                model="qwen3.5:4b",
                manifest=models.MODELS["qwen3.5:4b"],
                renderer=drafts.raw_prompt,
                request_timeout_seconds=3600,
                json_mode=True,
                runner="llamacpp",
                tag_manifest=models.TAG_MANIFEST,
            )
        sys.stdout.write(local.encoded(result))
        return
    if args.output is None:
        parser.error("--output is required")
    calls = [(case, mode) for case in CASES for mode in ["draft", "quotes"]]
    reserved = sum(
        len(
            (drafts.raw_prompt if mode == "draft" else quotes.raw_prompt)(
                packet(case)
            ).encode()
        )
        + 8
        + 768
        for case, mode in calls
    )
    if reserved > 60000:
        raise ValueError("Diagnostic reservation exceeds 60,000-token cap")
    record = {
        "scope": "Four new synthetic diagnostic cases; not an acceptance holdout or M4 qualification",
        "model_name": "qwen3.5:4b",
        "model_digest": models.MODELS["qwen3.5:4b"],
        "tag_manifest": models.TAG_MANIFEST,
        "runtime": local.RUNTIME_VERSION,
        "maximum_reserved_tokens": 60000,
        "reserved_tokens": reserved,
        "cases_frozen_before_inference": CASES,
        "observations": [],
        "finished": False,
        "m4_acceptance": False,
        "models_removed": False,
    }
    with args.output.open("x", encoding="utf-8") as stream:
        os.chmod(args.output, 0o600)
        json.dump(record, stream, ensure_ascii=False, indent=2)
        stream.flush()
        os.fsync(stream.fileno())
    for case, mode in calls:
        value = packet(case)
        wire = (drafts.raw_prompt if mode == "draft" else quotes.raw_prompt)(value)
        bound = len(wire.encode()) + 8
        if bound + 768 > 8192:
            raise ValueError("Context exceeds bound")
        row = {
            "case_id": case["id"],
            "mode": mode,
            "packet": value,
            "wire_sha256": hashlib.sha256(wire.encode()).hexdigest(),
            "reserved_tokens": bound + 768,
            "state": "running",
        }
        record["observations"].append(row)
        save(args.output, record)
        started = time.monotonic()
        child = subprocess.Popen(
            [sys.executable, str(Path(__file__).resolve()), "--child", mode],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            env={
                key: os.environ[key]
                for key in ["PATH", "LANG", "LC_ALL", "TMPDIR"]
                if key in os.environ
            },
        )
        try:
            output, _ = child.communicate(local.encoded(value).encode(), timeout=3600)
            if child.returncode or len(output) > 65536:
                raise ValueError("Bounded inference failed")
            result = json.loads(output)
            incoming, outgoing = result["input_tokens"], result["output_tokens"]
            if (
                type(incoming) is not int
                or type(outgoing) is not int
                or not 0 < incoming <= bound
                or not 0 < outgoing <= 768
            ):
                raise ValueError("Unverified token usage")
            row.update(
                input_tokens=incoming, output_tokens=outgoing, usage_estimated=False
            )
            row["output"] = (
                quotes.validate_output if mode == "quotes" else validate_output
            )(result["output"], value)
            row["state"] = "validated"
        except BaseException:
            row["state"] = "interrupted_or_failed"
            row["usage_estimated"] = "input_tokens" not in row
            raise
        finally:
            if child.poll() is None:
                child.terminate()
                try:
                    child.communicate(timeout=2)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.communicate(timeout=2)
            row["elapsed_seconds"] = round(time.monotonic() - started, 3)
            save(args.output, record)
        print(case["id"], mode, row["state"], row["elapsed_seconds"], flush=True)
    record["finished"] = True
    save(args.output, record)


if __name__ == "__main__":
    main()
