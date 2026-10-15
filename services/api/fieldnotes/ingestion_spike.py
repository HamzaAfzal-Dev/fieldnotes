"""M0 in-memory PDF locator spike; NOT a production upload/parser boundary."""

import io
from dataclasses import dataclass

from pypdf import PdfReader


@dataclass(frozen=True)
class PageLocator:
    page: int
    start_char: int
    end_char: int


def extract_pdf(data: bytes) -> tuple[str, list[PageLocator]]:
    pages = PdfReader(io.BytesIO(data)).pages
    parts: list[str] = []
    locators: list[PageLocator] = []
    offset = 0
    for index, page in enumerate(pages, start=1):
        text = (page.extract_text() or "").replace("\r\n", "\n").strip()
        parts.append(text)
        locators.append(PageLocator(index, offset, offset + len(text)))
        offset += len(text) + 2
    return "\n\n".join(parts), locators
