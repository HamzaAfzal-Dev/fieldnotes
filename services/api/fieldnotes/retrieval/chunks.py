"""Deterministic code-point chunks. No model/tokenizer calls or text rewriting."""

import hashlib
import re
from dataclasses import dataclass
from typing import Any
from uuid import NAMESPACE_URL, uuid5

VERSION = "paragraph-codepoint-4000-overlap600-v1"
MAX_CHARS = 4000
OVERLAP = 600


@dataclass(frozen=True)
class Chunk:
    ordinal: int
    start_char: int
    end_char: int
    text: str
    text_sha256: str
    page_number: int | None
    heading: str | None


def split_chunks(body: str, pages: list[dict[str, Any]] | None = None) -> list[Chunk]:
    result: list[Chunk] = []
    ranges = pages or [{"start_char": 0, "end_char": len(body), "page": None}]
    for page in ranges:
        start, stop = page["start_char"], page["end_char"]
        heading = None
        while start < stop:
            end = min(start + MAX_CHARS, stop)
            if end < stop:
                # Prefer a paragraph boundary near the target; preserve code/long blocks
                # when they fit, with a hard code-point bound when they do not.
                boundary = body.rfind("\n\n", start + MAX_CHARS // 2, end)
                if boundary >= 0:
                    end = boundary + 2
                else:
                    boundary = body.rfind("\n", start + MAX_CHARS // 2, end)
                    if boundary >= 0:
                        end = boundary + 1
            value = body[start:end]
            headings = list(re.finditer(r"(?m)^#{1,6} (.{1,200})$", value))
            if headings:
                heading = headings[-1][1]
            if value.strip():
                result.append(
                    Chunk(
                        len(result),
                        start,
                        end,
                        value,
                        hashlib.sha256(value.encode()).hexdigest(),
                        page["page"],
                        heading,
                    )
                )
            if end == stop:
                break
            start = end - OVERLAP
    # Empty notes can still be recovered by their title. The empty evidence range
    # is explicitly authored content, not an invented quotation.
    if not result and not pages:
        result.append(Chunk(0, 0, 0, "", hashlib.sha256(b"").hexdigest(), None, None))
    return result


def chunk_id(kind: str, parent: str, version: str, ordinal: int, checksum: str) -> str:
    return str(
        uuid5(NAMESPACE_URL, f"fieldnotes/{kind}/{parent}/{version}/{VERSION}/{ordinal}/{checksum}")
    )
