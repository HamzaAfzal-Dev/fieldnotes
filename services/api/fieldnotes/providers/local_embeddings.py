"""Explicit model setup and deadline-isolated, offline inference. No source logging."""

import argparse
import hashlib
import json
import os
import sys
from collections.abc import Callable
from importlib.metadata import version
from pathlib import Path
from typing import Any

from fieldnotes.providers.embeddings import (
    DIMENSIONS,
    MODEL,
    PREPROCESSING,
    QUERY_PREFIX,
    Embedder,
    EmbeddingUnavailable,
    get_embedder,
    local_embedder,
    normalized,
)

REPOSITORY = "Qdrant/bge-small-en-v1.5-onnx-Q"
REVISION = "aa8f8b060edb00e03bfdd08813a2949946c8ba55"
FILES = [
    "model_optimized.onnx",
    "config.json",
    "tokenizer.json",
    "tokenizer_config.json",
    "special_tokens_map.json",
    "vocab.txt",
]


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def setup(root: Path, variant: str = "quantized") -> None:
    # Import checks platform/runtime compatibility before downloading weights.
    import fastembed  # noqa: F401
    import httpx

    repository, revision = REPOSITORY, REVISION
    if variant == "fp32":
        repository = "Xenova/bge-small-en-v1.5"
        revision = "ea104dacec62c0de699686887e3f920caeb4f3e3"
    elif variant != "quantized":
        raise EmbeddingUnavailable()
    # A profile installation is immutable; staging must use a different root.
    if (root / "manifest.json").exists():
        installed = validated_profile(root)
        if (
            installed.descriptor["repository"] != repository
            or installed.descriptor["revision"] != revision
        ):
            raise EmbeddingUnavailable()
        print("The pinned local model is already installed and verified.")
        return
    root.mkdir(parents=True, exist_ok=True)
    hashes = {}
    with httpx.Client(follow_redirects=True, timeout=120) as client:
        for name in FILES:
            destination = root / name
            temporary = root / (name + ".part")
            upstream = "onnx/model.onnx" if variant == "fp32" and name.endswith(".onnx") else name
            with client.stream(
                "GET", f"https://huggingface.co/{repository}/resolve/{revision}/{upstream}"
            ) as response:
                response.raise_for_status()
                size = 0
                with temporary.open("wb") as output:
                    for data in response.iter_bytes():
                        size += len(data)
                        if size > 200_000_000:
                            raise EmbeddingUnavailable()
                        output.write(data)
            temporary.replace(destination)
            hashes[name] = digest(destination)
    manifest = {
        "provider": "fastembed-local",
        "model": MODEL,
        "repository": repository,
        "revision": revision,
        "dimensions": DIMENSIONS,
        "metric": "cosine",
        "preprocessing": PREPROCESSING,
        "query_prefix": QUERY_PREFIX,
        "fastembed": version("fastembed"),
        "onnxruntime": version("onnxruntime"),
        "files": hashes,
    }
    temporary = root / "manifest.json.part"
    temporary.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
    temporary.replace(root / "manifest.json")
    print("Local model installed. Set FIELDNOTES_EMBEDDING_BACKEND=local for API and worker.")


def validated_profile(root: Path) -> Embedder:
    embedder = local_embedder(root)
    descriptor = embedder.descriptor
    if (
        descriptor["fastembed"] != version("fastembed")
        or descriptor["onnxruntime"] != version("onnxruntime")
        or set(descriptor["files"]) != set(FILES)
    ):
        raise EmbeddingUnavailable()
    for name, checksum in descriptor["files"].items():
        if digest(root / name) != checksum:
            raise EmbeddingUnavailable()
    return embedder


def infer(payload: dict[str, Any], *, reference: bool = False) -> list[list[float]]:
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
    os.environ["TOKENIZERS_PARALLELISM"] = "false"
    from tokenizers import Tokenizer

    root = Path(payload["root"])
    if validated_profile(root).profile_id != payload["profile"]:
        raise EmbeddingUnavailable()
    encode: Callable[[list[str]], list[Any]]
    if reference:
        from fastembed import TextEmbedding

        model = TextEmbedding(
            MODEL,
            specific_model_path=str(root),
            local_files_only=True,
            threads=2,
            providers=["CPUExecutionProvider"],
        )

        def reference_encode(windows: list[str]) -> list[Any]:
            return list(model.embed(windows, batch_size=16))

        encode = reference_encode
    else:
        from fieldnotes.providers.onnx_embeddings import encoder

        encode = encoder(root)
    tokenizer = Tokenizer.from_file(str(root / "tokenizer.json"))
    tokenizer.no_truncation()
    tokenizer.no_padding()
    results = []
    for text in payload["texts"]:
        offsets = tokenizer.encode(text, add_special_tokens=False).offsets
        windows = [
            text[offsets[i][0] : offsets[min(i + 383, len(offsets) - 1)][1]]
            for i in range(0, len(offsets), 384)
        ] or [""]
        if payload["query"]:
            windows = [QUERY_PREFIX + window for window in windows]
        vectors = encode(windows)
        results.append(
            normalized(
                [sum(float(v[i]) for v in vectors) / len(vectors) for i in range(DIMENSIONS)]
            )
        )
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["setup", "infer", "retry-failed"])
    parser.add_argument("--variant", choices=["quantized", "fp32"], default="quantized")
    args = parser.parse_args()
    try:
        if args.command == "setup":
            from fieldnotes.config import Settings

            setup(Settings().embedding_root, args.variant)
        elif args.command == "retry-failed":
            from sqlalchemy import create_engine, update

            from fieldnotes.config import Settings
            from fieldnotes.persistence.schema import note_embeddings, now, source_embeddings

            settings = Settings()
            embedder = get_embedder(settings)
            if embedder is None:
                raise EmbeddingUnavailable()
            engine = create_engine(settings.database_url, hide_parameters=True)
            try:
                with engine.begin() as conn:
                    for table in [source_embeddings, note_embeddings]:
                        conn.execute(
                            update(table)
                            .where(
                                table.c.profile_id == embedder.profile_id,
                                table.c.vector.is_(None),
                                table.c.attempts == 3,
                                (table.c.lease_until.is_(None) | (table.c.lease_until <= now())),
                            )
                            .values(
                                attempts=0,
                                lease_token=None,
                                lease_until=None,
                                next_attempt_at=now(),
                            )
                        )
            finally:
                engine.dispose()
            print("Failed embedding batches reset for the configured profile.")
        else:
            payload = json.loads(sys.stdin.read(1_000_000))
            print(json.dumps(infer(payload)))
    except Exception:
        # Third-party exceptions may contain source text, paths, or download credentials.
        print(
            "Local embeddings unavailable; verify the optional dependencies and model setup.",
            file=sys.stderr,
        )
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
