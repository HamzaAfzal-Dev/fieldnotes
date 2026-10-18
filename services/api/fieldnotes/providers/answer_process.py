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
) -> dict[str, Any]:
    end = min(
        time.monotonic() + config.answer_timeout_seconds,
        deadline if deadline is not None else float("inf"),
    )
    if time.monotonic() >= end:
        raise GenerationUnavailable("Local inference deadline expired")
    child = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "fieldnotes.providers.candidate_answers"
            if candidate
            else "fieldnotes.providers.ollama_answers",
            "infer",
            "--max-output",
            str(config.answer_max_output_tokens),
        ],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        start_new_session=False,
        env={
            name: os.environ[name]
            for name in ("PATH", "LANG", "LC_ALL", "SYSTEMROOT", "TMPDIR")
            if name in os.environ
        }
        | {"PYTHONIOENCODING": "utf-8"},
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
