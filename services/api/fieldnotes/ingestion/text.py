"""Bounded UTF-8 normalization only; no markup execution, fetching, or PDF parser."""

import hashlib
import unicodedata

from fieldnotes.domain.access import DomainError

PIPELINE = "utf8-reader-v1"
NORMALIZATION = "utf8-nfc-lf-v1"


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def canonicalize(data: bytes, max_chars: int = 2_000_000) -> str:
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise DomainError(415, "invalid_utf8") from None
    if any(ord(char) < 32 and char not in "\t\r\n" for char in text) or text.startswith(
        ("%PDF-", "PK\x03\x04")
    ):
        raise DomainError(415, "unsupported_type")
    text = unicodedata.normalize("NFC", text.replace("\r\n", "\n").replace("\r", "\n"))
    if not text.strip():
        raise DomainError(422, "empty_text")
    if len(text) > max_chars:
        raise DomainError(413, "text_too_large")
    return text
