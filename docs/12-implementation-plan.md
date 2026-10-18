# Implementation milestones and work breakdown

## Delivery approach

Build one user-visible vertical workflow at a time. Batch related infrastructure, API, UI and acceptance work into a single feature delivery; run focused checks during iteration and the full required checks at completion. Reuse maintained libraries behind small adapters when they remove concrete work; retain the existing stack and durable queue. Routine implementation choices need no separate decision record. Each milestone ends in usable behavior, reviewed changes, and evidence that its exit criteria pass. The order below is dependency-driven. Option B is selected. No calendar estimate is promised before the representative parsing spike and implementation planning.

## M0 — Establish the Option B repository

**Work:** use accepted ADR 0001 and Option B; choose region/authentication boundaries; record supported versions and licenses; create the selected repository layout; add formatter/linter/type checker; lock dependencies; configure local DB/storage and CI; implement deterministic fake provider adapters; record configuration and secrets policy.

**Spike:** parse one representative text-based PDF, preserve page/paragraph locators, exercise a vector query with a workspace filter if applicable, and test an editor save/conflict interaction.

**Exit:** one clean checkout can start locally and pass documented checks. No cloud account or paid provider is required for baseline development. All major open decisions are explicitly accepted or deferred.

## M1 — Private notes and a dependable library

**Status:** implementation and local acceptance complete. Hosted identity remains provider-neutral by explicit user decision; live provider/deployment validation is a pre-hosting gate. See [M1 acceptance](17-m1-acceptance.md) for evidence, operator commands, and remaining launch gates.

**Work:** implement identity/workspace authorization, source/note list shell, empty/error states, Markdown note CRUD, immutable revisions, optimistic concurrency, collections/tags, and manual links. Add two-workspace fixtures and nonprivileged DB integration tests.

**Exit:** a user can create and recover a saved note; concurrent edits preserve the losing draft; another workspace cannot read/write/list/link it. Keyboard and mobile flows work. This phase is useful without an embedding model.

**Requirements:** FN-01, FN-04, FN-05, initial FN-10.

## M2 — Durable capture, reader, and lexical search

**Status:** implementation and local acceptance complete for the bounded synthetic text/PDF scope; hosted release gates remain open. See [M2 acceptance](18-m2-acceptance.md). The first text-capture/reader slice implements T05/T06 and the UTF-8 portions of T07/T09/T10: bounded text/Markdown originals, durable leased processing, immutable canonical reader, cancellation/retry, deletion and orphan cleanup. Restricted PDF extraction/page reading and failure states are now implemented in [ADR 0010](../decisions/0010-restricted-pdf-reader.md). T08 chunk publication, keyword search and exact passage views are now implemented in [ADR 0011](../decisions/0011-lexical-search-and-evidence.md). T09 source annotations and note evidence attachments are implemented in [ADR 0012](../decisions/0012-source-annotations-and-note-evidence.md). Source organization and authored source connections are implemented in [ADR 0013](../decisions/0013-source-organization-and-connections.md). Source replacement/reprocessing and pinned original history are implemented in [ADR 0014](../decisions/0014-source-replacement-and-reprocessing.md). See [ADR 0009](../decisions/0009-text-capture-and-reader.md).

**Work:** bounded uploads, private blobs, transactional job creation, leases/heartbeat/retries, parser sandbox, canonical text, source generations/chunks, atomic publication, full-text search, reader locators, annotations, deletion tombstones, original export groundwork, and orphan cleanup.

**Exit:** capture → process → search → open evidence → annotate → write note works. Corrupt/scanned/encrypted files have honest states. Duplicate deliveries and late workers cannot publish inconsistent data. A provider outage is irrelevant to this lexical-only path.

**Requirements:** FN-02, FN-03, FN-06, FN-08, initial FN-12.

**Scope choice:** keep URL capture off. Add it only as an explicit expansion after its restricted-egress tests pass; do not block the useful upload workflow waiting for a crawler.

## M3 — Semantic and hybrid retrieval

**Status:** in progress. The first slice implements a real PostgreSQL keyword evaluation baseline with fifty frozen synthetic questions and scoped exact-evidence metrics; see [ADR 0015](../decisions/0015-retrieval-evaluation-baseline.md). Local embedding profiles/adapters, resumable indexing, vector/hybrid ranking, search controls, honest keyword fallback and real-model synthetic evaluation are implemented together using pgvector-python and optional FastEmbed; see [ADR 0016](../decisions/0016-local-hybrid-search.md). Deterministic fakes remain in ordinary CI. Larger-pool diversity/truncation and staged-profile selection/rollback contracts are now covered by a 95-document synthetic stress suite and real persistence tests; see [evaluation results](../evals/README.md). Configured-profile status, accurate source readiness and bounded failed-index recovery are now available in the app. Opt-in sequential and concurrent reader/editor probes over 100,000 synthetic chunks complement the quality suites. The concurrent synthetic probe, [search critical-section change](../decisions/0017-two-phase-search.md) and keyword query-plan optimization now pass integrity and the proposed keyword/hybrid/save timing budgets for the bounded workload. A separate licensed public-document diagnostic now compares fifty fixed questions across all three modes; its agent-authored labels await independent review. [Evidence-preserving meaning selection](../decisions/0018-evidence-preserving-passage-selection.md) raises public hybrid Recall@10 from 0.628 to 0.837; a subsequent [bounded empty-keyword fallback](../decisions/0019-hybrid-empty-keyword-fallback.md) reaches 0.860, with independent label/ranking-tradeoff review still open. The direct ONNX execution path is reference-identical across 112 vectors; a twenty-round real HTTP/background-indexing probe retains hybrid for all thirty requests with p95 961 ms, meeting the declared local budgets. Real quantized/FP32 BGE asset staging, partial-build exclusion, cutover, old cursors, rollback and all-profile erasure now pass locally; see [ADR 0021](../decisions/0021-offline-onnx-and-real-profile-validation.md). Independent label/ranking-tradeoff acceptance, intended-user/representative scale and selected-deployment validation remain exit gates. These local results do not establish a hosted rollout. See [M3 acceptance](19-m3-acceptance.md).

