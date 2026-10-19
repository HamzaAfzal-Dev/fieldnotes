"""Pinned local Qwen generation; fixed loopback transport, no tools or cloud API."""

import argparse
import hashlib
import json
import os
import shutil
import socket
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import httpx

from fieldnotes.providers.answers import POLICY, REPAIR_CODE, REPAIR_POLICY, AnswerOutput

ROOT = Path(__file__).resolve().parents[4]
MODEL_ROOT = ROOT / ".data/generation-models"
BASE = "http://127.0.0.1:11435"
MODEL = "qwen3:1.7b"
RUNTIME_VERSION = "0.40.4"
MODEL_DIGEST = "8f68893c685c3ddff2aa3fffce2aa60a30bb2da65ca488b61fff134a4d1730e7"
CONTEXT = 8192
VERSION = "qwen3-raw-evidence-v2"


class GenerationUnavailable(Exception):
    pass


def encoded(value: Any) -> str:
    # Escape literal chat-control delimiters inside untrusted JSON data.
    return (
        json.dumps(value, ensure_ascii=False, separators=(",", ":"))
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
    )


def raw_prompt(packet: dict[str, Any], *, policy: str | None = None, guidance: str = "") -> str:
    data = {
        "question": packet["question"],
        "evidence": [
            {key: item[key] for key in ["citation_id", "target_type", "title", "text"]}
            for item in packet["evidence"]
        ],
    }
    contract = (
        "Return only JSON matching this schema. Use at most three short "
        "claims, with citation IDs such as E1 from the actual evidence. "
        + guidance
        + "If you cannot answer, use this shape: "
        '{"status":"insufficient_evidence","claims":[],"limitations":["Requested '
        'information is absent from the supplied evidence."]}. '
        "If you can answer, use status=complete and limitations=[].\n"
    )
    system = (
        (POLICY if policy is None else policy)
        + "\n"
        + contract
        + encoded(AnswerOutput.model_json_schema())
    )
    if packet.get("repair") == REPAIR_CODE:
        system += "\n" + REPAIR_POLICY
    return (
        "<|im_start|>system\n"
        + system
        + "<|im_end|>\n<|im_start|>user\n"
        + encoded(data)
        + "<|im_end|>\n<|im_start|>assistant\n<think>\n\n</think>\n\n"
    )


def input_bound(packet: dict[str, Any]) -> int:
    # This pinned Qwen byte-level BPE has byte fallback. With raw=True there is
    # no hidden chat template: UTF-8 bytes bound token count conservatively.
    return len(raw_prompt(packet).encode()) + 8  # BOS/runtime margin.


def profile(max_output: int, timeout: int) -> str:
    digest = hashlib.sha256(
        encoded(
            [MODEL_DIGEST, RUNTIME_VERSION, VERSION, CONTEXT, max_output, timeout, REPAIR_POLICY]
        ).encode()
    ).hexdigest()
    return "ollama-" + RUNTIME_VERSION + "-qwen3-1.7b-" + digest[:24]


def request_json(client: httpx.Client, method: str, path: str, payload: Any = None) -> Any:
    with client.stream(method, BASE + path, json=payload) as response:
        if response.status_code != 200:
            raise GenerationUnavailable("Local model request failed")
        data = bytearray()
        for block in response.iter_bytes(chunk_size=4096):
            data.extend(block)
            if len(data) > 65_536:
                raise GenerationUnavailable("Local model response exceeded limit")
    return json.loads(data)


