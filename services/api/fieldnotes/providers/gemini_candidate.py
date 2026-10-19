"""Synthetic evaluation only; Gemini is not an application backend or fallback."""

import argparse
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import httpx

from fieldnotes.providers.answers import POLICY, validate_output
from fieldnotes.providers.groq_answers import COMPARISON_POLICY, SCHEMA
from fieldnotes.providers.ollama_answers import GenerationUnavailable, encoded

MODEL = "gemini-3.8-flash"
MODELS = (MODEL, "gemini-3.5-flash-lite")
VERSION = "gemini-evidence-draft-v1"
ENDPOINT = f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent"
MAXIMUM = 1500  # Includes reported thinking tokens, not just visible answer tokens.
TIMEOUT = 180  # Stall guard, not an answer-latency acceptance criterion.
CONTEXT = 8192
KEY_FILE = Path(__file__).resolve().parents[4] / ".data/gemini-api-key"
INSTRUCTIONS = POLICY + "\n\n" + COMPARISON_POLICY


class CandidateUnavailable(GenerationUnavailable):
    """Safe fixed error code; never include provider bodies, requests or credentials."""


def available(path: Path = KEY_FILE) -> bool:
    try:
        stat = path.stat()
        return path.is_file() and 0 < stat.st_size <= 1024 and not stat.st_mode & 0o077
    except OSError:
        return False


def credential(path: Path) -> str:
    if not available(path):
        raise CandidateUnavailable("credential_unavailable")
    try:
        with path.open("rb") as stream:
            value = stream.read(1025).decode().strip()
        if value.startswith("GEMINI_API_KEY="):
            value = value.split("=", 1)[1].strip().strip("\"'")
        if not value or len(value) > 1024 or any(c.isspace() for c in value):
            raise ValueError
        return value
    except (OSError, ValueError):
        raise CandidateUnavailable("credential_invalid") from None


def endpoint(model: str = MODEL) -> str:
    if type(model) is not str or model not in MODELS:
        raise CandidateUnavailable("model_not_allowlisted")
    return f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"


def payload(packet: dict[str, Any]) -> dict[str, Any]:
    data = {
        "question": packet["question"],
        "evidence": [
            {key: item[key] for key in ("citation_id", "target_type", "title", "text")}
            for item in packet["evidence"]
        ],
    }
    return {
        "systemInstruction": {"parts": [{"text": INSTRUCTIONS}]},
        "contents": [{"role": "user", "parts": [{"text": encoded(data)}]}],
        "generationConfig": {
            "temperature": 1,
            "candidateCount": 1,
            "maxOutputTokens": MAXIMUM,
            "thinkingConfig": {"thinkingLevel": "low", "includeThoughts": False},
            "responseMimeType": "application/json",
            "responseJsonSchema": SCHEMA,
        },
    }


def input_bound(packet: dict[str, Any]) -> int:
    return len(encoded(payload(packet)).encode()) + 512


def identity(model: str = MODEL) -> str:
    return (
        "gemini-"
        + hashlib.sha256(
            encoded(
                [
                    endpoint(model),
                    VERSION,
                    INSTRUCTIONS,
                    SCHEMA,
                    MAXIMUM,
                    TIMEOUT,
                    CONTEXT,
                    "temperature=1;thinking=low;no-tools;no-retry;synthetic-only",
                ]
            ).encode()
        ).hexdigest()[:40]
    )