**Work:** versioned embedding profile, provider fake and chosen real adapter, batch/resume embeddings, vector storage/querying, scope-aware hybrid ranking, deduplication, keyword degradation, fixed evaluation corpus, baseline measurements, and atomic profile/generation switch.

**Exit:** hybrid search meets the agreed labeled-corpus target with no scope leakage. Queries still return labeled keyword results during provider outage. Reindexing keeps a coherent searchable generation and cannot mix embedding spaces.

**Requirements:** FN-07 and retrieval portion of FN-13.

## M4 — Evidence-backed answers

**Work:** answer run/state machine, explicit source scope, atomic usage reservations, evidence packets, versioned prompt, output schema and citation checks, bounded repair, abstention, cancellation, stored answer reader links, claim-support evaluation, and opt-in external-processing notice.

**Exit:** a user can ask a question over selected evidence, inspect the exact cited version, and see an insufficient-evidence result for unsupported questions. Deleting a source or losing membership during a run prevents leakage. Paid calls are bounded and auditable without logging private text.

**Requirements:** FN-09 and AI portion of FN-13.

**Deliberate simplification:** use polling and validated final output first. Streaming and autonomous tools are not prerequisites.

## M5 — Portable lifecycle and private beta

**Work:** complete export manifest/archive verification, expiration/revocation, deletion cleanup and tombstone replay, privacy/usage settings, production deployment, backups/restore drill, monitoring/runbooks, browser/accessibility review, and final security/evaluation gates.

**Exit:** FN-01 through FN-13 pass. A fresh environment can restore supported content, preserve evidence references, and respect historical deletions. Real data is accepted only with the selected provider/region/retention configuration documented.

## First ten implementation tickets

| Ticket | Deliverable                          | Acceptance                                                       |
| ------ | ------------------------------------ | ---------------------------------------------------------------- |
| T01    | Stack ADR and bootstrap              | One documented start/check path, selected versions and lockfiles |
| T02    | Workspace authorization helper       | Two-tenant denial tests using real persistence                   |
| T03    | Note schema/services                 | Revision precondition and history invariants tested              |
| T04    | Note editor/library screen           | Saved/conflict/offline states and keyboard flow                  |
| T05    | Blob admission                       | Bounded upload, type validation, orphan cleanup test             |
| T06    | Leased job runner                    | Crash/expiry/retry with stale completion rejection               |
| T07    | Extraction generation                | Canonical text/hash/Unicode locator fixture                      |
| T08    | Chunk publication and keyword search | Only active authorized generations returned                      |
| T09    | Reader/annotations                   | Exact quote navigable across source updates                      |
| T10    | Delete during processing             | No resurrection; derived/original cleanup tracked                |

T01–T10 intentionally reach a usable research foundation before expensive generation. Break later milestones into similarly testable slices after early findings.

## Definition of done for every ticket

The specified user behavior works; server validation/authorization is present; meaningful tests cover the boundary; loading/empty/error states exist where applicable; code passes selected checks; docs match the final behavior; no secret/private-content logging is introduced; migrations include compatibility considerations; and known limitations are stated accurately.

A mock response is acceptable in a clearly labeled prototype, but cannot satisfy a persistence, isolation, or retrieval acceptance criterion. A green unit suite cannot substitute for a missing browser workflow or failed integration gate.

## Dependency map

```mermaid
flowchart TD
  M0[Stack and foundations] --> M1[Private notes and library]
  M1 --> M2[Capture reader lexical search]
  M2 --> M3[Hybrid retrieval]
  M3 --> M4[Cited answers]
  M2 --> L[Export deletion and recovery]
  M4 --> M5[Private beta gate]
  L --> M5
```

## Future implementation handoff prompt

Use this handoff with the accepted Option B stack:

> Read AGENTS.md, README.md, DECISIONS.md, the accepted ADRs, and the milestone specification. Implement the next incomplete milestone in user-visible vertical slices, batching related infrastructure/API/UI/checks using the selected stack. Preserve tenant isolation, immutable evidence, reliable revision saves, and deletion safety. Begin by inspecting the repository and current checks. Use deterministic provider fakes unless a live-provider task is explicitly needed. Run the relevant checks, update documentation to reflect actual behavior, and report completed acceptance criteria and remaining gaps.
