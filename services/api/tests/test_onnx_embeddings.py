"""Offline runtime contracts without downloading optional models in ordinary CI."""

import hashlib
import json
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest

from fieldnotes.providers import local_embeddings as local
from fieldnotes.providers.embeddings import (
    DIMENSIONS,
    MODEL,
    PREPROCESSING,
    QUERY_PREFIX,
    EmbeddingUnavailable,
)
from fieldnotes.providers.onnx_embeddings import encoder


def test_direct_runtime_uses_cpu_cls_normalization_and_bounded_batches(
    tmp_path: Path, monkeypatch: Any
) -> None:
    for name, value in {
        "config.json": {"pad_token_id": 0},
        "tokenizer_config.json": {"model_max_length": 512, "pad_token": "[PAD]"},
        "special_tokens_map.json": {"cls_token": "[CLS]"},
    }.items():
        (tmp_path / name).write_text(json.dumps(value))
    batches = []

    class Tokenizer:
        @staticmethod
        def from_file(_: str) -> Any:
            return Tokenizer()

        def enable_truncation(self, *, max_length: int) -> None:
            assert max_length == 512

        def enable_padding(self, **kwargs: Any) -> None:
            assert kwargs == {"pad_id": 0, "pad_token": "[PAD]"}

        def add_special_tokens(self, tokens: Any) -> None:
            assert tokens == ["[CLS]"]

        def encode_batch(self, windows: Any) -> Any:
            return [SimpleNamespace(ids=[101, 17, 102], attention_mask=[1, 1, 1]) for _ in windows]

    class Model:
        def get_inputs(self) -> Any:
            return [
                SimpleNamespace(name=name)
                for name in ["input_ids", "attention_mask", "token_type_ids"]
            ]

        def run(self, names: Any, inputs: Any) -> Any:
            size = len(inputs["input_ids"])
            assert size <= 16
            assert inputs["input_ids"].dtype == np.int64
            assert not inputs["token_type_ids"].any()
            batches.append(size)
            output = np.zeros((size, 2, 384), dtype=np.float32)
            output[:, 0, :2] = [3, 4]
            output[:, 1, :2] = [300, -400]  # Mean pooling would fail the contract.
            return [output]

    def session(path: str, **kwargs: Any) -> Any:
        assert path == str(tmp_path / "model_optimized.onnx")
        assert kwargs["providers"] == ["CPUExecutionProvider"]
        assert kwargs["sess_options"].intra_op_num_threads == 2
        return Model()

    monkeypatch.setitem(
        sys.modules, "tokenizers", SimpleNamespace(Tokenizer=Tokenizer, AddedToken=None)
    )
    monkeypatch.setitem(
        sys.modules,
        "onnxruntime",
        SimpleNamespace(
            SessionOptions=SimpleNamespace,
            GraphOptimizationLevel=SimpleNamespace(ORT_ENABLE_ALL=99),
            InferenceSession=session,
        ),
    )
    result = encoder(tmp_path)(["fixture"] * 17)
    assert batches == [16, 1]
    assert len(result) == 17
    assert all(np.allclose(vector[:2], [0.6, 0.8]) for vector in result)


def test_installed_profile_hashes_runtime_versions_and_immutable_setup(
    tmp_path: Path, monkeypatch: Any
) -> None:
    files = {}
    for name in local.FILES:
        body = b"Synthetic model asset for manifest validation only."
        (tmp_path / name).write_bytes(body)
        files[name] = hashlib.sha256(body).hexdigest()
    descriptor = {
        "provider": "fastembed-local",
        "model": MODEL,
        "dimensions": DIMENSIONS,
        "preprocessing": PREPROCESSING,
        "query_prefix": QUERY_PREFIX,
        "repository": local.REPOSITORY,
        "revision": local.REVISION,
        "fastembed": "test-version",
        "onnxruntime": "test-version",
        "files": files,
    }
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps(descriptor))
    monkeypatch.setattr(local, "version", lambda _: "test-version")
    monkeypatch.setitem(sys.modules, "fastembed", SimpleNamespace())
    original = manifest.read_bytes()
    profile = local.validated_profile(tmp_path)
    local.setup(tmp_path)  # Idempotent verification never replaces an installed profile.
    assert manifest.read_bytes() == original
    with pytest.raises(EmbeddingUnavailable):
        local.setup(tmp_path, "fp32")
    assert manifest.read_bytes() == original
    monkeypatch.setattr(local, "version", lambda _: "incompatible-runtime")
    with pytest.raises(EmbeddingUnavailable):
        local.validated_profile(tmp_path)
    monkeypatch.setattr(local, "version", lambda _: "test-version")
    (tmp_path / "model_optimized.onnx").write_bytes(b"Changed weights must fail closed.")
    with pytest.raises(EmbeddingUnavailable):
        local.validated_profile(tmp_path)
    assert profile.profile_id
