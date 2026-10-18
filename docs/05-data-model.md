# Data model and persistence invariants

## Conventions

The following is a logical schema, not an executable migration. Adapt types and migration syntax to the selected stack. Use opaque generated IDs, UTC-aware timestamps, explicit enums/check constraints, and parameterized queries. Never use a source title, email, or user filename as an authorization key or blob path.

All tenant entities carry `workspace_id`. Every cross-entity reference uses `(workspace_id, entity_id)` or an equivalent constrained relationship. A globally unique ID does not prevent accidental cross-workspace links. Validate object-store ownership separately from database foreign keys.

```mermaid
erDiagram
  WORKSPACE ||--o{ SOURCE : owns
  SOURCE ||--o{ SOURCE_REVISION : versions
  SOURCE_REVISION ||--o{ EXTRACTION_GENERATION : produces
  EXTRACTION_GENERATION ||--o{ CHUNK : contains
  CHUNK ||--o{ CHUNK_EMBEDDING : embeds
  WORKSPACE ||--o{ NOTE : owns
  NOTE ||--o{ NOTE_REVISION : versions
  NOTE_REVISION ||--o{ NOTE_INDEX_GENERATION : produces
  SOURCE ||--o{ ANNOTATION : anchors
  WORKSPACE ||--o{ ANSWER_RUN : owns
  ANSWER_RUN ||--o{ CITATION : contains
  WORKSPACE ||--o{ JOB : queues
```

## Identity and organization

| Entity                                | Important fields                                                  | Rules                                                                                              |
| ------------------------------------- | ----------------------------------------------------------------- | -------------------------------------------------------------------------------------------------- |
| users                                 | id, identity_provider, provider_subject, display_name, created_at | Unique provider/subject pair; do not treat an editable email as immutable identity                 |
| workspaces                            | id, owner_user_id, name, lifecycle_state                          | Initial model has one owner; workspace deletion blocks new work                                    |
| memberships                           | workspace_id, user_id, role, status                               | Unique workspace/user; use active membership at authorization time; invitations not exposed in MVP |
| collections                           | workspace_id, id, name, parent_id nullable                        | Flat collections initially; forbid cycles if hierarchy is later added                              |
| tags                                  | workspace_id, id, display_name, normalized_name                   | Unique normalized name/workspace; preserve display form                                            |
| source_collections / note_collections | workspace_id, content_id, collection_id                           | Composite foreign keys; organization deletion removes membership only                              |
| source_tags / note_tags               | workspace_id, content_id, tag_id                                  | Unique pair; no arrays of unvalidated IDs                                                          |

## Source identity and revisions

**sources:** workspace_id, id, kind (`pdf`, `markdown`, `text`, later `url`), title, metadata_revision, current_revision_id, active_generation_id nullable, lifecycle_state (`active`, `deleting`, `deleted`), processing_state, created_at, updated_at, deleted_at.

**source_revisions:** workspace_id, id, source_id, revision_number, original_blob_id, original_sha256, original_size_bytes, detected_media_type, original_filename_display, original_url nullable, resolved_url nullable, captured_at, created_by. Revisions are immutable. Unique `(workspace_id, source_id, revision_number)`.

**blobs:** workspace_id, id, random_storage_key, sha256, byte_count, media_type, lifecycle_state, created_at, deleted_at. A stored key is internal; downloads go through an authorization boundary. Keep raw object keys out of public API responses.

Deduplicate repeated original bytes within a workspace only. An identical file may be intentionally reused in a different source context; return the matching source as a suggestion rather than silently merging annotations or titles. URL equality alone does not establish content equality.

## Extraction and index generations

**extraction_generations:** workspace_id, id, source_id, source_revision_id, pipeline_version, extractor_name/version, canonical_text_blob_id, canonical_text_sha256, normalization_version, chunker_version, index_state, lexical_ready, semantic_ready, embedding_profile_id nullable, created_at, published_at, retired_at.