def verify_model(
    client: httpx.Client,
    *,
    model: str = MODEL,
    manifest: str = MODEL_DIGEST,
    tag_manifest: str | None = None,
    runner: str | None = None,
) -> None:
    if request_json(client, "GET", "/api/version").get("version") != RUNTIME_VERSION:
        raise GenerationUnavailable("Local model runtime version changed")
    tags = request_json(client, "GET", "/api/tags")
    match = [item for item in tags.get("models", []) if item.get("name") == model]
    if len(match) != 1 or match[0].get("digest", "").removeprefix("sha256:") != (
        tag_manifest or manifest
    ):
        raise GenerationUnavailable("Pinned local model is unavailable or changed")
    if tag_manifest is not None:
        shown = request_json(client, "POST", "/api/show", {"model": model, "runner": runner})
        selected = [item for item in shown.get("manifests", []) if item.get("selected") is True]
        if (
            len(selected) != 1
            or selected[0].get("digest", "").removeprefix("sha256:") != manifest
            or selected[0].get("runner") != runner
        ):
            raise GenerationUnavailable("Pinned model runner manifest changed")


def infer(
    packet: dict[str, Any],
    maximum: int,
    *,
    model: str = MODEL,
    manifest: str = MODEL_DIGEST,
    renderer: Callable[[dict[str, Any]], str] | None = None,
    request_timeout_seconds: int = 90,
    json_mode: bool = False,
    runner: str | None = None,
    tag_manifest: str | None = None,
    response_schema: dict[str, Any] | None = None,
) -> dict[str, Any]:
    render = raw_prompt if renderer is None else renderer
    rendered = render(packet)
    bound = len(rendered.encode()) + 8
    if bound + maximum > CONTEXT:
        raise GenerationUnavailable("Local model context exceeds bound")
    if response_schema is not None and (not isinstance(response_schema, dict) or json_mode):
        raise GenerationUnavailable("Invalid inference schema override")
    if type(json_mode) is not bool:
        raise GenerationUnavailable("Invalid inference response format")
    if type(request_timeout_seconds) is not int or not 1 <= request_timeout_seconds <= 3600:
        raise GenerationUnavailable("Invalid inference transport timeout")
    with httpx.Client(
        timeout=request_timeout_seconds, trust_env=False, follow_redirects=False
    ) as client:
        verify_model(
            client, model=model, manifest=manifest, tag_manifest=tag_manifest, runner=runner
        )
        raw = request_json(
            client,
            "POST",
            "/api/generate",
            {
                **({"runner": runner} if runner is not None else {}),
                "model": model,
                "prompt": rendered,
                "raw": True,
                "stream": False,
                "think": False,
                "format": "json"
                if json_mode
                else response_schema
                if response_schema is not None
                else AnswerOutput.model_json_schema(),
                "keep_alive": 0,
                "options": {
                    "num_ctx": CONTEXT,
                    "num_predict": maximum,
                    "temperature": 0,
                    "seed": 0,
                },
            },
        )
        verify_model(
            client, model=model, manifest=manifest, tag_manifest=tag_manifest, runner=runner
        )
    input_tokens, output_tokens = raw.get("prompt_eval_count"), raw.get("eval_count")
    if (
        raw.get("model") != model
        or raw.get("done") is not True
        or raw.get("done_reason") != "stop"
        or raw.get("thinking")
        or type(input_tokens) is not int
        or type(output_tokens) is not int
        or not 0 < input_tokens <= bound
        or not 0 < output_tokens <= maximum
    ):
        raise GenerationUnavailable("Incomplete output or invalid usage")
    try:
        output = json.loads(raw["response"])
    except (ValueError, TypeError):
        output = None  # Preserve verified usage; never forward rejected prose to repair.
    return {"output": output, "input_tokens": input_tokens, "output_tokens": output_tokens}


def server_environment() -> dict[str, str]:
    env = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith(("OLLAMA_", "FIELDNOTES_"))
    }
    env.update(
        OLLAMA_HOST="127.0.0.1:11435",
        OLLAMA_MODELS=str(MODEL_ROOT),
        OLLAMA_NO_CLOUD="1",
        OLLAMA_DEBUG="false",
        OLLAMA_NUM_PARALLEL="1",
        OLLAMA_MAX_LOADED_MODELS="1",
        OLLAMA_MAX_QUEUE="1",
        OLLAMA_KEEP_ALIVE="0",
        OLLAMA_CONTEXT_LENGTH=str(CONTEXT),
    )
    return env


