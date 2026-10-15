# ADR 0006 — Authored note connections and retry-safe removal

Status: Accepted for the M1 manual connection slice, 2026-10-16.

## Context

Notes and organization are durable. M1 next needs explicit relations and backlinks without introducing a decorative graph, model suggestions, or references that cross workspaces. A lost response can cause a repeated create request; removing a connection must not let that old request restore it later.

## Decision

Use a constrained `note_links` table for the current note-only domain. Composite foreign keys require both note endpoints to belong to the link’s workspace. Checks reject self-links, unsupported relation types and any origin other than `authored`. An active partial unique index covers workspace, ordered endpoints and relation type. Source references will need an explicit constrained extension after M2 adds the source domain, not a free-form polymorphic ID.

Relations are `supports`, `contrasts`, `extends` and `related`. All are directed; reverse assertions remain distinct. The server owns one relation catalog with labels for outgoing and incoming display. The default UI relation is the catalog’s first entry, `related`. Explanation is optional plain text, bounded at 2,000 Unicode characters. The browser renders it as text. These are personal interpretations, not verified claims or generation citations; links point to current note identities rather than immutable evidence revisions.

Use `GET/POST /links`, `DELETE /links/{id}`, and authorized `/links/relations` and `/links/candidates`. Link and candidate lists page at 50 with signed purpose/workspace/note-bound cursors. Candidate rows contain IDs and titles only, exclude the current note, and filter inside the workspace in SQL. The browser title filter covers loaded choices and supports loading more. No external service or new dependency is needed.

Every mutation locks current active membership, the workspace, and (for create) the note endpoints in deterministic ID order. The existing organization workspace lock coordinates note-link mutations across actors. Link operations leave content and metadata revisions unchanged. Future note deletion must use the same membership/workspace/endpoint ordering, hide inaccessible targets in all list/candidate queries, and clean links/creation records; no note-deletion feature is claimed here.

Create requires an actor/workspace-scoped `Idempotency-Key` plus a canonical payload hash in `note_link_creates`. Same key/same payload returns the same resource; different payload returns 409. Duplicate active endpoints/relation with identical explanation reuse the existing link and register the new key; different explanation returns 409 and requires explicit removal/recreation. Explanations are not silently edited.

Removal atomically sets `deleted_at` and clears `explanation`, so both endpoint lists immediately hide the link. Keep its reference/lifecycle metadata and creation hashes for the workspace/connection lifetime in this slice. Repeated removal of a known authorized row returns 204. An old create key targeting a removed row returns 410 and cannot restore it. The UI preserves the local draft and offers an explicit fresh-action path with a new key. New explicit connections receive new IDs. Note deletion integration is implemented by [ADR 0007](0007-note-deletion.md), which removes incident connections and their creation keys atomically; workspace erasure and final retention remain release gates.

## Alternatives and consequences

Hard-deleting both the link and its creation record would let an old request recreate the relation. Reusing the content revision for link changes would introduce unrelated editor conflicts. Keeping an immutable evidence snapshot would incorrectly imply a citation feature. Separate relations, creation records and content-free removal markers address those distinct concerns.

There is no connection edit endpoint; authors remove and recreate to change a relation/explanation. The editor must reload when the note ID changes, preserve collection/tag return navigation, and guard unsaved connection drafts without replacing authored note text. Browser tests exercise this flow; real PostgreSQL tests exercise cross-workspace references, constraints, duplicate delivery and removal races.

M1 remains open for note deletion and hosted identity/provisioning validation. FN-10 is partial until source connections exist. No AI suggestion, graph, full-text search, or evidence-support guarantee is introduced.
