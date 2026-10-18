"""Durable opt-in answer transport; no external provider or generated support claim."""

import hashlib
import json
from collections.abc import Callable
from datetime import timedelta
from typing import Any, Literal, cast

from sqlalchemy import Connection, Engine, func, insert, or_, select, update

from fieldnotes.config import Settings
from fieldnotes.domain.access import DomainError
from fieldnotes.domain.organization import lock_workspace
from fieldnotes.domain.search import (
    RETRIEVER,
    RankedSearch,
    evidence,
    request_identity,
    validate_filters,
)
from fieldnotes.persistence.schema import answer_runs as runs
from fieldnotes.persistence.schema import now, uid
from fieldnotes.providers import answer_process
from fieldnotes.providers import ollama_answers as local
from fieldnotes.providers.answers import (
    PROMPT_VERSION,
    fake_generate,
    prompt,
    size,
    validate_output,
)
from fieldnotes.retrieval.semantic import RETRIEVER as SEMANTIC_RETRIEVER

ACTIVE = ("queued", "running")


def provider_id(config: Settings) -> str | None:
    if config.answer_backend == "fake":
        return "deterministic-fake-v1"
    if config.answer_backend == "ollama":
        return local.profile(config.answer_max_output_tokens, config.answer_timeout_seconds)
    return None


def policy_version(config: Settings) -> str:
    return local.VERSION if config.answer_backend == "ollama" else PROMPT_VERSION


OUTPUT_RESERVE = 6000  # UTF-8 transport bytes, explicitly not provider tokens or money.


def row_for(conn: Connection, workspace: str, actor: str, run_id: str) -> dict[str, Any]:
    row = (
        conn.execute(
            select(runs)
            .where(runs.c.workspace_id == workspace, runs.c.actor_id == actor, runs.c.id == run_id)
            .with_for_update()
        )
        .mappings()
        .first()
    )
    if row is None:
        raise DomainError(404, "not_found")
    return dict(row)


