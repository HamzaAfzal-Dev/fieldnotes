"""Small offline BGE execution path; parity-checked against pinned FastEmbed.

Keep one-shot process isolation without importing FastEmbed's unrelated model stacks.
Model/window preprocessing and float32 CLS normalization match FastEmbed 0.7.4.
"""

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any


def encoder(root: Path) -> Callable[[list[str]], list[Any]]:
    import numpy as np
    import onnxruntime as ort
    from tokenizers import AddedToken, Tokenizer

    config = json.loads((root / "config.json").read_text())
    tokenizer_config = json.loads((root / "tokenizer_config.json").read_text())
    context = min(
        tokenizer_config.get("model_max_length", 512), tokenizer_config.get("max_length", 512)
    )
    if not 1 <= context <= 512:
        raise ValueError("Unsupported context")
    tokenizer = Tokenizer.from_file(str(root / "tokenizer.json"))
    tokenizer.enable_truncation(max_length=context)
    tokenizer.enable_padding(
        pad_id=config.get("pad_token_id", 0), pad_token=tokenizer_config["pad_token"]
    )
    for token in json.loads((root / "special_tokens_map.json").read_text()).values():
        tokenizer.add_special_tokens([token if isinstance(token, str) else AddedToken(**token)])
    options = ort.SessionOptions()
    options.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
    options.intra_op_num_threads = options.inter_op_num_threads = 2
    model = ort.InferenceSession(
        str(root / "model_optimized.onnx"),
        sess_options=options,
        providers=["CPUExecutionProvider"],
    )
    names = {node.name for node in model.get_inputs()}
    if not {"input_ids"} <= names <= {"input_ids", "attention_mask", "token_type_ids"}:
        raise ValueError("Unsupported model inputs")

    def encode(windows: list[str]) -> list[Any]:
        vectors = []
        for offset in range(0, len(windows), 16):
            encoded = tokenizer.encode_batch(windows[offset : offset + 16])
            ids = np.asarray([item.ids for item in encoded], dtype=np.int64)
            inputs = {"input_ids": ids}
            if "attention_mask" in names:
                inputs["attention_mask"] = np.asarray(
                    [item.attention_mask for item in encoded], dtype=np.int64
                )
            if "token_type_ids" in names:
                inputs["token_type_ids"] = np.zeros_like(ids)
            output = model.run(None, inputs)[0]
            if output.ndim == 3:
                output = output[:, 0]
            if output.ndim != 2 or output.shape != (len(encoded), 384):
                raise ValueError("Unsupported model outputs")
            norms = np.maximum(np.linalg.norm(output, ord=2, axis=1, keepdims=True), 1e-12)
            vectors.extend(output / norms)
        return vectors

    return encode
