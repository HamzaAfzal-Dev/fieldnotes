# ADR 0026 — Bounded answer repair and explicit recovery

Status: Accepted for experimental local M4 use.

## Decision

Answer admission accepts strict `allow_repair`, default false. When selected, reserve both a first call and one possible repair before queueing. Each call must fit the model context and output cap. Scoped passage selection also accounts for repair-prompt overhead. The worker rejects changed prompt metadata that would exceed the accepted reservation before invoking the provider.

Only a completed, bounded response with verified usage that fails schema, citation-ID or exact-quotation validation can trigger repair. Add one fixed, versioned instruction to the same question and exact in-memory evidence packet. Never include rejected prose, exception details, new retrieval, tools or URLs. Rejected output is not stored or logged. A structurally valid but unsupported claim does not trigger repair: these checks do not establish semantic support. Valid insufficient-evidence output is terminal and is not repaired.

The repair shares the original wall deadline and 120-second lease; it does not receive another full timeout. Reauthorize membership, resolve pinned evidence and check status/token/lease before reserving the second attempt in durable state. There is no third call. Outages, timeouts, truncation, identity/usage errors and expired leases do not trigger automatic retry. Restarted ambiguous running work fails without resuming generation. The inference subprocess still closes/reaps on deadline and authoritative invalidation.

Track attempts, fixed repair reason, measured aggregate input/output counts and an internal unused repair reservation. Release the unused repair allocation when the first call succeeds or terminates. Unknown first-call usage conservatively charges only its possible call, not an unattempted repair. After a known first response, persist its counts and charge before entering repair; ambiguous repair usage adds only the second-call upper bound. Cancellation, evidence/source deletion and membership revocation apply the same accounting atomically in PostgreSQL. The UI labels partial/unknown usage as estimated; historical runs have zero recorded attempts because earlier code did not record them.

A failed or cancelled original run offers one explicit recovery. `POST answers/{id}/retry` requires fresh consent, the displayed provider identity, its own idempotency key and a new budget reservation. It creates a new actor-owned run from the original question and pinned evidence, without searching again or moving citations to current revisions. Keep the original usage charge. Recovery cannot chain another recovery; a second recovery under a different key conflicts. Terminal/stale exact retries reopen the accepted recovery without another charge. Missing access, deleted evidence and stale/active/successful/insufficient-evidence parents cannot create recovery. A new explicit question remains available separately.

Migration 0016 adds nullable recovery lineage with a workspace-scoped self-FK and actor-scoped uniqueness, repair opt-in/attempt constraints and unused repair accounting. Existing invalidation functions retain content erasure and late-publication fences. Real provider identity now binds the repair policy, so changed code requires refreshed consent and old queued identities fail safely. Installed model assets and the initial raw prompt remain compatible; no model download or dependency change is required.

## Alternatives and limits

Do not silently retry uncertain network work or repair until something passes. Do not feed rejected model instructions into a second prompt. A separate orchestration framework adds no required capability here; reuse the durable worker, HTTPX, Pydantic and PostgreSQL locks/leases.

Browser checks use deterministic controlled invalid responses. The opt-in real probe makes two actual local inference calls, deliberately corrupts the first completed response's citation, and checks the worker's repair, counts, evidence pin and deletion erasure. It does not measure naturally occurring failure frequency or semantic grounding. Claim-support/disagreement/negative-case evaluation and final M4 acceptance remain open. Revisit retry/repair policy only with measured quality, latency and usage evidence.
