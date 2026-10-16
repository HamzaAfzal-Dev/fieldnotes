# ADR 0002 — Immutable evidence and atomic index publication

Status: **Accepted evidence identity; initial text reader implemented, indexes/reprocessing pending**

## Context

Extraction changes can move quotation offsets. Reprocessing can fail midway. A model-profile change can make vectors incompatible. Citations must remain inspectable without silently pointing to different text.

## Decision

Separate source identity, immutable source revision, immutable extraction/index generation, and active published pointer. Build generations privately and publish atomically only after validating current revision, lease ownership, lifecycle, and readiness. Pin annotations/citations to exact generations and canonical ranges.

Keep prior active search during ordinary reprocessing. Permit a clearly labeled lexical-only first generation when embedding is unavailable. Never mix embedding profiles within one semantic query space.

## Alternatives

Overwriting extraction/chunks in place is simpler initially but invalidates references and exposes partial updates. Versioning only the original file does not account for parser/chunker changes. Publishing chunks as they finish makes query results depend on job timing.

## Consequences

More storage and explicit cleanup policy are required. Citations need generation-aware reader routes. Deletion must redact/remove evidence artifacts, including old generations. Index migration has a clear rollback boundary.

## Acceptance and revisit

Accept during M0 unless product scope removes versioned sources. Prove reindex failure, source replacement, and deletion races in integration tests. Revisit implementation details if storage measurements require compaction, while preserving the evidence invariant.

[ADR 0009](0009-text-capture-and-reader.md) implements immutable original revisions and atomic canonical reader generations with code-point ranges. Indexed generations, annotation/citation references and source replacement/reprocessing acceptance remain pending M2/M3.
