"""Synthetic PDFs only. No network, real documents, or external fonts."""

import io
from pathlib import Path

import reportlab
from PIL import Image
from pypdf import PdfReader, PdfWriter
from pypdf.generic import DecodedStreamObject, NameObject
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas


def research_pdf(blank_middle: bool = False) -> bytes:
    pdfmetrics.registerFont(
        TTFont("FixtureVera", str(Path(reportlab.__file__).parent / "fonts/Vera.ttf"))
    )
    output = io.BytesIO()
    canvas = Canvas(output)
    canvas.setFont("FixtureVera", 11)
    canvas.drawString(40, 760, "Synthetic research: Café and office ligature ﬁ")
    canvas.drawString(40, 720, "Left column: preserve the question.")
    canvas.drawString(300, 720, "Right column: inspect the evidence.")
    canvas.drawString(40, 680, "Table: Method | Observation")
    canvas.drawString(40, 660, "Direct | Reading order needs review")
    canvas.drawString(40, 620, "    return evidence  # code indentation")
    canvas.drawString(40, 40, "Synthetic footer: first source page")
    canvas.showPage()
    if blank_middle:
        canvas.showPage()
    canvas.setFont("FixtureVera", 11)
    canvas.drawString(40, 760, "Second reading: keep uncertainty and disagreement.")
    canvas.drawString(40, 720, "<script>window.injected = true</script>")
    canvas.save()
    return output.getvalue()


def unsupported_pdf(kind: str) -> bytes:
    output = io.BytesIO()
    if kind == "scanned":
        canvas = Canvas(output)
        canvas.drawImage(ImageReader(Image.new("RGB", (64, 64), "gray")), 40, 600, 100, 100)
        canvas.save()
    else:
        writer = PdfWriter()
        if kind == "encrypted":
            for page in PdfReader(io.BytesIO(research_pdf())).pages:
                writer.add_page(page)
            writer.encrypt("synthetic-test-password")
        elif kind == "page_limit":
            for _ in range(201):
                writer.add_blank_page(width=100, height=100)
        elif kind == "stream_limit":
            page = writer.add_blank_page(width=100, height=100)
            stream = DecodedStreamObject()
            stream.set_data(b"q\n" * (9 * 1024 * 1024))
            page[NameObject("/Contents")] = writer._add_object(stream.flate_encode())
        writer.write(output)
    return output.getvalue()
