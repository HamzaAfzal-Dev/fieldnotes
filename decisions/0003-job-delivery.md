# ADR 0003 — Durable jobs with at-least-once delivery

Status: **Accepted for M2 on 2026-10-16; leased UTF-8 processing implemented in ADR 0009**

## Context

Ingestion and model calls outlive browser requests. Processes can stop between storage, provider calls, and publication. Retried work must not create inconsistent visible indexes or uncontrolled duplicate costs.

## Decision

Use a transactional PostgreSQL job table with leases, heartbeats, bounded retries, deterministic output identity, and guarded publication. Expensive work runs outside DB transactions. Every job targets an immutable revision and pipeline/profile version. Lost leases cannot publish.

A maintained queue library is a valid substitute if its guarantees are documented and tested. A separate broker requires a transactional outbox or equivalent committed-work handoff. Do not implement both a custom lease system and a queue library without a specific need.

## Alternatives

In-process background tasks are easier but do not establish the required durable lifecycle. A broker adds operational components that are unnecessary for the initial scale unless scheduling/concurrency needs justify it. Exactly-once external provider execution cannot be assumed.

## Consequences

Need lease-expiry recovery, cancellation checks, orphan cleanup, and usage reconciliation. Duplicate external calls can still occur after uncertain failures; the budget and retry policy must allow for this.

## Acceptance and revisit

Accept the chosen transport during M0. Test worker crash, expired lease completion, duplicate delivery, and deletion during processing. Revisit for measured throughput/scheduling needs. Option E replaces this with a local durable job implementation while retaining equivalent publication invariants.

The current bounded text/cleanup implementation and its locking, lease and retry limits are recorded in [ADR 0009](0009-text-capture-and-reader.md). PDF, index and model jobs remain future pipelines.
