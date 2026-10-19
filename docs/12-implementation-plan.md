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

**Status:** implementation and local acceptance complete for the user-selected agent-reviewed, one-machine deployment scope. Scoped local hybrid retrieval, recovery, immutable evidence, exact execution parity and real asset-profile migration pass. The fifty-case public sample measures Recall@10 0.860, exceeding the proposed 0.85 target; Codex reviewed source context and scoped negatives at the user’s request without claiming independent human adjudication or changing frozen labels. The built Node/Caddy/API/worker deployment on this machine passes browser/restart checks, and its twenty-round real-model load probe retains 30/30 hybrid calls with p95 942 ms. Independent human/broader-domain, combined full-scale real-model and remote/private-beta release evidence remains in M5. See [M3 acceptance](19-m3-acceptance.md), [ADR 0022](../decisions/0022-agent-reviewed-local-m3-acceptance.md) and [local deployment](20-local-deployment.md).

**Work:** versioned embedding profile, provider fake and chosen real adapter, batch/resume embeddings, vector storage/querying, scope-aware hybrid ranking, deduplication, keyword degradation, fixed evaluation corpus, baseline measurements, and atomic profile/generation switch.

**Exit:** hybrid search meets the agreed labeled-corpus target with no scope leakage. Queries still return labeled keyword results during provider outage. Reindexing keeps a coherent searchable generation and cannot mix embedding spaces.

**Requirements:** FN-07 and retrieval portion of FN-13.

## M4 — Evidence-backed answers

**Status:** in progress. The first vertical slice implements durable opt-in runs over explicitly selected exact passages, atomic workspace test-byte reservations, private actor-owned polling/history, cancellation, lease expiry, final schema/citation/quotation validation, and deletion/revocation invalidation. The local deterministic provider always abstains and is visibly labeled; this is transport validation, not completed FN-09 or generated-answer quality. See [ADR 0023](../decisions/0023-durable-local-answer-transport.md). The optional pinned local Qwen adapter now produces experimental drafts with actual token counts, bounded context/output/deadlines, model-bound consent and documented local retention; see [ADR 0024](../decisions/0024-local-qwen-generation.md). Broader explicit source/workspace retrieval now reuses hybrid search, pins bounded whole passages, records scope/fallback/limits and abstains without generation on no matches; see [ADR 0025](../decisions/0025-scoped-answer-retrieval.md). Optional one-shot output repair and explicit single recovery are implemented with shared deadlines, reserved budgets and pinned evidence; see [ADR 0026](../decisions/0026-bounded-answer-repair-and-recovery.md). The claim-support/disagreement/negative-case evaluation is complete and fails the frozen local quality gate; final M4 acceptance remains blocked by quality remediation. See [the evaluation report](../evals/answers/report.md). The [v2 prompt tuning](../evals/answers/prompt-v2-tuning/README.md) improves output validity and abstention on the same 20 tuning cases, but comparison coverage remains 0/4; a fresh acceptance holdout stays unused until tuning succeeds. Three subsequent prompt candidates and a separately pinned 4B model failed qualification; their [candidate records](../evals/answers/candidate-quality.md) remain retained. An extended 8B runtime trial has returned one supported direct answer, but broader 8B quality and a new 8B application completion remain open. The user accepts slow generation, so local answer latency is measured rather than enforcing a one-minute acceptance gate; see [ADR 0031](../decisions/0031-quality-before-generation-latency.md). The user-requested multi-model application slice now offers pinned Qwen3.5 4B and retained Qwen3 8B with fresh model-specific consent and a one-hour stalled-run guard; see [ADR 0032](../decisions/0032-selectable-local-answer-models.md). Broader semantic-support acceptance remains open. Paid/external provider support is not selected or implied.

**Work:** answer run/state machine, explicit source scope, atomic usage reservations, evidence packets, versioned prompt, output schema and citation checks, bounded repair, abstention, cancellation, stored answer reader links, claim-support evaluation, and opt-in external-processing notice.

**Exit:** a user can ask a question over selected evidence, inspect the exact cited version, and see an insufficient-evidence result for unsupported questions. Deleting a source or losing membership during a run prevents leakage. Paid calls are bounded and auditable without logging private text.

