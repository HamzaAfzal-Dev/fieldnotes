import io
from typing import Any

from reportlab.pdfgen.canvas import Canvas
from sqlalchemy import text

from fieldnotes.ingestion_spike import extract_pdf
from fieldnotes.providers.fakes import fake_answer, fake_embedding


def test_two_page_pdf_locators() -> None:
    output = io.BytesIO()
    canvas = Canvas(output)
    canvas.drawString(40, 750, "First page: a question about evidence.")
    canvas.drawString(40, 710, "Second paragraph: return to the source.")
    canvas.showPage()
    canvas.drawString(40, 750, "Second page: preserve the disagreement.")
    canvas.save()
    canonical, locators = extract_pdf(output.getvalue())
    assert len(locators) == 2
    assert locators[0].page == 1 and locators[1].page == 2
    assert canonical[locators[0].start_char : locators[0].end_char].startswith("First page")
    assert (
        canonical[locators[1].start_char : locators[1].end_char]
        == "Second page: preserve the disagreement."
    )
    assert "Second paragraph" in canonical


def test_workspace_filtered_pgvector_query(tenant: dict[str, Any]) -> None:
    with tenant["engine"].begin() as conn:
        conn.execute(text("CREATE TEMP TABLE spike_vectors (workspace_id text, value vector(3))"))
        conn.execute(
            text("INSERT INTO spike_vectors VALUES (:a, '[1,0,0]'), (:b, '[0,1,0]')"),
            {"a": tenant["workspace"], "b": tenant["other"]},
        )
        result = conn.execute(
            text(
                "SELECT workspace_id FROM spike_vectors WHERE workspace_id=:workspace "
                "ORDER BY value <-> '[0,1,0]' LIMIT 1"
            ),
            {"workspace": tenant["workspace"]},
        ).scalar_one()
        assert result == tenant["workspace"]


def test_provider_fakes_are_deterministic() -> None:
    assert fake_embedding("synthetic") == fake_embedding("synthetic")
    assert fake_embedding("synthetic") != fake_embedding("different")
    assert fake_answer()["status"] == "insufficient_evidence"
