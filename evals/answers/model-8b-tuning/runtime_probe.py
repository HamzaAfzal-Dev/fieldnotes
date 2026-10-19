"""Explicit Mac-only synthetic runtime probe; never an application adapter or quality gate."""

import argparse
import json
import os
import signal
import socket
import subprocess
import time
from datetime import UTC, datetime
from pathlib import Path

import httpx
from fieldnotes.config import Settings
from fieldnotes.providers import (
    answer_process,
)
from fieldnotes.providers import (
    candidate_answers as candidate,
)
from fieldnotes.providers import (
    ollama_answers as local,
)
from fieldnotes.providers.answers import validate_output
from fieldnotes.retrieval import answer_evaluation as evaluation

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument(
    "--output", type=Path, default=Path(".data/evals/8b-runtime-probe.json")
)
parser.add_argument("--cache-type", choices=["f16", "q8_0", "q4_0"], default="q8_0")
parser.add_argument("--case-id", default="Q01")
parser.add_argument("--json-output", action="store_true")
parser.add_argument("--timeout-seconds", type=int, default=3600)
parser.add_argument(
    "--cancel-file", type=Path, default=Path(".data/evals/cancel-8b-runtime-probe")
)
args = parser.parse_args()
path = args.output
if path.exists():
    parser.error("Refusing to repeat an existing probe")
corpus = evaluation.load_corpus()
config = evaluation.configuration(
    corpus, selection="tuning", candidate=True, timeout_seconds=args.timeout_seconds
)
case = next(
    (c for c in evaluation.cases_for(corpus, "tuning") if c.id == args.case_id), None
)
if case is None:
    parser.error("Only a frozen tuning case may be probed")
packet = evaluation.packet_for(corpus, case, snapshot=config)
reserve = candidate.input_bound(packet) + 768
options = (
    {}
    if args.cache_type == "f16"
    else {"OLLAMA_KV_CACHE_TYPE": args.cache_type, "OLLAMA_FLASH_ATTENTION": "1"}
)
record = {
    "observed_at": datetime.now(UTC).isoformat(),
    "fixture_only": True,
    "case_id": case.id,
    "packet_sha256": evaluation.digest(packet),
    "configuration": config,
    "runtime_options": options,
    "decoding_options": {"format": "json" if args.json_output else "schema"},
    "experimental_profile_id": evaluation.digest(
        [config, options, {"format": "json"}] if args.json_output else [config, options]
    ),
    "reserved_tokens": reserve,
    "charged_tokens": reserve,
    "usage_estimated": True,
    "outcome": "started",
    "input_tokens": None,
    "output_tokens": None,
    "output": None,
    "before_swap": subprocess.check_output(
        ["sysctl", "vm.swapusage"], text=True
    ).strip(),
    "loaded_model_observations": [],
    "observed_runner_flags": {},
}
path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
try:
    handle = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
except FileExistsError:
    parser.error("Refusing to repeat an existing probe")
with os.fdopen(handle, "w", encoding="utf-8") as stream:
    json.dump(record, stream, ensure_ascii=False, indent=2)
    stream.write("\n")
    stream.flush()
    os.fsync(stream.fileno())
with socket.socket() as sock:
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind(("127.0.0.1", 11435))
daemon = subprocess.Popen(
    ["ollama", "serve"],
    env=local.server_environment() | options,
    stdout=subprocess.DEVNULL,
    stderr=subprocess.DEVNULL,
    start_new_session=True,
)
last_poll = 0


def active():
    global last_poll
    if time.monotonic() - last_poll >= 20:
        last_poll = time.monotonic()
        try:
            with httpx.Client(timeout=1, trust_env=False) as client:
                models = local.request_json(client, "GET", "/api/ps").get("models", [])
            if models:
                record["loaded_model_observations"].append(
                    {
                        "elapsed_seconds": round(time.monotonic() - before, 3),
                        "size": models[0]["size"],
                        "size_vram": models[0]["size_vram"],
                        "context_length": models[0]["context_length"],
                    }
                )
                if not record["observed_runner_flags"]:
                    lines = subprocess.check_output(
                        ["ps", "-axo", "ppid,command"], text=True
                    ).splitlines()
                    for line in lines:
                        words = line.split()
                        if (
                            words
                            and words[0] == str(daemon.pid)
                            and "llama-server" in words[1]
                        ):
                            for i, word in enumerate(words):
                                if word in {
                                    "--cache-type-k",
                                    "--cache-type-v",
                                    "--ctx-size",
                                    "--n-gpu-layers",
                                    "--flash-attn",
                                }:
                                    record["observed_runner_flags"][word] = (
                                        words[i + 1]
                                        if i + 1 < len(words)
                                        and not words[i + 1].startswith("--")
                                        else True
                                    )
                evaluation.save(path, record)
        except (
            httpx.HTTPError,
            local.GenerationUnavailable,
            OSError,
            subprocess.SubprocessError,
            ValueError,
            KeyError,
            TypeError,
        ):
            record["monitor_failures"] = record.get("monitor_failures", 0) + 1
    return not args.cancel_file.exists()


try:
    local.wait_ready(daemon)
    before = time.monotonic()
    try:
        result = answer_process.generate(
            packet,
            Settings(_env_file=None, environment="local", answer_backend="ollama"),
            active,
            candidate=True,
            candidate_timeout_seconds=args.timeout_seconds,
            candidate_json_output=args.json_output,
        )
        record.update(
            input_tokens=result["input_tokens"],
            output_tokens=result["output_tokens"],
            charged_tokens=result["input_tokens"] + result["output_tokens"],
            usage_estimated=False,
            outcome="invalid_output",
        )
        record["output"] = validate_output(result["output"], packet)
        record["outcome"] = "valid"
    except (
        local.GenerationUnavailable,
        ValueError,
        TypeError,
        KeyError,
        OSError,
    ) as exc:
        record["outcome"] = (
            "cancelled"
            if isinstance(exc, answer_process.GenerationCancelled)
            else "provider_error"
        )
        record["error_type"] = type(exc).__name__
        if isinstance(exc, local.GenerationUnavailable):
            record["error_reason"] = str(exc)
    record["seconds"] = round(time.monotonic() - before, 3)
    record["after_swap"] = subprocess.check_output(
        ["sysctl", "vm.swapusage"], text=True
    ).strip()
    evaluation.save(path, record)
    print(record["outcome"], record["seconds"], "seconds", flush=True)
finally:
    try:
        os.killpg(daemon.pid, signal.SIGTERM)
    except ProcessLookupError:
        pass
    try:
        daemon.wait(timeout=10)
    except subprocess.TimeoutExpired:
        os.killpg(daemon.pid, signal.SIGKILL)
        daemon.wait(timeout=5)
