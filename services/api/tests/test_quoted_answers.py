"""Quote-style publication remains behind actual PostgreSQL admission and lifecycle fences."""

from typing import Any

import pytest
from sqlalchemy import update

from fieldnotes.domain import answers
from fieldnotes.domain.access import DomainError
from fieldnotes.persistence.schema import answer_runs
from fieldnotes.providers import answer_models as models
from fieldnotes.providers import answer_process
from fieldnotes.providers import qwen35_answers as quoted
from tests.test_answer_models import enable
from tests.test_answers import get, setup, start
from tests.test_sources import base

BASELINE = "local-choice-6b7f390751578565ff4cc74110e17db43fdf57fb"


def test_quote_upgrade_requires_fresh_consent_and_preserves_historical_rendering(
    tenant: Any, monkeypatch: Any
) -> None:
    t = tenant
    _, handle = setup(t)
    selected = enable(t)[0]
    assert selected["answer_style"] == "evidence_quotes"
    assert selected["prompt_version"] == quoted.VERSION and selected["provider_id"] != BASELINE
    assert start(t, handle, provider_id=BASELINE).status_code == 409
    run = start(t, handle, provider_id=selected["provider_id"]).json()
    assert run["answer_style"] == "evidence_quotes"
    with t["admin"].begin() as conn:
        conn.execute(
            update(answer_runs)
            .where(answer_runs.c.id == run["id"])
            .values(provider=BASELINE, prompt_version="local-model-choice-v1")
        )
    assert get(t, run["id"])["answer_style"] == "generated"
    monkeypatch.setattr(
        answer_process, "generate", lambda *a, **kw: pytest.fail("No old-profile generation")
    )
    assert answers.process_one(t["engine"], t["settings"], workspace=t["workspace"])
    assert get(t, run["id"])["error_code"] == "answer_configuration_changed"
    eight = t["settings"].model_copy(update={"answer_model": "qwen3:8b"})
    assert models.identity(eight) == "local-choice-92405ae46345db4a21894b6780921655a73e8744"
    assert models.version(eight) == "local-model-choice-v1"


@pytest.mark.parametrize("repair", [False, True])
def test_only_exact_pinned_quotes_can_publish_even_with_valid_citation_ids(
    tenant: Any, monkeypatch: Any, repair: bool
) -> None:
    t = tenant
    _, handle = setup(t)
    choice = enable(t)[0]
    run = start(t, handle, provider_id=choice["provider_id"], allow_repair=repair).json()
    calls = []

    def generate(packet: Any, config: Any, active: Any, **kwargs: Any) -> Any:
        assert active()
        calls.append(packet)
        output = quoted.quotations({"evidence_ids": ["E1"]}, packet)
        if len(calls) == 1:
            output["claims"][0]["text"] = "Unsupported interpretation with a valid citation."
        return {"output": output, "input_tokens": 120, "output_tokens": 30}

    monkeypatch.setattr(answer_process, "generate", generate)
    assert answers.process_one(t["engine"], t["settings"], workspace=t["workspace"])
    final = get(t, run["id"])
    assert len(calls) == (2 if repair else 1)
    assert final["used_units"] == 150 * len(calls) and not final["usage_estimated"]
    assert final["status"] == ("complete" if repair else "failed")
    if repair:
        assert calls[1]["repair"] == "output_validation_failed"
        assert final["output"]["claims"][0]["text"] == final["evidence"][0]["text"]
        assert final["output"]["claims"][0]["exact_quote"] == final["evidence"][0]["text"]
    else:
        assert final["output"] is None
    assert t["client"].get(base(t) + "/answers/" + run["id"]).status_code == 200


def test_quotation_bounds_fail_before_admission_and_before_any_model_call() -> None:
    from tests.test_qwen35_prompt import config, packet

    value = packet()
    value["evidence"][0]["text"] = "x" * (quoted.PASSAGE_CHARS + 1)
    with pytest.raises(DomainError) as exc:
        answers.call_reservation(value, config())
    assert exc.value.code == "answer_model_context_too_large"
