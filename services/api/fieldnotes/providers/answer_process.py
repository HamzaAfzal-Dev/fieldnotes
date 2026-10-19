"""Hard wall deadline and cancellation around bounded local HTTP inference."""

import json
import os
import subprocess
import sys
import time
from collections.abc import Callable
from threading import Timer
from typing import Any

from fieldnotes.config import Settings
from fieldnotes.providers import groq_answers
from fieldnotes.providers.ollama_answers import GenerationUnavailable


class GenerationCancelled(GenerationUnavailable):
    pass


def generate(
    packet: dict[str, Any],
    config: Settings,
    active: Callable[[], bool],
    *,
    deadline: float | None = None,
    candidate: bool = False,
    candidate_timeout_seconds: int | None = None,
    candidate_json_output: bool = False,
    qwen35_candidate: bool = False,
    groq_prompt_version: str | None = None,
) -> dict[str, Any]:
    if type(qwen35_candidate) is not bool or (
        qwen35_candidate
        and (candidate or config.answer_model != "qwen3.5:4b" or not config.answer_models)
    ):
        raise GenerationUnavailable("Invalid Qwen3.5 evaluation profile")
    if type(candidate_json_output) is not bool or (candidate_json_output and not candidate):
        raise GenerationUnavailable("Invalid evaluation response format override")
    hosted = config.answer_backend == "groq"
    if groq_prompt_version is not None and (
        not hosted
        or type(groq_prompt_version) is not str
        or groq_prompt_version not in groq_answers.POLICIES
    ):
        raise GenerationUnavailable("Invalid Groq evaluation profile")
    if hosted and (
        candidate
        or qwen35_candidate
        or candidate_json_output
        or candidate_timeout_seconds is not None
    ):
        raise GenerationUnavailable("Invalid hosted evaluation override")
    timeout = config.answer_timeout_seconds
    if candidate_timeout_seconds is not None:
        if (
            not candidate
            or type(candidate_timeout_seconds) is not int
            or not 1 <= candidate_timeout_seconds <= 3600
        ):
            raise GenerationUnavailable("Invalid evaluation timeout override")
        timeout = candidate_timeout_seconds
    end = min(
        time.monotonic() + timeout,
        deadline if deadline is not None else float("inf"),
    )
    if time.monotonic() >= end:
        raise GenerationUnavailable("Local inference deadline expired")
    selected = bool(config.answer_models) and not candidate
    child = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "fieldnotes.providers.groq_answers"
            if hosted
            else "fieldnotes.providers.qwen35_answers"
            if qwen35_candidate
            else "fieldnotes.providers.candidate_answers"
            if candidate
            else "fieldnotes.providers.answer_models"
            if selected
            else "fieldnotes.providers.ollama_answers",
            "infer",
            "--max-output",
            str(config.answer_max_output_tokens),
        ]
        + (
            [
                "--timeout",
                str(timeout),
                "--prompt-version",
                groq_prompt_version or groq_answers.VERSION,
            ]
            if hosted
            else []
        )
        + (["--json-output"] if candidate_json_output else [])
        + (["--model", config.answer_model] if selected and not qwen35_candidate else []),
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        start_new_session=False,
        env={
            name: os.environ[name]
            for name in ("PATH", "LANG", "LC_ALL", "SYSTEMROOT", "TMPDIR")
            if name in os.environ
        }
        | {"PYTHONIOENCODING": "utf-8"}
        | (
            {
                "FIELDNOTES_GROQ_API_KEY_FILE": str(config.groq_api_key_file),
                **(
                    {"FIELDNOTES_GROQ_API_KEY": config.groq_api_key.get_secret_value()}
                    if config.groq_api_key is not None
                    else {}
                ),
            }
            if hosted
            else {}
        ),
    )

    # Stay in the owning worker process group so deployment shutdown also closes
    # the inference connection. This child never spawns descendants.
    def expire() -> None:
        try:
            if child.poll() is None:
                child.kill()
        except ProcessLookupError:
            pass

    watchdog = Timer(max(0.01, end - time.monotonic()), expire)
    watchdog.daemon = True
    watchdog.start()
    content: bytes | None = json.dumps(packet).encode()
    try:
        while time.monotonic() < end:
            if not active():
                raise GenerationCancelled("Run no longer active")
            try:
                output, _ = child.communicate(
                    input=content, timeout=min(0.25, max(0.01, end - time.monotonic()))
                )
                if time.monotonic() >= end:
                    raise GenerationUnavailable("Local inference deadline expired")
                if child.returncode or len(output) > 65_536:
                    raise GenerationUnavailable("Local inference failed")
                return dict(json.loads(output))
            except subprocess.TimeoutExpired:
                content = None  # communicate resumes without resending input.
        raise GenerationUnavailable("Local inference deadline expired")
    finally:
        watchdog.cancel()
        if child.poll() is None:
            child.terminate()
            try:
                child.communicate(timeout=2)
            except subprocess.TimeoutExpired:
                child.kill()
                child.communicate(timeout=2)
        for stream in (child.stdin, child.stdout, child.stderr):
            if stream is not None:
                stream.close()
