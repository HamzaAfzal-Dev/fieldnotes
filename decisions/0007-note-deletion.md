# ADR 0007 — Note tombstones and durable content cleanup

- Status: accepted, implemented locally
- Date: 2026-10-16

## Context

M1 needs usable note deletion without weakening immutable revision permissions or allowing a delayed save, organization assignment, connection create, or original note-create retry to restore content. Source ingestion, derived evidence, exports, and backup recovery do not exist yet.

## Decision

An authorized `DELETE /api/v1/workspaces/{workspace}/notes/{note}` requires the current quoted content revision in `If-Match`. Missing/stale preconditions return 428/412. In one transaction, lock membership, workspace, then note; insert a unique `note_deletions` request; set `deleted_at`, clear the current pointer and title; remove organization assignments and all incoming/outgoing connections (including explanations and their creation keys). Keep labels and other notes. Commit before returning 202.

All content reads, library filters, organization operations, link lists, and candidate queries require active notes. A content-free tombstone keeps its identity and note-create key/fingerprint so an original create retry returns 404 rather than making another note. Repeating DELETE with the original cutoff revision returns the same request, even after cleanup. Unknown and inaccessible IDs return 404. Status lookup requires current workspace membership and returns only IDs, timestamps, and `pending`/`complete`.

A PostgreSQL check constrains the active/tombstoned pointer state. Triggers prevent changes to a tombstoned note and insertion of revisions for it. Live revision UPDATE/DELETE privileges remain revoked from the application role. A migration-owner `SECURITY DEFINER` function can delete revisions only for a matching workspace/request and tombstoned note, then mark completion atomically. Its fixed `pg_catalog` search path, schema-qualified objects, parameterized identifiers and explicit execution grant prevent broad revision deletion; PUBLIC cannot execute it. API handlers never expose this function. The trusted worker uses the shared domain cleanup service with the non-owner database role. A committed erasure authorization remains valid after the requester loses membership; it does not grant content-reading rights to that former member.

The durable request table is also the queue for this database-only job. Workspace/request/note row locks own cleanup until transaction end. Crash/rollback releases ownership and leaves the pending request; completed requests make duplicate delivery harmless. There are no provider or object-store calls inside this transaction, so expiring leases and heartbeats add no safety here. M2 jobs with external effects still require ADR 0003's lease/publication protocol. Worker errors use a fixed message without SQL/private parameters, roll back, and retry after two seconds. `--once` attempts one request; `--check` checks connectivity. `make dev` starts the worker; `make worker` runs it separately. Persistent storage failures can keep cleanup pending; monitoring and a cleanup time guarantee remain deployment gates.

The editor uses a native modal dialog with initial focus on Keep note, Escape cancellation, a draft-loss explanation, and revision-safe confirmation. Opening it pauses pending autosave; failed/unconfirmed responses preserve draft text. A lost response can be retried with the same revision. On acceptance, clear the local editor state and navigate to a reloadable deletion-status page. A stale confirmation preserves the draft and exposes the newer server revision for review.

## Alternatives and consequences

Synchronous erasure would make deletion latency depend on history size and leave no durable progress record. Granting the ordinary role unrestricted revision DELETE would weaken the history invariant. External queue infrastructure and a general lease framework are premature for one transactional database operation.

This cleanup removes live note titles, revision bodies/hashes, relationship text and assignments. It retains identifiers, revision numbers, lifecycle timestamps and request fingerprints for replay protection. SQL deletion is not secure disk erasure. Browser tabs opened earlier can retain their own in-memory drafts. Backups, WAL retention, restore-ledger replay, workspace/account erasure, blobs, derived answers/citations and exports are not implemented or claimed. Future tables referencing note content must join visibility checks and cleanup before shipping. Revisit this narrow worker when cleanup includes external artifacts, needs batching, or measured contention requires finer locking. The migration refuses downgrade because deleted content cannot be reconstructed safely.

## Validation

Real PostgreSQL integration tests cover immediate hiding, scoped status and revocation, preconditions, original-key replay, live revision permissions, tombstone/revision guards, late writes, cleanup rollback, redelivery and simultaneous workers. Browser tests cover confirmation/cancellation and focus, 320 px reflow and axe checks, reloadable progress/completion, lost responses, offline cancellation, and stale-revision comparison.