def resolve(conn: Connection, workspace: str, refs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    result = []
    for index, ref in enumerate(refs):
        item = evidence(conn, workspace, ref["target_type"], ref["evidence_id"])
        if any(
            item[key] != ref[key]
            for key in ("target_id", "revision_id", "generation_id", "text_sha256")
        ):
            raise DomainError(404, "not_found")
        result.append({"citation_id": f"E{index + 1}", **item})
    return result


def terminal(
    conn: Connection,
    row: dict[str, Any],
    status: str,
    error: str | None = None,
    *,
    output: dict[str, Any] | None = None,
    used: int | None = None,
    tokens: tuple[int, int] | None = None,
) -> None:
    # Ambiguous running failures/cancellations consume the full reservation. Queued
    # cancellation releases bytes, while every accepted request still counts daily.
    charge = row["used_units"] + (row["reserved_units"] if row["status"] == "running" else 0)
    conn.execute(
        update(runs)
        .where(runs.c.workspace_id == row["workspace_id"], runs.c.id == row["id"])
        .values(
            status=status,
            output=output,
            error_code=error,
            reserved_units=0,
            used_units=charge if used is None else used,
            lease_token=None,
            lease_until=None,
            completed_at=now(),
            **({"input_tokens": tokens[0], "output_tokens": tokens[1]} if tokens else {}),
        )
    )


def redact(conn: Connection, row: dict[str, Any]) -> None:
    terminal(conn, row, "stale", "evidence_unavailable")
    conn.execute(
        update(runs)
        .where(runs.c.workspace_id == row["workspace_id"], runs.c.id == row["id"])
        .values(question="", evidence_refs=[])
    )


def view(conn: Connection, row: dict[str, Any]) -> dict[str, Any]:
    packet = []
    try:
        packet = resolve(conn, row["workspace_id"], row["evidence_refs"])
    except DomainError:
        redact(conn, row)
        row = row_for(conn, row["workspace_id"], row["actor_id"], row["id"])
    return {
        key: row[key]
        for key in [
            "id",
            "question",
            "status",
            "provider",
            "prompt_version",
            "output",
            "error_code",
            "created_at",
            "completed_at",
            "reserved_units",
            "used_units",
            "usage_unit",
            "input_tokens",
            "output_tokens",
            "model_name",
            "model_digest",
            "retrieval",
        ]
    } | {
        "is_fake": row["provider"] == "deterministic-fake-v1",
        "usage_estimated": row["usage_unit"] == "tokens"
        and row["used_units"] > 0
        and row["input_tokens"] is None,
        "support_state": "not_evaluated",
        "evidence": packet,
    }


def usage(conn: Connection, workspace: str, config: Settings) -> dict[str, Any]:
    today = now().replace(hour=0, minute=0, second=0, microsecond=0)
    count = conn.scalar(
        select(func.count())
        .select_from(runs)
        .where(runs.c.workspace_id == workspace, runs.c.created_at >= today)
    )
    amounts = {
        str(unit): int(total)
        for unit, total in conn.execute(
            select(runs.c.usage_unit, func.sum(runs.c.used_units + runs.c.reserved_units))
            .where(runs.c.workspace_id == workspace, runs.c.created_at >= today)
            .group_by(runs.c.usage_unit)
        )
    }
    unit = "tokens" if config.answer_backend == "ollama" else "test_bytes"
    limit = config.answer_daily_tokens if unit == "tokens" else config.answer_daily_units
    active = conn.scalar(
        select(func.count())
        .select_from(runs)
        .where(runs.c.workspace_id == workspace, runs.c.status.in_(ACTIVE))
    )
    return {
        "backend": config.answer_backend,
        "provider_id": provider_id(config),
        "daily_requests": count,
        "daily_request_limit": config.answer_daily_requests,
        "daily_units": amounts.get(unit, 0),
        "daily_unit_limit": limit,
        "daily_tokens": amounts.get("tokens", 0),
        "daily_test_bytes": amounts.get("test_bytes", 0),
        "model_name": local.MODEL if config.answer_backend == "ollama" else None,
        "active_runs": active,
        "unit": unit,
    }


def scope_filters(scope: dict[str, Any]) -> dict[str, Any]:
    return {
        "types": ["source"] if scope["kind"] == "sources" else ["source", "note"],
        "source_ids": scope["source_ids"],
        "collection_ids": [],
        "tag_ids": [],
    }


def payload_identity(
    question: str,
    handles: list[dict[str, str]],
    consent: bool,
    expected_provider: str | None,
    scope: dict[str, Any] | None,
) -> str:
    values: list[Any] = [question, handles, consent]
    if expected_provider is not None:
        values.append(expected_provider)
    if scope is not None:
        values.append(scope)
    return hashlib.sha256(json.dumps(values, sort_keys=True).encode()).hexdigest()


def replay(
    conn: Connection,
    actor: str,
    workspace: str,
    question: str,
    handles: list[dict[str, str]],
    consent: bool,
    key: str | None,
    expected_provider: str | None,
    scope: dict[str, Any] | None,
) -> dict[str, Any] | None:
    lock_workspace(conn, actor, workspace)
    if not key or not key.strip():
        raise DomainError(400, "idempotency_key_required")
    identity = payload_identity(question, handles, consent, expected_provider, scope)
    old = (
        conn.execute(
            select(runs).where(
                runs.c.workspace_id == workspace, runs.c.actor_id == actor, runs.c.key == key
            )
        )
        .mappings()
        .first()
    )
    if old:
        if old["payload_hash"] != identity:
            raise DomainError(409, "idempotency_conflict")
        return view(conn, dict(old))
    return None


def admit_provider(consent: bool, config: Settings, expected_provider: str | None) -> None:
    if not consent:
        raise DomainError(422, "answer_opt_in_required")
    if provider_id(config) is None:
        raise DomainError(409, "answer_provider_disabled")
    if (
        config.answer_backend == "ollama" or expected_provider is not None
    ) and expected_provider != provider_id(config):
        raise DomainError(409, "answer_provider_changed")


def create(
    conn: Connection,
    actor: str,
    workspace: str,
    question: str,
    handles: list[dict[str, str]],
    consent: bool,
    key: str | None,
    config: Settings,
    expected_provider: str | None = None,
    scope: dict[str, Any] | None = None,
    ranked: RankedSearch | None = None,
) -> dict[str, Any]:
    old = replay(conn, actor, workspace, question, handles, consent, key, expected_provider, scope)
    if old is not None:
        return old
    admit_provider(consent, config, expected_provider)
    identity = payload_identity(question, handles, consent, expected_provider, scope)
    retrieval = None
    if scope is not None:
        filters = scope_filters(scope)
        validate_filters(conn, workspace, filters)
        if (
            ranked is None
            or ranked.workspace != workspace
            or ranked.actor != actor
            or ranked.fingerprint != request_identity(question, filters, 50, "hybrid")[1]
        ):
            raise DomainError(409, "answer_retrieval_changed")
        handles = [
            {"target_type": entry["target_type"], "evidence_id": entry["id"]}
            for entry in ranked.entries[:50]
        ]
        retrieval = {
            **scope,
            "requested_mode": "hybrid",
            "effective_mode": ranked.effective_mode,
            "degraded_reason": ranked.degraded_reason,
            "embedding_profile_id": ranked.profile,
            "retriever_version": RETRIEVER
            if ranked.effective_mode == "keyword"
            else SEMANTIC_RETRIEVER,
            "candidate_count": len(handles),
            "limited": ranked.truncated or len(ranked.entries) > 50,
        }
    if len({(r["target_type"], r["evidence_id"]) for r in handles}) != len(handles):
        raise DomainError(422, "duplicate_evidence")
    refs: list[dict[str, Any]] = []
    packet: list[dict[str, Any]] = []
    for handle in handles:
        if handle["target_type"] not in {"source", "note"}:
            raise DomainError(422, "invalid_evidence_type")
        kind = cast(Literal["source", "note"], handle["target_type"])
        item = evidence(conn, workspace, kind, handle["evidence_id"], active_only=True)
        if scope is not None:
            if scope["kind"] == "sources" and item["target_id"] not in scope["source_ids"]:
                raise DomainError(404, "not_found")
            trial = [
                {"citation_id": f"E{index + 1}", **entry}
                for index, entry in enumerate([*packet, item])
            ]
            too_large = sum(len(entry["text"]) for entry in trial) > 12_000
            if config.answer_backend == "ollama":
                too_large |= (
                    local.input_bound(prompt(question, trial)) + config.answer_max_output_tokens
                    > local.CONTEXT
                )
            if len(packet) >= 8 or too_large:
                assert retrieval is not None
                retrieval["limited"] = True
                continue
        refs.append(
            {
                key: item[key]
                for key in [
                    "target_type",
                    "evidence_id",
                    "target_id",
                    "revision_id",
                    "generation_id",
                    "text_sha256",
                ]
            }
        )
        packet.append({"citation_id": f"E{len(packet) + 1}", **item})
    if sum(len(item["text"]) for item in packet) > 12_000:
        raise DomainError(422, "answer_context_too_large")
    if config.answer_backend == "ollama":
        reservation = local.input_bound(prompt(question, packet)) + config.answer_max_output_tokens
        if reservation > local.CONTEXT:
            raise DomainError(422, "answer_model_context_too_large")
    else:
        reservation = size(prompt(question, packet)) + OUTPUT_RESERVE
    if handles and not packet:
        raise DomainError(422, "answer_model_context_too_large")
    if not packet:
        reservation = 0
    current = usage(conn, workspace, config)
    if current["active_runs"]:
        raise DomainError(409, "answer_already_active")
    if (
        current["daily_requests"] >= config.answer_daily_requests
        or current["daily_units"] + reservation > current["daily_unit_limit"]
    ):
        raise DomainError(429, "answer_budget_exhausted")
    run_id = uid()
    conn.execute(
        insert(runs).values(
            workspace_id=workspace,
            id=run_id,
            actor_id=actor,
            key=key,
            payload_hash=identity,
            question=question,
            evidence_refs=refs,
            retrieval=retrieval,
            status="queued" if packet else "insufficient_evidence",
            completed_at=None if packet else now(),
            output=None
            if packet
            else {
                "status": "insufficient_evidence",
                "claims": [],
                "limitations": [
                    "No matching indexed evidence was retrieved in the requested scope. "
                    "This bounded search does not establish that the workspace contains no answer."
                ],
            },
            provider=provider_id(config),
            model_name=local.MODEL if config.answer_backend == "ollama" else None,
            model_digest=local.MODEL_DIGEST if config.answer_backend == "ollama" else None,
            usage_unit=current["unit"],
            prompt_version=policy_version(config),
            reserved_units=reservation,
            created_at=now(),
        )
    )
    return view(conn, row_for(conn, workspace, actor, run_id))


def read(conn: Connection, actor: str, workspace: str, run_id: str) -> dict[str, Any]:
    lock_workspace(conn, actor, workspace)
    return view(conn, row_for(conn, workspace, actor, run_id))


def cancel(conn: Connection, actor: str, workspace: str, run_id: str) -> dict[str, Any]:
    lock_workspace(conn, actor, workspace)
    row = row_for(conn, workspace, actor, run_id)
    if row["status"] in ACTIVE:
        terminal(conn, row, "cancelled")
    return view(conn, row_for(conn, workspace, actor, run_id))


def process_one(
    engine: Engine,
    config: Settings,
    generate: Callable[[dict[str, Any]], Any] | None = None,
    workspace: str | None = None,
) -> bool:
    # Candidate discovery holds no lock. Claim and publication follow the same
    # member -> workspace -> run lock order as cancellation/deletion/revocation.
    with engine.connect() as conn:
        query = (
            select(runs.c.workspace_id, runs.c.actor_id, runs.c.id)
            .where(
                or_(
                    runs.c.status == "queued",
                    (runs.c.status == "running") & (runs.c.lease_until <= now()),
                )
            )
            .order_by(runs.c.created_at)
            .limit(1)
        )
        if workspace is not None:
            query = query.where(runs.c.workspace_id == workspace)
        candidate = conn.execute(query).first()
    if candidate is None:
        return False
    space, actor, run_id = candidate
    with engine.begin() as conn:
        try:
            lock_workspace(conn, actor, space)
        except DomainError:
            return False  # Revocation trigger clears the run atomically.
        row = row_for(conn, space, actor, run_id)
        if row["status"] not in ACTIVE:
            return True
        if row["status"] == "running":
            if row["lease_until"] > now():
                return False
            terminal(conn, row, "failed", "answer_lease_expired")
            return True  # Never blindly retry possibly consumed provider work.
        if provider_id(config) is None:
            terminal(conn, row, "failed", "answer_provider_disabled")
            return True
        if row["prompt_version"] != policy_version(config) or row["provider"] != provider_id(
            config
        ):
            terminal(conn, row, "failed", "answer_configuration_changed")
            return True
        try:
            packet = prompt(row["question"], resolve(conn, space, row["evidence_refs"]))
        except DomainError:
            redact(conn, row)
            return True
        token = uid()
        conn.execute(
            update(runs)
            .where(runs.c.workspace_id == space, runs.c.id == run_id)
            .values(status="running", lease_token=token, lease_until=now() + timedelta(seconds=120))
        )
    # No transaction, workspace lock or database authority is held by the provider.
    output, error = None, None
    measured = None
    tokens = None

    def active() -> bool:
        with engine.connect() as conn:
            return bool(
                conn.scalar(
                    select(runs.c.id).where(
                        runs.c.workspace_id == space,
                        runs.c.id == run_id,
                        runs.c.status == "running",
                        runs.c.lease_token == token,
                        runs.c.lease_until > now(),
                    )
                )
            )

    try:
        if row["usage_unit"] == "tokens":
            result = answer_process.generate(packet, config, active)
            incoming, outgoing = result["input_tokens"], result["output_tokens"]
            if (
                type(incoming) is not int
                or type(outgoing) is not int
                or not 0 < incoming <= local.input_bound(packet)
                or not 0 < outgoing <= config.answer_max_output_tokens
            ):
                raise ValueError("Invalid token usage")
            tokens = (incoming, outgoing)
            measured = incoming + outgoing
            output = validate_output(result["output"], packet)
        else:
            output = validate_output((generate or fake_generate)(packet), packet)
            measured = size(packet) + size(output)
        if measured > row["reserved_units"]:
            raise ValueError("Answer exceeded reservation")
    except answer_process.GenerationCancelled:
        error = "answer_cancelled"
    except Exception:
        error = "answer_output_invalid_or_unavailable"  # Never log provider/private output.
    with engine.begin() as conn:
        try:
            lock_workspace(conn, actor, space)
        except DomainError:
            return True
        final = row_for(conn, space, actor, run_id)
        if final["status"] != "running" or final["lease_token"] != token:
            return True
        if final["lease_until"] <= now():
            terminal(conn, final, "failed", "answer_lease_expired")
            return True
        try:
            resolve(conn, space, final["evidence_refs"])
        except DomainError:
            redact(conn, final)
            return True
        if error or output is None:
            terminal(conn, final, "failed", error, used=measured, tokens=tokens)
        else:
            terminal(conn, final, output["status"], output=output, used=measured, tokens=tokens)
    return True
