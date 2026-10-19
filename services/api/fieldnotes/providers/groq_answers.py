"""Opt-in Groq chat completions; fixed endpoint, no tools, no automatic retries."""

import argparse
import hashlib
import json
import sys
from typing import Any

import httpx

from fieldnotes.config import Settings
from fieldnotes.providers.answers import POLICY, REPAIR_CODE, REPAIR_POLICY
from fieldnotes.providers.ollama_answers import GenerationUnavailable, encoded

ENDPOINT = "https://api.groq.com/openai/v1/chat/completions"
MODEL = "openai/gpt-oss-120b"
VERSION = "groq-evidence-draft-v1"
CONTEXT = 8192  # Application bound, intentionally below the provider's context.
RETENTION = "groq-default-up-to-30-days-v1"
SCHEMA = {
    "type": "object",
    "properties": {
        "status": {"type": "string", "enum": ["complete", "insufficient_evidence"]},
        "claims": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "text": {"type": "string"},
                    "evidence_ids": {"type": "array", "items": {"type": "string"}},
                    "exact_quote": {"type": ["string", "null"]},
                },
                "required": ["text", "evidence_ids", "exact_quote"],
                "additionalProperties": False,
            },
        },
        "limitations": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["status", "claims", "limitations"],
    "additionalProperties": False,
}


def available(config: Settings) -> bool:
    if config.groq_api_key is not None:
        return bool(config.groq_api_key.get_secret_value().strip())
    try:
        stat = config.groq_api_key_file.stat()
        return (
            config.groq_api_key_file.is_file()
            and 0 < stat.st_size <= 1024
            and not stat.st_mode & 0o077
        )
    except OSError:
        return False


def credential(config: Settings) -> str:
    if not available(config):
        raise GenerationUnavailable("Groq credential unavailable")
    if config.groq_api_key is not None:
        value = config.groq_api_key.get_secret_value().strip()
    else:
        with config.groq_api_key_file.open("rb") as stream:
            value = stream.read(1025).decode().strip()
    if not value or len(value) > 1024 or any(char.isspace() for char in value):
        raise GenerationUnavailable("Invalid Groq credential")
    return value


def messages(packet: dict[str, Any]) -> list[dict[str, str]]:
    policy = POLICY + "\nReturn only the required answer JSON. Do not include reasoning."
    if packet.get("repair") == REPAIR_CODE:
        policy += "\n" + REPAIR_POLICY
    data = {
        "question": packet["question"],
        "evidence": [
            {key: item[key] for key in ["citation_id", "target_type", "title", "text"]}
            for item in packet["evidence"]
        ],
    }
    return [{"role": "system", "content": policy}, {"role": "user", "content": encoded(data)}]


def payload(packet: dict[str, Any], maximum: int) -> dict[str, Any]:
    return {
        "model": MODEL,
        "messages": messages(packet),
        "temperature": 0,
        "reasoning_effort": "low",
        "include_reasoning": False,
        "max_completion_tokens": maximum,
        "stream": False,
        "n": 1,
        "response_format": {
            "type": "json_schema",
            "json_schema": {
                "name": "fieldnotes_answer",
                "strict": True,
                "schema": SCHEMA,
            },
        },
    }


def input_bound(packet: dict[str, Any]) -> int:
    # Include schema and chat framing; UTF-8 bytes conservatively bound text tokens.
    return len(encoded(payload(packet, 1500)).encode()) + 512


def identity(config: Settings) -> str:
    material = [
        ENDPOINT,
        MODEL,
        VERSION,
        POLICY,
        REPAIR_POLICY,
        SCHEMA,
        RETENTION,
        CONTEXT,
        config.answer_max_output_tokens,
        config.answer_timeout_seconds,
        "temperature=0;reasoning=low;include_reasoning=false;no-tools;no-retry",
    ]
    return "groq-" + hashlib.sha256(encoded(material).encode()).hexdigest()[:40]


def infer(packet: dict[str, Any], config: Settings) -> dict[str, Any]:
    maximum = config.answer_max_output_tokens
    if input_bound(packet) + maximum > CONTEXT:
        raise GenerationUnavailable("Groq context exceeds application bound")
    key = credential(config)
    try:
        with httpx.Client(
            timeout=config.answer_timeout_seconds, trust_env=False, follow_redirects=False
        ) as client:
            with client.stream(
                "POST",
                ENDPOINT,
                headers={"Authorization": "Bearer " + key},
                json=payload(packet, maximum),
            ) as response:
                # Never retain provider error bodies, which may echo private input.
                if response.status_code != 200:
                    raise GenerationUnavailable("Groq request failed")
                content = bytearray()
                for block in response.iter_bytes(chunk_size=4096):
                    content.extend(block)
                    if len(content) > 65536:
                        raise GenerationUnavailable("Groq response exceeds bound")
        data = json.loads(content)
        usage = data["usage"]
        incoming, outgoing = usage["prompt_tokens"], usage["completion_tokens"]
        if (
            type(incoming) is not int
            or type(outgoing) is not int
            or not 0 < incoming <= input_bound(packet)
            or not 0 < outgoing <= maximum
            or data.get("model") != MODEL
        ):
            raise GenerationUnavailable("Groq usage or model identity invalid")
        choices = data["choices"]
        output = None
        if len(choices) == 1 and choices[0].get("finish_reason") == "stop":
            message = choices[0]["message"]
            if (
                not message.get("tool_calls")
                and not message.get("function_call")
                and not message.get("refusal")
            ):
                try:
                    output = json.loads(message["content"])
                except (ValueError, TypeError, KeyError):
                    pass  # Keep verified usage for a completed invalid response.
        return {"output": output, "input_tokens": incoming, "output_tokens": outgoing}
    except (httpx.HTTPError, ValueError, KeyError, TypeError, IndexError):
        raise GenerationUnavailable("Groq response unavailable or invalid") from None


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["infer"])
    parser.add_argument("--max-output", type=int, required=True)
    parser.add_argument("--timeout", type=int, required=True)
    args = parser.parse_args()
    try:
        if not 128 <= args.max_output <= 1500 or not 5 <= args.timeout <= 3600:
            raise ValueError("Invalid bounds")
        config = Settings(
            **{
                "_env_file": None,
                "answer_backend": "groq",
                "answer_max_output_tokens": args.max_output,
                "answer_timeout_seconds": args.timeout,
            }
        )
        packet = json.loads(sys.stdin.buffer.read(100001))
        sys.stdout.write(encoded(infer(packet, config)))
    except Exception:
        raise SystemExit("Groq generation failed; no provider content retained.") from None


if __name__ == "__main__":
    main()