**chunks:** workspace_id, id, generation_id, ordinal, text, text_sha256, start_char, end_char, page_start/end nullable, heading_path, language_hint, token_count_estimate, lexical_vector. Unique `(workspace_id, generation_id, ordinal)`.

Offsets are zero-based, half-open **Unicode code-point offsets** into the canonical extraction text. Never mix these with UTF-8 byte offsets or JavaScript UTF-16 string indices. Provide tested conversion helpers in the browser when constructing ranges. A quotation must match the canonical text slice after the defined normalization. PDF page numbers are one-based source-page positions, not printed page labels; store labels separately if available.

For extracted tables, preserve a readable serialized structure and page/section metadata. Do not pretend arbitrary layout flattening preserves relationships. Flag low-quality extraction for reader review.

**embedding_profiles:** id, provider, model_id, model_revision when available, dimensions, distance_metric, tokenizer/config identity, normalization_settings, created_at, retired_at. Treat this as immutable configuration. Two models with the same dimension are not necessarily comparable.

**chunk_embeddings:** workspace_id, chunk_id, embedding_profile_id, vector, input_sha256, generated_at. Unique chunk/profile. Use profile-specific tables or partitions when dimensionality or index operator classes differ. A model migration builds a separate index generation; never query a mixed space. Active-generation and current-revision foreign keys must constrain the same workspace and parent source/note, not merely an arbitrary generation ID in the workspace.

For notes, use **note_index_generations** and **note_chunks** with explicit note_revision_id and the same locator/index invariants. Avoid an unconstrained polymorphic foreign key that can refer to any table. Store **note_chunk_embeddings** as the analogous note-chunk/profile table, or choose an equivalently constrained unified evidence schema through an ADR. The note active-generation pointer publishes a consistent note index independently of the saved-body pointer. Retrieval can expose a typed union of source chunks and note chunks.

## Notes and annotations

**notes:** workspace_id, id, title, metadata_revision, current_revision_id, active_generation_id nullable, created_at, updated_at, lifecycle_state.

**note_revisions:** workspace_id, id, note_id, revision_number, markdown_body, body_sha256, created_by, origin (`authored`, `ai_inserted`, `imported`), created_at. Store a new immutable revision on each accepted save or use bounded coalescing only through an explicit history policy. The current pointer moves only after the expected revision matches.

**annotations:** workspace_id, id, source_id, generation_id, start_char, end_char, exact_quote, prefix, suffix, commentary_markdown, created_by, revision, created_at, updated_at. Validate generation/source ownership and range. An annotation remains pinned to its original generation. Reattachment to a newer version is explicit, records confidence/review state, and cannot overwrite the original anchor.

Source/note `metadata_revision` is an opaque optimistic-concurrency version for title/organization metadata. It is separate from an immutable content revision. Metadata mutations return a new metadata ETag; note body mutations use the content-revision ETag. Document the two response fields explicitly so a tag edit cannot silently overwrite note content.

**links:** workspace_id, id, from_source_id or from_note_id, to_source_id or to_note_id, relation_type, explanation, origin, accepted_by, created_at. Enforce exactly one source/note value on each side, no self-links unless explicitly supported, and uniqueness appropriate to relation direction. Store suggested links separately or with a pending state that the UI never treats as accepted.

## Answers and evidence

**answer_runs:** workspace_id, id, question, requested_scope, resolved_scope_snapshot, status, retriever_version, embedding_profile_id, prompt_version, generation_model_id, source_generation_snapshot, request_hash, reserved_usage, actual_usage, answer_body nullable, created_by, created_at, completed_at, error_code nullable.

**citations:** workspace_id, id, answer_run_id, evidence_id, source_chunk_id or note_chunk_id, source_generation_id or note_generation_id, quote, start_char, end_char, display_label. Enforce one typed evidence target, ownership consistency, and a stable label within an answer. Store provenance without retaining an unauthorized quotation after deletion.

**answer_claims** may be introduced if structured claim-level evidence proves useful: run_id, ordinal, text, evidence_ids, support_validation_state. This is optional storage, not an excuse to omit citation validation in MVP.

## Jobs, usage, and lifecycle