**Requirements:** FN-09 and AI portion of FN-13.

**Deliberate simplification:** use polling and validated final output first. Streaming and autonomous tools are not prerequisites.

## M5 — Portable lifecycle and private beta

**Work:** validate broader domain/user coverage and independent human quality assessment as appropriate for real private data, combined representative-scale real-model load, selected hosted deployment/identity/TLS and cold-start/rollout checks; complete export manifest/archive verification, expiration/revocation, deletion cleanup and tombstone replay, privacy/usage settings, production deployment, backups/restore drill, monitoring/runbooks, browser/accessibility review, and final security/evaluation gates.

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

## Experimental Qwen3.5 quotation mode

[ADR 0033](../decisions/0033-qwen35-evidence-quotation-answers.md) supersedes the default 4B freeform prompt with AI-selected exact quotations. The model emits at most three allowed evidence IDs; the server copies and revalidates complete pinned passages. Each passage is bounded to 2,000 Unicode characters and expanded output to 16,000 UTF-8 bytes. Selection inference retains the existing token accounting, deadlines, cancellation, repair/recovery and deletion fences. The API advertises `answer_style` and `prompt_version` in model choices and returns the stored run style; historical drafts remain `generated`, while the new profile returns `evidence_quotes`. Model-specific provider identity and fresh consent prevent reuse of an old 4B profile. The installation descriptor and 8B draft profile are unchanged.

The [twenty-case extractive tuning trial](../evals/answers/model-qwen35-grounding/README.md) selects the required evidence for fourteen questions, both sides of four comparisons, and nothing for six unanswerable cases. This is source fidelity and reviewed tuning relevance, not freeform synthesis qualification, independent review, or fresh-holdout/M4 acceptance. Both models remain installed.

## Current M4 quality result

The user-authorized fresh quotation evaluation is complete; [ADR 0034](../decisions/0034-fresh-quotation-holdout.md) retains fifty frozen, single-use cases. All comparisons and quotation fidelity pass, while responsive answer coverage (31/35) and correct abstention (13/15) fail the existing 90% requirements. A photographic-scope ambiguity and scenario metadata defects are disclosed; the official gold is unchanged, and diagnostic sensitivity does not repair the abstention failure. This holdout is now consumed. **M4 remains in progress**: next work is selection/abstention remediation on seen cases, then a corrected fresh unseen gate, rather than further model installation or automatically routing failures to unqualified 8B. Both models and the experimental quotation default remain unchanged.

## Groq tuning follow-up

The user-authorized [full Groq tuning check](../evals/answers/groq-tuning/README.md) completes twenty real calls under the unchanged profile. Factual support and abstention pass, but answer completeness (11/14) and comparison completeness (1/4) fail the existing gates. Local-model replacement and M4 closure are not granted. Both local answer models remain installed, and the meaning-search model is outside this replacement scope. Improve comparison context coverage before another versioned tuning trial and fresh unseen acceptance.


## Groq comparison prompt follow-up

[ADR 0036](../decisions/0036-groq-comparison-prompt-trials.md) records three new complete twenty-case tuning trials. [The retained comparison](../evals/answers/groq-v4-tuning/README.md) improves complete answers to 13/14 and comparisons to 3/4, but the latest candidate introduces unsupported adoption/causal claims and still fails qualification. None is promoted: the app stays on v1, no fresh holdout is consumed, both local answer models and BGE remain installed, and M4 is open. Versioned internal evaluation profiles preserve old consent identities and fail closed for stale work; they add no user-facing override.


## Gemini candidate evaluation

[ADR 0037](../decisions/0037-gemini-candidate-qualification.md) records the user-authorized Gemini key check. Authentication succeeds; Flash 3.8 returns HTTP 503 without retry. A separate twenty-case Flash-Lite trial has 19/20 valid outputs, 16/18 supported claims, 10/14 complete answers and 1/4 complete comparisons, failing existing quality gates. The user confirmed a free-tier account, so only synthetic evidence was sent. Gemini remains evaluation-only; no private-library transfer, provider switch, fresh acceptance or local-model removal follows. [The report](../evals/answers/gemini-tuning/README.md) distinguishes account data-use limits, availability and quality. M4 remains open.
