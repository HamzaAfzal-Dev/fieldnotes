"""Versioned, dependency-free PDF output contract shared with the isolated parser."""

import unicodedata
from dataclasses import dataclass, field
from typing import Any

PDF_VERSION = "6.20.1"
PDF_IMAGE = "fieldnotes-pdf:6.20.1-v1"
PDF_PIPELINE = "pypdf-6.20.1-plain-v1"
PDF_NORMALIZATION = "pdf-nfc-lf-controls-v1"
MAX_PAGES = 200
MAX_CHARS = 2_000_000
MAX_INPUT = 25 * 1024 * 1024
MAX_OUTPUT = 8_100_000
PDF_ERRORS = {
    "encrypted_pdf",
    "ocr_required",
    "corrupt_pdf",
    "pdf_page_limit",
    "pdf_text_limit",
    "pdf_resource_limit",
    "parser_unavailable",
    "extraction_timeout",
    "parser_output_invalid",
}


class ParserFailure(Exception):
    def __init__(self, code: str, retryable: bool = False) -> None:
        self.code, self.retryable = code, retryable
        super().__init__(code)


@dataclass(frozen=True)
class Extraction:
    text: str
    pipeline: str
    normalization: str
    pages: list[dict[str, Any]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def normalize_page(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = "".join("\ufffd" if ord(c) < 32 and c not in "\t\n" else c for c in text)
    return unicodedata.normalize("NFC", text)


def pdf_result(pages: Any, max_chars: int = MAX_CHARS) -> Extraction:
    if not isinstance(pages, list) or not 1 <= len(pages) <= MAX_PAGES:
        raise ParserFailure("parser_output_invalid")
    parts: list[str] = []
    locators: list[dict[str, Any]] = []
    offset = 0
    for number, raw in enumerate(pages, 1):
        if not isinstance(raw, str) or len(raw) > MAX_CHARS:
            raise ParserFailure("parser_output_invalid")
        text = normalize_page(raw)
        try:
            text.encode("utf-8")
        except UnicodeError:
            raise ParserFailure("parser_output_invalid") from None
        if offset + len(text) > max_chars:
            raise ParserFailure("pdf_text_limit")
        parts.append(text)
        locators.append(
            {
                "page": number,
                "start_char": offset,
                "end_char": offset + len(text),
                "empty": not text.strip(),
            }
        )
        offset += len(text) + 2
    canonical = "\n\n".join(parts)
    if sum(c.isalnum() for c in canonical) < 20:
        raise ParserFailure("ocr_required")
    warnings = ["layout_review"]
    if "\ufffd" in canonical:
        warnings.append("unmapped_text")
    if any(page["empty"] for page in locators):
        warnings.append("partial_text")
    return Extraction(canonical, PDF_PIPELINE, PDF_NORMALIZATION, locators, warnings)
