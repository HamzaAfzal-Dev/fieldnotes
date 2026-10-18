"""Ordinary CI exercises the staged-migration harness without model downloads."""

from pathlib import Path
from typing import Any

import pytest

from fieldnotes.providers.embeddings import Embedder
from fieldnotes.retrieval.evaluation import EvaluationError
from fieldnotes.retrieval.model_validation import migration, parity


def provider(root: Path, model: str) -> Embedder:
    return Embedder({"provider": "deterministic-fake", "model": model, "dimensions": 384}, root)


def test_real_profile_migration_harness_with_deterministic_transport(
    monkeypatch: Any, tmp_path: Path
) -> None:
    old = provider(tmp_path / "old", "old")
    new = provider(tmp_path / "new", "new")
    monkeypatch.setattr(
        "fieldnotes.api.search.get_embedder",
        lambda settings: old if settings.embedding_root == old.root else new,
    )
    report = migration(old, new)
    assert report["old_profile_id"] == old.profile_id
    assert report["new_profile_id"] == new.profile_id
    assert report["unexpected_errors"] == 0 and len(report["checks"]) == 7


def test_migration_rejects_identical_profiles_before_allocation(tmp_path: Path) -> None:
    old = provider(tmp_path, "same")
    with pytest.raises(EvaluationError, match="distinct profile"):
        migration(old, old)


def test_parity_checks_every_public_chunk_query_and_edge_case(
    monkeypatch: Any, tmp_path: Path
) -> None:
    observed = []

    def infer(payload: Any, *, reference: bool = False) -> Any:
        observed.append((payload["query"], reference, len(payload["texts"])))
        assert 1 <= len(payload["texts"]) <= 16
        return [[1.0] * 384 for _ in payload["texts"]]

    monkeypatch.setattr("fieldnotes.retrieval.model_validation.infer", infer)
    report = parity(provider(tmp_path, "test"))
    assert report["compared_vectors"] == 112
    assert sum(size for query, reference, size in observed if query and not reference) == 50
    assert report["maximum_absolute_difference"] == 0

    def divergent(payload: Any, *, reference: bool = False) -> Any:
        return [[0.0 if reference else 1.0] * 384 for _ in payload["texts"]]

    monkeypatch.setattr("fieldnotes.retrieval.model_validation.infer", divergent)
    with pytest.raises(EvaluationError, match="differs from the reference"):
        parity(provider(tmp_path, "test"))
