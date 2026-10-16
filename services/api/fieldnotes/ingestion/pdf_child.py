"""Container-only entry point. No application imports, credentials, or filesystem inputs."""

import io
import json
import logging
import signal
import sys
from importlib.metadata import version

from pdf_contract import (  # type: ignore[import-not-found]
    MAX_CHARS,
    MAX_INPUT,
    MAX_PAGES,
    PDF_VERSION,
    ParserFailure,
    normalize_page,
    pdf_result,
)
from pypdf import PdfReader


def main() -> None:
    signal.alarm(25)  # Also terminates abandoned containers if the parent worker dies.
    logging.disable(logging.CRITICAL)
    result: dict[str, object]
    try:
        if version("pypdf") != PDF_VERSION:
            raise ParserFailure("parser_unavailable")
        data = sys.stdin.buffer.read(MAX_INPUT + 1)
        if len(data) > MAX_INPUT or not data.startswith(b"%PDF-"):
            raise ParserFailure("corrupt_pdf")
        reader = PdfReader(io.BytesIO(data), strict=True)
        if reader.is_encrypted:
            raise ParserFailure("encrypted_pdf")
        if not 1 <= len(reader.pages) <= MAX_PAGES:
            raise ParserFailure("pdf_page_limit")
        pages: list[str] = []
        length = 0
        for page in reader.pages:
            # Decompression itself is protected by container memory/CPU/deadline limits.
            contents = page.get_contents()
            if contents is not None and len(contents.get_data()) > 16 * 1024 * 1024:
                raise ParserFailure("pdf_resource_limit")
            text = normalize_page(page.extract_text(extraction_mode="plain") or "")
            length += len(text) + (2 if pages else 0)
            if length > MAX_CHARS:
                raise ParserFailure("pdf_text_limit")
            pages.append(text)
        pdf_result(pages)
        result = {"pages": pages}
    except ParserFailure as exc:
        result = {"error": exc.code}
    except MemoryError:
        result = {"error": "pdf_resource_limit"}
    except Exception:
        # Parser exceptions may contain private PDF fragments; never print them.
        result = {"error": "corrupt_pdf"}
    sys.stdout.write(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
