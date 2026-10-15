# System architecture

## Hosted reference design

Use a modular application and a durable worker backed by PostgreSQL and private object storage. Separate processes are needed for reliable background work; separate business microservices are not an MVP requirement.

```mermaid
flowchart LR
  U[Browser] --> W[Web application or BFF]
  W --> A[Application services]
  A --> P[(PostgreSQL)]
  A --> O[(Private object storage)]
  J[Worker] --> P
  J --> O
  J --> E[Embedding and generation adapters]
  J --> X[Sandboxed extraction]
  J -. Optional URL import .-> F[Restricted fetch service]
```

For A/C/D, the application services usually live inside the main server application. For B, FastAPI owns these services and the worker imports the same Python domain layer. Source code can remain in one repository for all hosted options.

## Domain modules

| Module              | Owns                                                        | Must not do                                                         |
| ------------------- | ----------------------------------------------------------- | ------------------------------------------------------------------- |
| Identity/workspaces | Authentication mapping, sessions, memberships               | Trust workspace IDs from request bodies without authorization       |
| Library             | Source identity, revisions, tags, collections               | Publish partially built indexes                                     |
| Notes               | Authored bodies and revision history                        | Silently accept conflicting revisions                               |
| Ingestion           | Durable stage transitions, extraction, chunks               | Run unbounded parsing in an HTTP request                            |
| Retrieval           | Authorized keyword/vector candidates and evidence selection | Retrieve globally then filter private content in application memory |
| Research            | Answer-run snapshots, validation, citations                 | Grant retrieved text executable authority                           |
| Connections         | User links and accepted suggestions                         | Treat an unaccepted model suggestion as a user assertion            |
| Lifecycle           | Export, deletion, cleanup, retention                        | Recreate deleted content on retry                                   |
| Usage               | Token/cost reservations, quotas, provider traces            | Log private prompts as ordinary telemetry                           |

Use interfaces at external boundaries: BlobStore, TextExtractor, EmbeddingProvider, GenerationProvider, JobRepository, and RetrievalRepository. Avoid abstractions for every function. Keep domain IDs, error codes, revision rules, and evidence locators independent of web framework objects.

## Authentication boundaries for option B

Choose one of two patterns and document it:

1. **Shared session authority:** a trusted reverse proxy routes browser `/api` requests to FastAPI under the same origin. FastAPI validates the session against the authoritative identity store and checks membership. SvelteKit uses the same identity authority for server rendering.
2. **BFF exchange:** the browser authenticates with SvelteKit. The BFF sends an audience-bound, short-lived signed credential to FastAPI containing the user principal and request context. FastAPI verifies it and loads current authorization; it does not accept arbitrary forwarded identity headers.

In both patterns, the browser cannot connect directly with internal service credentials. Avoid long-lived bearer tokens in localStorage. Session revocation and membership checks apply to jobs and evidence downloads too. Choose an established authentication implementation; do not invent password hashing or a token protocol.

## Durable work and leases

Proposed MVP job transport is a PostgreSQL job table with transactional enqueue. The request transaction writes the source revision and job together. Workers claim eligible jobs with an atomic update using row locks and `SKIP LOCKED`, set an expiry/lease token, commit, and perform expensive work outside that transaction.

The worker heartbeats. Completion succeeds only if the lease token still belongs to the worker, the source is not deleted, and the target revision remains current. A worker that loses its lease may finish external work but cannot publish it. Sweep expired leases into retryable state with bounded attempts.

Delivery is at least once. A unique idempotency key for `(workspace, operation, source revision, pipeline version, embedding profile)` makes repeated delivery safe. External calls can still be duplicated after a crash; deterministic output IDs and provider idempotency, where supported, limit the cost. Never promise exactly-once provider billing.

If choosing a queue library, replace this transport detail with its equivalent guarantees. If jobs are published through Redis or another broker, use a transactional outbox to avoid the database-committed/broker-unpublished gap. A PostgreSQL outbox is not needed merely to send work already stored in the same job table.

## Publication and consistency

A source has a stable identity, immutable user/source revisions, immutable extraction/index generations, and an active published-generation pointer. A new generation is built in isolation. In a short transaction, verify all guards and move the active pointer. Search queries join through that pointer, so partial generations are invisible.

During reprocessing, the previous active generation remains searchable unless the source has been deleted. The UI distinguishes “Updating” from “Unavailable.” First-time ingestion has no active generation and cannot appear as fully searchable. Citation references remain pinned to the generation originally used.

Personal note saves are synchronous durable writes with optimistic concurrency. Derived embeddings can lag. Show the indexed revision if stale, and expose keyword/body behavior deliberately: either search only the published note revision in both branches, or implement a separate current-note keyword overlay with a visible stale-semantic state. MVP chooses the simpler consistent published revision; the editor always shows the current saved body.

## Authorization and tenancy

A workspace is an isolation boundary even when initially owned by one user. Every entity, index candidate, job, artifact, citation, and export is scoped to a workspace. Composite references prevent cross-workspace linkage. Application authorization is mandatory; PostgreSQL row security can provide defense in depth.

Row-security policies have privileged-role and ownership caveats. Use a non-owner application role, transaction-local authorization context compatible with connection pooling, explicit policy tests, and a separate migration role. Do not infer isolation merely because RLS was enabled. [PostgreSQL row security](https://www.postgresql.org/docs/current/ddl-rowsecurity.html).

## Caching

Do not use shared public caches for private source pages, search, research answers, or signed download endpoints. Server caches must include workspace, user authorization scope, filters, current generation IDs, and relevant model/profile versions. A membership change or deletion must invalidate or fail closed against cached content.

Start without answer caching. Embed each immutable chunk/profile once using a workspace-scoped cache. Cross-workspace deduplication can become a side channel and creates deletion ambiguity; defer it.

## Failure isolation and graceful degradation

- Generation unavailable: reading, editing, organization, and search continue.
- Embedding unavailable: new sources can become readable, with explicit lexical-only/search-pending status; preserve the previous published hybrid generation during reindexing.
- Parser failure: retain the accepted source record with a reason and retry path; never publish empty text as success.
- Object storage unavailable: fail new uploads clearly; do not acknowledge an upload that was never persisted.
- Database unavailable: stop accepting writes; local drafts are recovery copies, not successful saves.

## Local-first adaptation

For E, replace server services with bounded native commands, PostgreSQL with SQLite metadata/search plus the selected vector index, and object storage with an application directory. Persist jobs locally, atomically publish index manifests, and retain profile IDs and immutable citations. Keep provider calls opt-in. No remote sync or shared-workspace guarantees are implied.

## Growth triggers

Add dedicated search infrastructure only after representative corpus measurements show PostgreSQL cannot meet recall or latency needs. Add a broker for demonstrated job scheduling/concurrency requirements. Add collaboration only after an authorization model, invitation lifecycle, conflict strategy, and expanded leakage tests exist. Add separate services when isolation, scaling, or ownership demands them, not as an initial diagram preference.
