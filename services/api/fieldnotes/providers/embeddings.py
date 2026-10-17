"""Bounded, local-only embedding adapter. Model installation is an explicit command."""

import hashlib
import json
import math
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from threading import BoundedSemaphore
from typing import Any

from fieldnotes.config import Settings
from fieldnotes.providers.fakes import fake_embedding

_INFERENCE_SLOTS = BoundedSemaphore(2)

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
        if not _INFERENCE_SLOTS.acquire(blocking=False):
            raise EmbeddingUnavailable()
        try:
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
                timeout=15 if query else 60,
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
            _INFERENCE_SLOTS.release()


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
    try:
        manifest = json.loads((settings.embedding_root / "manifest.json").read_text())
        if (
            manifest["provider"] != "fastembed-local"
            or manifest["model"] != MODEL
            or manifest["dimensions"] != DIMENSIONS
            or manifest["preprocessing"] != PREPROCESSING
            or manifest["query_prefix"] != QUERY_PREFIX
            or not manifest["files"]
        ):
            raise EmbeddingUnavailable()
        return Embedder(manifest, settings.embedding_root)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise EmbeddingUnavailable() from exc
