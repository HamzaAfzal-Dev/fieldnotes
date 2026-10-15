# ADR 0005 — Note organization with independent revision checks

Status: Accepted for the M1 organization slice, 2026-10-16.

## Context

Notes already have immutable authored revisions. Adding collections and tags must not create a body revision or overwrite an editor draft. Another tab can change assignments or remove a label while a selection is open. FN-05 also requires that removing organization keeps the underlying content.

## Decision

Add flat `collections` and `tags`, each scoped by workspace with an opaque revision ID. Both use the public field `name`, a maximum of 80 characters and workspace-local unique normalized names. Display names use NFC and collapsed whitespace; uniqueness uses NFKC plus Unicode casefold. Normalized names are bounded at 500 characters. Both kinds are limited to 200 labels/workspace, and lists page at 50. These are configurable-in-code foundation limits to revisit before private beta.

Add `note_collections` and `note_tags` with composite foreign keys to the same workspace's note and label. Label removal cascades through membership rows only. PostgreSQL enforces the references even for mistaken direct writes by the application role.

Add `notes.metadata_revision` with a different random value for every existing note during migration. Accepted note-body revisions are not changed. Assignment GET/PUT uses this separate ETag; PUT replaces both arrays atomically, with up to 50 unique IDs of each kind. All IDs are checked before a transaction can commit. Missing/stale preconditions return 428/412. Stale selections stay in the browser until explicit reload or navigation discard.

Body/title saves retain their existing content ETag. A title change also advances the metadata revision, so open organization selections conservatively detect it. Body-only saves leave metadata revisions alone. Organization saves do not change body revision numbers or the body's edit timestamp. The editor refreshes clean organization state after its own title save, without replacing authored text or a dirty selection.

Organization mutations lock current active membership, then the workspace, then target note rows. This serializes label rename/create/removal and note assignment, including across actors. Removal changes affected notes' metadata revisions before detaching assignments. A late selection cannot restore a removed label: its precondition fails or the label no longer exists. Keep locks within the database transaction; no provider/network calls run inside them.

Library filters select one collection and/or one tag, with AND semantics, in PostgreSQL before pagination. Signed cursors include workspace and both filters. The browser uses opaque IDs in navigation and preserves them on its back-to-library link. Title filtering/sorting remains limited to loaded notes; this does not implement FN-06 search.

## Alternatives and consequences

Storing arrays of IDs in notes would lose relational checks. Using the content ETag for assignment would cause unrelated organization edits to conflict with authored text. Silently retrying stale replacement arrays would erase another tab's organization changes. Separate preconditions and explicit draft recovery avoid those problems.

The additive metadata column takes an ALTER TABLE lock and backfills each existing note; a staged backfill is preferable if the database grows large. The existing single-owner workspace scale makes a workspace lock reasonable. Revisit lock granularity if measured contention grows. No RLS, source domain, job system, generation, or provider is introduced.

FN-05 is partial: source organization awaits M2. Manual links and note deletion were subsequently implemented in [ADR 0006](0006-note-connections.md) and [ADR 0007](0007-note-deletion.md); hosted identity validation remains outstanding. Removing a collection/tag is organization cleanup, not the application's content deletion lifecycle.