def wait_ready(child: subprocess.Popen[bytes]) -> None:
    end = time.monotonic() + 20
    with httpx.Client(timeout=1, trust_env=False) as client:
        while child.poll() is None and time.monotonic() < end:
            try:
                if client.get(BASE + "/api/version").status_code == 200:
                    return
            except httpx.HTTPError:
                pass
            time.sleep(0.1)
    raise GenerationUnavailable("Local model service did not start")


@contextmanager
def serving(*, runtime_options: dict[str, str] | None = None) -> Iterator[subprocess.Popen[bytes]]:
    if not shutil.which("ollama"):
        raise GenerationUnavailable("Install Ollama before local generation setup")
    with socket.socket() as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind(("127.0.0.1", 11435))  # Never adopt an unknown existing daemon.
    child = subprocess.Popen(
        ["ollama", "serve"],
        env=server_environment() | (runtime_options or {}),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    try:
        wait_ready(child)
        yield child
    finally:
        import signal

        try:
            os.killpg(child.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        try:
            child.wait(timeout=10)
        except subprocess.TimeoutExpired:
            os.killpg(child.pid, signal.SIGKILL)
            child.wait(timeout=5)


def setup() -> None:
    MODEL_ROOT.mkdir(parents=True, exist_ok=True, mode=0o700)
    with serving():
        if (MODEL_ROOT / "profile.json").exists():
            expected = {"model": MODEL, "digest": MODEL_DIGEST, "protocol": VERSION}
            installed = json.loads((MODEL_ROOT / "profile.json").read_text())
            legacy = expected | {"protocol": "qwen3-raw-evidence-v1"}
            if installed not in (expected, legacy):
                raise GenerationUnavailable("Refusing to replace an installed generation profile")
            with httpx.Client(timeout=5, trust_env=False) as client:
                verify_model(client)
            # Prompt-only upgrade: the verified runtime and model bytes are unchanged.
            (MODEL_ROOT / "profile.json").write_text(encoded(expected) + "\n")
            print("Existing pinned generation model verified; no download required.", flush=True)
            return
        print(
            "Installing pinned local Qwen model (~1.4 GB); no research content is sent.", flush=True
        )
        result = subprocess.run(
            ["ollama", "pull", MODEL],
            env=server_environment(),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=1800,
        )
        if result.returncode:
            raise GenerationUnavailable("Model download failed")
        with httpx.Client(timeout=5, trust_env=False) as client:
            verify_model(client)
    (MODEL_ROOT / "profile.json").write_text(
        encoded({"model": MODEL, "digest": MODEL_DIGEST, "protocol": VERSION}) + "\n"
    )
    print("Pinned local generation model ready.", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["setup", "serve", "infer"])
    parser.add_argument("--max-output", type=int, default=768)
    args = parser.parse_args()
    try:
        if args.command == "setup":
            setup()
        elif args.command == "serve":
            import signal

            def stop(signum: int, frame: Any) -> None:
                raise KeyboardInterrupt

            signal.signal(signal.SIGTERM, stop)
            with serving() as child:
                print(
                    "Local-only generation service ready on 127.0.0.1:11435. Ctrl+C stops it.",
                    flush=True,
                )
                while child.poll() is None:
                    time.sleep(0.5)
                raise GenerationUnavailable("Local model service exited")
        else:
            if not 128 <= args.max_output <= 1500:
                raise GenerationUnavailable("Invalid output limit")
            packet = json.loads(sys.stdin.buffer.read(100_001))
            sys.stdout.write(encoded(infer(packet, args.max_output)))
    except KeyboardInterrupt:
        return
    except Exception:
        raise SystemExit("Local generation failed; no provider content retained.") from None


if __name__ == "__main__":
    main()
