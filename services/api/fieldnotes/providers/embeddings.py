"""Bounded, local-only embedding adapter. Model installation is an explicit command."""

from __future__ import annotations

import hashlib
import json
import math
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from threading import BoundedSemaphore
from typing import TYPE_CHECKING, Any

from fieldnotes.providers.fakes import fake_embedding

if TYPE_CHECKING:
    from fieldnotes.config import Settings

_INFERENCE_SLOTS = BoundedSemaphore(2)
# Admission is shared across adapter instances. Bound both occupied request threads
# and CPU/memory: six outstanding queries, at most two inference subprocesses.
_QUERY_ADMISSIONS = BoundedSemaphore(6)
_QUERY_WAIT_SECONDS = 1.5
_QUERY_DEADLINE_SECONDS = 15.0

DIMENSIONS = 384
MODEL = "BAAI/bge-small-en-v1.5"
PREPROCESSING = "canonical-384-token-windows-mean-l2-v1"
QUERY_PREFIX = "Represent this sentence for searching relevant passages: "


class EmbeddingUnavailable(Exception):
    """Content-free provider error; safe for fallback/status handling."""


def normalized(values: list[float]) -> list[float]:
    if len(values) != DIMENSIONS or any(not math.isfinite(x) for x in values):
        raise EmbeddingUnavailable()
    norm = math.hypot(*values)
    if not math.isfinite(norm) or norm <= 0:
        raise EmbeddingUnavailable()
    return [x / norm for x in values]


@dataclass(frozen=True)
class Embedder:
    descriptor: dict[str, Any]
    root: Path | None = None

    @property
    def profile_id(self) -> str:
        return hashlib.sha256(json.dumps(self.descriptor, sort_keys=True).encode()).hexdigest()

    def embed(self, texts: list[str], *, query: bool = False) -> list[list[float]]:
        if not 1 <= len(texts) <= 16 or any(len(t) > 4000 for t in texts):
            raise EmbeddingUnavailable()
        if self.descriptor["provider"] == "deterministic-fake":
            return [normalized(fake_embedding(t, DIMENSIONS)) for t in texts]
        started = time.monotonic()
        if query and not _QUERY_ADMISSIONS.acquire(blocking=False):
            raise EmbeddingUnavailable()
        acquired = False
        try:
            acquired = (
                _INFERENCE_SLOTS.acquire(timeout=_QUERY_WAIT_SECONDS)
                if query
                else _INFERENCE_SLOTS.acquire(blocking=False)
            )
            if not acquired:
                raise EmbeddingUnavailable()
            timeout = _QUERY_DEADLINE_SECONDS - (time.monotonic() - started) if query else 60
            if timeout <= 0:
                raise EmbeddingUnavailable()
            result = subprocess.run(
                [sys.executable, "-m", "fieldnotes.providers.local_embeddings", "infer"],
                input=json.dumps(
                    {
                        "root": str(self.root),
                        "profile": self.profile_id,
                        "texts": texts,
                        "query": query,
                    }
                ),
                text=True,
                capture_output=True,
                timeout=timeout,
            )
            if result.returncode or len(result.stdout) > 500_000:
                raise EmbeddingUnavailable()
            vectors = json.loads(result.stdout)
            if len(vectors) != len(texts):
                raise EmbeddingUnavailable()
            return [normalized([float(x) for x in vector]) for vector in vectors]
        except (OSError, subprocess.SubprocessError, ValueError, TypeError) as exc:
            raise EmbeddingUnavailable() from exc
        finally:
            if acquired:
                _INFERENCE_SLOTS.release()
            if query:
                _QUERY_ADMISSIONS.release()


def get_embedder(settings: Settings) -> Embedder | None:
    if settings.embedding_backend == "off":
        return None
    if settings.embedding_backend == "fake":
        return Embedder(
            {
                "provider": "deterministic-fake",
                "model": "sha256-transport-only-v1",
                "dimensions": DIMENSIONS,
                "metric": "cosine",
                "preprocessing": "raw-v1",
            }
        )
    return local_embedder(settings.embedding_root)


def local_embedder(root: Path) -> Embedder:
    """Read the same local profile without importing API/application configuration."""
    try:
        manifest = json.loads((root / "manifest.json").read_text())
        if (
            manifest["provider"] != "fastembed-local"
            or manifest["model"] != MODEL
            or manifest["dimensions"] != DIMENSIONS
            or manifest["preprocessing"] != PREPROCESSING
            or manifest["query_prefix"] != QUERY_PREFIX
            or not manifest["files"]
        ):
            raise EmbeddingUnavailable()
        return Embedder(manifest, root)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise EmbeddingUnavailable() from exc