def infer(
    packet: dict[str, Any], key_file: Path = KEY_FILE, *, model: str = MODEL
) -> dict[str, Any]:
    url = endpoint(model)
    if input_bound(packet) + MAXIMUM > CONTEXT:
        raise CandidateUnavailable("context_exceeded")
    key = credential(key_file)
    try:
        with httpx.Client(timeout=TIMEOUT, trust_env=False, follow_redirects=False) as client:
            with client.stream(
                "POST", url, headers={"x-goog-api-key": key}, json=payload(packet)
            ) as response:
                if response.status_code != 200:
                    code = response.status_code
                    raise CandidateUnavailable(f"http_{code}")
                content = bytearray()
                for block in response.iter_bytes(chunk_size=4096):
                    content.extend(block)
                    if len(content) > 65536:
                        raise CandidateUnavailable("response_exceeded")
        data = json.loads(content)
        usage = data["usageMetadata"]
        incoming = usage["promptTokenCount"]
        visible = usage.get("candidatesTokenCount", 0)
        thoughts = usage.get("thoughtsTokenCount", 0)
        total = usage["totalTokenCount"]
        if (
            any(type(v) is not int for v in (incoming, visible, thoughts, total))
            or not 0 < incoming <= input_bound(packet)
            or visible < 0
            or thoughts < 0
            or not 0 < visible + thoughts <= MAXIMUM
            or total != incoming + visible + thoughts
            or not isinstance(data.get("modelVersion"), str)
            or not (data["modelVersion"] == model or data["modelVersion"].startswith(model + "-"))
        ):
            raise CandidateUnavailable("unverified_usage_or_model")
        result: dict[str, Any] = {
            "output": None,
            "input_tokens": incoming,
            "output_tokens": visible + thoughts,
            "visible_tokens": visible,
            "thinking_tokens": thoughts,
            "model_version": data["modelVersion"],
        }
        candidates = data.get("candidates", [])
        if len(candidates) == 1 and candidates[0].get("finishReason") == "STOP":
            parts = candidates[0].get("content", {}).get("parts", [])
            if parts and all(
                isinstance(p, dict)
                and isinstance(p.get("text"), str)
                and not p.get("thought")
                and not (set(p) - {"text", "thought", "thoughtSignature"})
                for p in parts
            ):
                try:
                    raw = json.loads("".join(p["text"] for p in parts))
                    result["output"] = validate_output(raw, packet)
                except (ValueError, TypeError):
                    pass  # Verified usage is retained even for an invalid final answer.
        return result
    except (httpx.HTTPError, ValueError, TypeError, KeyError, IndexError):
        raise CandidateUnavailable("transport_or_response_invalid") from None


def generate(
    packet: dict[str, Any], key_file: Path = KEY_FILE, *, model: str = MODEL
) -> dict[str, Any]:
    """Bounded isolated child; only this explicit offline harness can invoke Gemini."""
    endpoint(model)
    child = subprocess.run(
        [
            sys.executable,
            "-m",
            "fieldnotes.providers.gemini_candidate",
            "--model",
            model,
            "--key-file",
            str(key_file),
        ],
        input=encoded(packet).encode(),
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        timeout=TIMEOUT + 5,
        env={
            name: os.environ[name]
            for name in ("PATH", "LANG", "LC_ALL", "SYSTEMROOT", "TMPDIR")
            if name in os.environ
        }
        | {"PYTHONIOENCODING": "utf-8"},
    )
    if child.returncode or len(child.stdout) > 65536:
        raise CandidateUnavailable("child_failed_unknown_usage")
    result = json.loads(child.stdout)
    if "error" in result:
        code = result["error"]
        if code not in {
            "credential_unavailable",
            "credential_invalid",
            "context_exceeded",
            "http_400",
            "http_401",
            "http_403",
            "http_404",
            "http_429",
            "http_500",
            "http_503",
            "response_exceeded",
            "unverified_usage_or_model",
            "transport_or_response_invalid",
        }:
            code = "provider_unavailable"
        raise CandidateUnavailable(code)
    return dict(result)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--key-file", type=Path, default=KEY_FILE)
    parser.add_argument("--model", choices=MODELS, default=MODEL)
    args = parser.parse_args()
    try:
        raw = sys.stdin.buffer.read(100001)
        if len(raw) > 100000:
            raise CandidateUnavailable("context_exceeded")
        result = infer(json.loads(raw), args.key_file, model=args.model)
    except CandidateUnavailable as exc:
        result = {"error": str(exc)}
    except Exception:
        result = {"error": "provider_unavailable"}
    sys.stdout.write(encoded(result))


if __name__ == "__main__":
    main()