**jobs:** workspace_id, id, type, target_id, target_revision_id, idempotency_key, status, stage, attempt_count, max_attempts, next_attempt_at, lease_token, lease_expires_at, cancellation_requested_at, error_code, safe_error_message, created_at, updated_at. Use minimal payload references rather than private document bodies.

**usage_events/reservations:** workspace_id, request_id, operation, provider/model, estimated_units, actual_units, status, occurred_at. Enforce idempotent accounting. Concurrency-safe reservations prevent parallel requests from overspending a quota.

**deletion_requests:** workspace_id, id, target_type/id, status, cutoff_revision, requested_at, completed_at, retention_note. **exports:** workspace_id, id, job_id, blob_id, manifest_version, status, expires_at, created_by.

## Indexing strategy

Start with B-tree indexes for workspace-scoped lists and foreign-key access, a GIN full-text index on canonical searchable text, and exact vector search as the evaluation baseline. Add pgvector approximate indexes only after testing with filters and actual corpus sizes. PostgreSQL provides full-text parsing, query, ranking, and indexing facilities. [Full-text search documentation](https://www.postgresql.org/docs/current/textsearch.html).

Use cursor ordering `(created_at, id)` or `(updated_at, id)` with explicit tie-breaking; do not paginate mutable relevance scores without a query snapshot. Verify query plans under a nonprivileged application role and realistic tenant sizes.

## Transactions and deletion

Use a guarded transaction to publish a generation and update source status. Keep network/provider calls outside DB transactions. Concurrent publication must reject a stale revision or lost lease. A deletion tombstone wins over all queued and running work.

Delete in stages: block access, invalidate retrieval/cache, cancel jobs, revoke exports, remove derived chunks/vectors/quotations, remove original blobs, and retain only minimal non-content audit/tombstone information for the defined retention period. If a deleted source/note contributed to an answer, invalidate that answer and clear its generated prose, claim text, evidence excerpts, and quotation snapshots from live storage; these can contain derived private content even when the citation alone is redacted. Keep only content-free run metadata and unavailable-evidence markers. Recomputing over remaining evidence is a new explicit run. Citation target foreign keys must support detachment during cleanup without nulling the required workspace ID; define the selected database constraints accordingly. A retained tombstone ID is not permission to display removed content. Backups age out under a documented policy; do not promise instant physical deletion from immutable backups.

## Migration and export compatibility

Use reviewed, versioned migrations and an expand/migrate/contract approach for incompatible changes. Backfill in bounded jobs. Do not delete old index generations until references and retention rules permit it.

Exports include a manifest schema version, source/revision IDs, portable relative paths, hashes, notes, annotations, links, and provenance. Embeddings are optional rebuildable artifacts and are excluded initially. Preserving IDs in export does not allow an import to claim ownership of an existing workspace entity; arbitrary archive import is later and requires its own validation design.


## Implemented M1 note lifecycle

The current schema uses `notes.deleted_at` plus a nullable current revision pointer and `note_deletions` (one request per workspace/note) for the note-only portion of the proposed deletion model. A tombstone clears title/current pointer and freezes the note row. Its request stores the cutoff revision ID, request/completion timestamps and IDs. Revision content is erased by a scoped database cleanup function; note-create keys and payload fingerprints remain for replay prevention. Organization assignments and incident connections are erased in the initial visibility transaction. Source artifact and quotation cleanup are implemented by ADR 0009/0012; account erasure and backup replay remain unimplemented. See [ADR 0007](../decisions/0007-note-deletion.md).

## Implemented M2 annotations

The current `annotations` table pins exact source-generation ranges/context, plain authored commentary and at most one optional note attachment. Commentary/attachment edits have an independent opaque `revision_id`; anchors are immutable. Scoped FKs and canonical-range triggers protect persistence. Removal/source deletion clears all quotation/context/commentary and detaches the generation immediately; only content-free lifecycle/reference metadata and creation fingerprints remain. Source-deleted references can retain their note association solely for unavailable markers. Note deletion detaches the association without deleting the source annotation. See [ADR 0012](../decisions/0012-source-annotations-and-note-evidence.md). No annotation text is inserted into an authored note revision.

## Implemented M2 source integration

Source collection/tag memberships use scoped composite FKs and live-source guards. Source metadata revisions are independent of immutable source revisions/generations. Label removal advances affected source and note metadata revisions before cascading assignment removal. `source_links` uses explicit nullable source/note FK columns on both ends, exactly one endpoint per side and at least one source; this disjoint family complements existing note-only links. Accepted endpoints/relations are immutable; removal clears explanation, retains a content-free tombstone and preserves scoped creation replay protection. Source/note deletion hides incident source links in the visibility transaction. See [ADR 0013](../decisions/0013-source-organization-and-connections.md).

## Implemented source replacement extension

Migration `0011` adds a deferred scoped `sources.current_job_id` reference and a content-free actor/workspace/key `source_changes` ledger. Multiple ingest jobs and same-revision/same-pipeline immutable generations are allowed; a partial unique index retains one cleanup job per source. Publication requires current revision and current job/lease ownership. Replacements retain all original revisions; reprocessing allocates no original. A new generation's complete lexical index is committed with its active-pointer switch when replacing an existing reader. Source deletion clears the current job pointer and erases all retained originals/generations through existing fenced cleanup. See [ADR 0014](../decisions/0014-source-replacement-and-reprocessing.md).

## Implemented first M4 answer-run storage

Migration `0013` introduces actor-owned `answer_runs` with workspace/actor FKs, scoped creation-key uniqueness, provider/prompt identities, question, bounded server-resolved `evidence_refs` JSON, validated nullable output, state/lease fields and nonnegative reserved/used test-byte accounting. The references contain only typed immutable handle/parent/version/hash metadata, not source bodies or quoted snapshots. Application resolution checks their workspace, target/version/hash identity at admission, processing and reading; these JSON handles are not polymorphic foreign keys or proof of access. A partial unique index enforces one queued/running run per workspace. Only SELECT/INSERT/UPDATE is granted to the application role; fixture administration performs test cleanup.

Source/note tombstone and membership-revocation triggers clear dependent run question/output/references and terminate their leases atomically. They preserve IDs, replay hashes, usage and content-free status. Daily admission aggregates immutable creation-day requests plus reserved/used units under the workspace lock. Output is final-only and must pass schema/citation/exact-quote checks before publication. Real generation models, paid token/cost accounting and semantic support validation are not implemented; see [ADR 0023](../decisions/0023-durable-local-answer-transport.md).

Migration `0014` extends runs with explicit `usage_unit` (default `test_bytes` for all previous rows), nullable actual input/output token counts, and nullable pinned model name/digest. Real token and fake-byte daily sums are separate; request counts and workspace concurrency span both. Provider IDs bind runtime/model/prompt/limit configuration, and real admission binds the user's displayed provider identity. Deletion/revocation retains only content-free model/usage metadata while clearing question/output/references as before. Unknown running usage is conservative rather than misrepresented as measured tokens. See [ADR 0024](../decisions/0024-local-qwen-generation.md).

Migration `0015` adds nullable `answer_runs.retrieval` JSONB for explicit scope and bounded retrieval provenance; manual/historical runs retain null. Stale-answer updates clear it in the same transaction as question/output/evidence invalidation. An additional source-deletion trigger invalidates any run explicitly scoped to that source, including no-match runs. Actual evidence references still pin immutable revisions/generations and hashes. See [ADR 0025](../decisions/0025-scoped-answer-retrieval.md).

Migration `0016` adds `allow_repair`, recorded `attempts`, fixed `repair_code`, internal `repair_reserve` and `retry_of` to answer runs. A workspace-scoped self-FK and unique workspace/actor/original enforce one recovery, while attempt/reservation constraints bound work. Invalidation functions release unattempted repair budget and clear content atomically; known first-call usage survives ambiguous repair. Historical attempt counts remain unrecorded (zero). See [ADR 0026](../decisions/0026-bounded-answer-repair-and-recovery.md).
