"""Deterministic test doubles. No provider calls or semantic claims."""

import hashlib


def fake_embedding(text: str, dimensions: int = 8) -> list[float]:
    digest = hashlib.sha256(text.encode()).digest()
    return [(digest[index % len(digest)] - 128) / 128 for index in range(dimensions)]


def fake_answer() -> dict[str, str]:
    return {"status": "insufficient_evidence", "label": "Deterministic fake; no answer generated"}
