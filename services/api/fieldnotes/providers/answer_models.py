"""Operator-allowlisted local answer profiles; never accept arbitrary model names/URLs."""

import argparse
import hashlib
import json
import signal
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import httpx

from fieldnotes.config import Settings
from fieldnotes.providers import candidate_answers as candidate
from fieldnotes.providers import ollama_answers as local
from fieldnotes.providers import qwen35_answers as quoted
from fieldnotes.providers.answers import REPAIR_POLICY

MODELS = {
    "qwen3.5:4b": "d8b0f5e9760cd1682034f292d7ef72ec46f432149be0df7574bf2d6e92e38c04",
    "qwen3:8b": "500a1f067a9f782620b40bee6f7b0c89e17ae61f686b92c24933e4ca4b2b8b41",
}
# /api/tags reports the default MLX child even when a request explicitly
# selects the installed GGUF child. Pin both; /api/show verifies our runner.
TAG_MANIFEST = "7f3251fa6878a78a606bcb3c074283306e5ad2ea411a7774a9dd98a4bc7f2d13"
VERSION = "local-model-choice-v1"
RUNTIME_OPTIONS = {"OLLAMA_KV_CACHE_TYPE": "q8_0", "OLLAMA_FLASH_ATTENTION": "1"}


def descriptor() -> Path:
    return local.MODEL_ROOT / "selection-profile.json"


def names(config: Settings) -> list[str]:
    return config.answer_models.split(",") if config.answer_models else []


def version(config: Settings) -> str:
    return quoted.VERSION if config.answer_model == "qwen3.5:4b" else VERSION


def style_for_version(prompt_version: str) -> str:
    return (
        "evidence_quotes" if prompt_version.startswith("qwen35-evidence-quotes-") else "generated"
    )


def uses_quotes(config: Settings) -> bool:
    return bool(config.answer_models) and config.answer_model == "qwen3.5:4b"


def raw_prompt(packet: dict[str, Any], model: str = "qwen3.5:4b") -> str:
    return quoted.raw_prompt(packet) if model == "qwen3.5:4b" else candidate.raw_prompt(packet)


def input_bound(packet: dict[str, Any], model: str = "qwen3.5:4b") -> int:
    return len(raw_prompt(packet, model).encode()) + 8


def validate_output(raw: Any, packet: dict[str, Any], config: Settings) -> dict[str, Any]:
    from fieldnotes.providers.answers import validate_output as validate_answer

    return (
        quoted.validate_output(raw, packet) if uses_quotes(config) else validate_answer(raw, packet)
    )


def identity(config: Settings) -> str:
    return (
        "local-choice-"
        + hashlib.sha256(
            local.encoded(
                [
                    config.answer_model,
                    MODELS[config.answer_model],
                    TAG_MANIFEST if config.answer_model == "qwen3.5:4b" else None,
                    local.RUNTIME_VERSION,
                    version(config),
                    hashlib.sha256(
                        raw_prompt({"question": "", "evidence": []}, config.answer_model).encode()
                    ).hexdigest(),
                    local.CONTEXT,
                    config.answer_max_output_tokens,
                    config.answer_timeout_seconds,
                    REPAIR_POLICY,
                    RUNTIME_OPTIONS,
                    quoted.FORMAT if uses_quotes(config) else "json",
                    "llamacpp" if config.answer_model == "qwen3.5:4b" else "ggml",
                ]
            ).encode()
        ).hexdigest()[:40]
    )


def choices(config: Settings) -> list[dict[str, Any]]:
    if config.answer_backend != "ollama":
        return []
    return [
        {
            "provider_id": identity(config.model_copy(update={"answer_model": name})),
            "model_name": name,
            "timeout_seconds": config.answer_timeout_seconds,
            "prompt_version": version(config.model_copy(update={"answer_model": name})),
            "answer_style": style_for_version(
                version(config.model_copy(update={"answer_model": name}))
            ),
        }
        for name in names(config)
    ]


def select(config: Settings, provider: str | None) -> Settings:
    from fieldnotes.domain.access import DomainError

    for choice in choices(config):
        if choice["provider_id"] == provider:
            return config.model_copy(update={"answer_model": choice["model_name"]})
    raise DomainError(409, "answer_provider_changed")


def infer(packet: dict[str, Any], maximum: int, model: str) -> dict[str, Any]:
    if model not in MODELS:
        raise local.GenerationUnavailable("Unknown model profile")
    if model == "qwen3.5:4b":
        return quoted.infer(packet, maximum)
    return local.infer(
        packet,
        maximum,
        model=model,
        manifest=MODELS[model],
        renderer=lambda packet: raw_prompt(packet, model),
        request_timeout_seconds=3600,
        json_mode=True,
        runner="llamacpp" if model == "qwen3.5:4b" else None,
        tag_manifest=TAG_MANIFEST if model == "qwen3.5:4b" else None,
    )


def setup() -> None:
    local.MODEL_ROOT.mkdir(parents=True, exist_ok=True, mode=0o700)
    with local.serving(runtime_options=RUNTIME_OPTIONS):
        for model, digest in MODELS.items():
            with httpx.Client(timeout=5, trust_env=False) as client:
                tags = local.request_json(client, "GET", "/api/tags")
                present = any(item.get("name") == model for item in tags.get("models", []))
            if not present:
                print(f"Downloading {model}; existing model assets retained.", flush=True)
                subprocess.run(
                    ["ollama", "pull", model]
                    + (["--runner", "llamacpp"] if model == "qwen3.5:4b" else []),
                    env=local.server_environment(),
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=3600,
                    check=True,
                )
            with httpx.Client(timeout=5, trust_env=False) as client:
                local.verify_model(
                    client,
                    model=model,
                    manifest=digest,
                    runner="llamacpp" if model == "qwen3.5:4b" else None,
                    tag_manifest=TAG_MANIFEST if model == "qwen3.5:4b" else None,
                )
    descriptor().write_text(
        local.encoded({"version": VERSION, "models": MODELS, "qwen35_tag_manifest": TAG_MANIFEST})
        + "\n"
    )
    print("Both pinned models verified. Restart API and worker to enable selection.", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["setup", "serve", "infer"])
    parser.add_argument("--model", choices=list(MODELS), default="qwen3.5:4b")
    parser.add_argument("--max-output", type=int, default=768)
    args = parser.parse_args()
    try:
        if args.command == "setup":
            setup()
        elif args.command == "serve":

            def stop(signum: int, frame: Any) -> None:
                raise KeyboardInterrupt

            signal.signal(signal.SIGTERM, stop)
            with local.serving(runtime_options=RUNTIME_OPTIONS) as child:
                print("Local model choices ready on loopback 11435. Ctrl+C stops them.", flush=True)
                while child.poll() is None:
                    time.sleep(0.5)
        else:
            if not 128 <= args.max_output <= 1500:
                raise local.GenerationUnavailable("Invalid output limit")
            packet = json.loads(sys.stdin.buffer.read(100_001))
            sys.stdout.write(local.encoded(infer(packet, args.max_output, args.model)))
    except KeyboardInterrupt:
        return
    except Exception:
        raise SystemExit("Local model selection failed; no provider content retained.") from None


if __name__ == "__main__":
    main()
