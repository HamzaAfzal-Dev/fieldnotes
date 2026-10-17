# ADR 0020 — Bounded query inference admission

Status: accepted for local development, 2026-10-18.

## Context

The real-model HTTP/background-indexing probe in [the evaluation guide](../evals/README.md#real-inference-over-http-with-background-indexing) repeatedly returned keyword fallback for three of nine hybrid requests: three readers arrived together at two nonblocking inference slots. Reading and durable note saves passed their integrity checks. Increasing subprocess concurrency would increase model memory and CPU use; repeated model loading also remains a latency cost.

## Decision

Use Python's existing bounded semaphores to admit at most six outstanding local-model query calls per application process, shared across adapter instances and workspaces. At most two inference subprocesses can execute. A query may wait up to 1.5 seconds for a slot. The original 15-second query subprocess budget now includes elapsed admission/queue time; the subprocess receives only the remaining time. Expired deadlines never start inference. A full admission gate, queue expiry, unavailable model or subprocess failure retains the existing content-free `embedding_unavailable` keyword fallback.

Six admitted queries permit two executing plus up to four waiting when the process handles queries only. If document batches also occupy slots in that process, all six admitted queries can be waiting. Worker document batches retain nonblocking admission and the 60-second subprocess deadline, preserving the 90-second lease budget. API and worker processes have independent caps. This does not establish deployment-wide CPU/memory limits or per-workspace fairness, and does not promise FIFO ordering.

The first measured one-second queue candidate still fell back on one of nine hybrid requests; successful hybrid p95 was 1519.59 ms. A 1.5-second bounded wait accommodates that observed slot-release delay while preserving the total deadline and resource limits. Timing measurements remain diagnostics; the proposed 1500 ms latency target is independent of retaining semantic mode.

Authorization and filter validation finish before waiting, with no database transaction or workspace lock held. Retrieval/publication recheck access, sessions, filters, current evidence and deletion after inference as before. Queued input stays only in bounded request memory; no cache, private-text log or durable query queue is introduced. Deterministic test vectors bypass model admission as before; separate adapter tests exercise the real admission path without downloading a model.

This changes scheduling only. Model assets, tokenization, embeddings/profile identity, retrieval ranking, result/cursor formats and persisted indexes remain compatible. No re-embedding, new service or dependency is needed.

## Validation and remaining work

Event-synchronized tests cover a third waiting query succeeding with a peak of two executing calls, the six-query bound, nonblocking document admission, queue expiry, timeout/crash/malformed-output recovery, and the shared total deadline. Real PostgreSQL/API tests show that saves and access revocation proceed while inference waits, stale note evidence is excluded, revocation prevents snapshot publication, and queue expiry still yields useful labeled keyword results.

The opt-in real-model HTTP probe measures simultaneous hybrid requests, background publication, evidence/scope/revision integrity and timing separately. Its follow-up is recorded in [the evaluation guide](../evals/README.md). Representative scale/arrival rates, true cold-machine/resident-model behavior, hosted capacity and a second actual model/profile cutover remain open M3 work. Evaluate model startup amortization if measured latency remains above target; do not increase process caps solely to make the small diagnostic pass.
