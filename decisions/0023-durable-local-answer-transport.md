# ADR 0023 — Durable local answer transport before real generation

Status: accepted for the first M4 vertical slice, 2026-10-18.

## Decision

Build an end-to-end answer-run workflow over explicitly selected immutable search passages, using existing FastAPI/Pydantic/SQLAlchemy/PostgreSQL and the shared worker. Do not add an orchestration framework, external service or generation dependency. Use polling and final validated output. This delivers a durable test workflow, not completed FN-09 or M4 acceptance.

`FIELDNOTES_ANSWER_BACKEND=off` is the default. `fake` is available only in local/test environments, requires an explicit per-run consent, is labeled in the UI and always returns `insufficient_evidence` without claims. It cannot judge support or simulate a research answer. The built synthetic-only local deployment explicitly enables it for API and worker; production rejects it. No external model or retention policy is selected and no content leaves the machine.

## Evidence, privacy and lifecycle

The browser sends a question and 1–8 typed evidence handles, never trusted text, titles, quotations, chunk ranges or URLs. Admission authorizes the actor/workspace and resolves each current handle on the server. Duplicate or inaccessible handles fail without broadening scope. Store bounded reference metadata (typed chunk, parent, revision/generation and text digest), question, versioned prompt/provider identity and run state. Exact evidence bodies are resolved from immutable existing storage at processing/read time rather than copied into a queue or run snapshot. Context is limited to 12,000 Unicode characters and the question to 4,000.

Runs are private to their requesting actor within the workspace. All reads, history, creation and cancellation check live membership; a run ID cannot authorize access. Worker claim/publication use the same membership → workspace → run lock order as mutations. The provider receives a small, tool-free packet outside a transaction and has no database connection, credentials or fetching capability. It treats source text as untrusted data.

Migration `0013` invalidates affected runs in the same transaction as source/note deletion or requesting-member revocation. It clears question, output, reference metadata and the lease, preserving content-free lifecycle/replay/usage metadata. Reinstatement and late provider completion cannot resurrect output. Stored/live readers resolve every reference again. Edits/replacement after admission keep the actual pinned version, labeled as earlier evidence; they do not substitute newer writing.

## Admission, usage and delivery

One active run per workspace is enforced both by workspace locking and a partial unique index. Default daily limits are twenty accepted requests and 200,000 test transport units; settings bound both. A unit here is a UTF-8 JSON transport byte, **not a model token, monetary estimate or paid-provider quota guarantee**. Reserve the serialized input plus 6,000 output bytes before queueing. On successful fake completion, charge actual serialized input/output and release the unused reservation. Accepted requests continue to count after cancellation. Queued cancellation releases bytes; running cancellation, failure, invalidation or lease expiry conservatively charge the full reservation. Daily admission is attributed to the request's UTC creation day; the active-run limit spans days.

An actor/workspace/key uniqueness constraint and payload fingerprint make uncertain-response retries return the same run without a second reservation. Keys survive terminal states and deletion invalidation; changed payloads conflict. Terminal cancellation returns the actual stored terminal state. The browser retains an uncertain request/key in memory for exact retry, locks its inputs until reconciliation, and never stores questions in URLs or browser storage.

Workers claim queued runs with a fresh token and 120-second lease. Concurrent workers skip unexpired running work. Expired running work fails without automatic provider retry; a crash could have consumed upstream work. Publication checks current membership, lease/token/status, evidence availability and output bounds. Cancellation/deletion/revocation wins over late delivery. The deterministic provider is immediate and local; real provider deadlines, billing reconciliation, provider consent/retention and bounded repair require a separate adapter/task before enabling live generation.

## Output and next work

Pydantic validates output status/claims/limitations, allowed citation IDs, exact quotation membership and byte bounds. Invalid output fails closed without retaining invalid prose. No repair or fallback prose is published in this slice. All rendered output is plain escaped text; links are constructed by server evidence resolution, not model output.

Referential integrity and exact quotations do not establish semantic support. A regression witness deliberately shows a false claim can pass valid-ID checks. The exposed fake always abstains. M4 still needs a chosen real adapter/model, actual token/cost accounting and deadlines, scoped retrieval beyond manually selected evidence, claim-support/disagreement/negative-case evaluation, provider failure/repair evaluation, and final FN-09 acceptance. Do not count deterministic abstention as measured answer quality.
