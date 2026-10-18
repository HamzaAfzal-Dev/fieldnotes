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
from fieldnotes.domain.search import evidence
from fieldnotes.persistence.schema import answer_runs as runs
from fieldnotes.persistence.schema import now, uid
from fieldnotes.providers.answers import (
    PROMPT_VERSION,
    fake_generate,
    prompt,
    size,
    validate_output,
)

ACTIVE = ("queued", "running")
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
        ]
    } | {
        "is_fake": True,
        "evidence": packet,
    }


def usage(conn: Connection, workspace: str, config: Settings) -> dict[str, Any]:
    today = now().replace(hour=0, minute=0, second=0, microsecond=0)
    count, units = conn.execute(
        select(
            func.count(), func.coalesce(func.sum(runs.c.used_units + runs.c.reserved_units), 0)
        ).where(runs.c.workspace_id == workspace, runs.c.created_at >= today)
    ).one()
    active = conn.scalar(
        select(func.count())
        .select_from(runs)
        .where(runs.c.workspace_id == workspace, runs.c.status.in_(ACTIVE))
    )
    return {
        "backend": config.answer_backend,
        "daily_requests": count,
        "daily_request_limit": config.answer_daily_requests,
        "daily_units": units,
        "daily_unit_limit": config.answer_daily_units,
        "active_runs": active,
        "unit": "UTF-8 test transport bytes; not model tokens or money",
    }


def create(
    conn: Connection,
    actor: str,
    workspace: str,
    question: str,
    handles: list[dict[str, str]],
    consent: bool,
    key: str | None,
    config: Settings,
) -> dict[str, Any]:
    lock_workspace(conn, actor, workspace)
    if not key or not key.strip():
        raise DomainError(400, "idempotency_key_required")
    identity = hashlib.sha256(
        json.dumps([question, handles, consent], sort_keys=True).encode()
    ).hexdigest()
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
    if not consent:
        raise DomainError(422, "answer_opt_in_required")
    if config.answer_backend != "fake":
        raise DomainError(409, "answer_provider_disabled")
    if len({(r["target_type"], r["evidence_id"]) for r in handles}) != len(handles):
        raise DomainError(422, "duplicate_evidence")
    refs, packet = [], []
    for index, handle in enumerate(handles):
        if handle["target_type"] not in {"source", "note"}:
            raise DomainError(422, "invalid_evidence_type")
        kind = cast(Literal["source", "note"], handle["target_type"])
        item = evidence(conn, workspace, kind, handle["evidence_id"], active_only=True)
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
        packet.append({"citation_id": f"E{index + 1}", **item})
    if sum(len(item["text"]) for item in packet) > 12_000:
        raise DomainError(422, "answer_context_too_large")
    reservation = size(prompt(question, packet)) + OUTPUT_RESERVE
    current = usage(conn, workspace, config)
    if current["active_runs"]:
        raise DomainError(409, "answer_already_active")
    if (
        current["daily_requests"] >= config.answer_daily_requests
        or current["daily_units"] + reservation > config.answer_daily_units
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
            status="queued",
            provider="deterministic-fake-v1",
            prompt_version=PROMPT_VERSION,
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
    generate: Callable[[dict[str, Any]], Any] = fake_generate,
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
        if row["prompt_version"] != PROMPT_VERSION or row["provider"] != "deterministic-fake-v1":
            terminal(conn, row, "failed", "answer_configuration_changed")
            return True
        if config.answer_backend != "fake":
            terminal(conn, row, "failed", "answer_provider_disabled")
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
    try:
        output = validate_output(generate(packet), packet)
        if size(packet) + size(output) > row["reserved_units"]:
            raise ValueError("Answer exceeded reservation")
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
            terminal(conn, final, "failed", error)
        else:
            terminal(conn, final, output["status"], output=output, used=size(packet) + size(output))
    return True
