# Fieldnotes decisions

## Accepted stack

**Option B was selected by the user on 2026-10-16.** Use SvelteKit with TypeScript for the web interface, FastAPI for the application API, a Python worker sharing the backend domain layer, PostgreSQL with pgvector, and private object storage. See [ADR 0001](decisions/0001-tech-stack.md).

This selects a hosted web application rather than the local-first desktop alternative. The framework decision does not select a cloud vendor, model provider, authentication library, exact versions, or paid service.

## Remaining implementation choices

| Decision                              | Current status                                                                             | Where to decide |
| ------------------------------------- | ------------------------------------------------------------------------------------------ | --------------- |
| Authentication                        | Shared session authority: Starlette sessions + Authlib OIDC; provider-neutral by user decision; operator provisioning/revocation implemented. See ADR 0008 | M0 / pre-hosting |
| Generation provider                   | Pinned 1.7B app adapter retained; current app uses deterministic answers; extended 8B trial returned one supported answer but remains unqualified (ADR 0031); production/paid provider unselected                             | M4              |
| Embedding provider and dimensionality | Local FastEmbed BGE-small-en-v1.5, 384 dimensions; immutable profiles (ADR 0016); hosted adapter deferred                                          | M3              |
| Data region and hosting               | Local synthetic/licensed public fixtures only; hosted region/vendor deferred before private data       | Pre-hosting     |
| URL imports                           | Next release by default; optional beta scope only after SSRF gates                         | M2 decision     |
| OCR                                   | Later; MVP detects image-only PDFs and explains the limitation                             | M2              |
| Collaboration                         | Later; initial workspace has one owner and private data                                    | Product scope   |

## Proposed product baseline

- English-first interface and evaluation set; store Unicode correctly and preserve original source languages.
- Single-owner workspaces with server-enforced isolation; do not ship invitations or public sharing in MVP.
- Markdown/plain text and text-based PDFs as first inputs; personal Markdown notes are editable.
- Search is useful without generation. AI is optional and cannot silently rewrite user notes.
- Original uploads and immutable extraction versions support precise evidence references.
- Export is part of MVP; arbitrary archive import, sync, and live collaboration are later.
- No autonomous browsing, arbitrary tool execution, or hidden third-party connectors.

These proposals may be changed before implementation. Keep the requirement IDs and acceptance criteria consistent when a choice changes scope.

## Decision process

Use a short ADR for a choice that changes a domain contract, introduces infrastructure, changes data sent to providers, or affects compatibility. Record context, alternatives, decision, consequences, and a condition for revisiting. Routine implementation details do not require an ADR.

Accepted ADRs supersede an earlier proposal; update this table and affected documents in the same change. Do not leave two conflicting designs described as current.

## Implemented bootstrap choices

See [ADR 0004](decisions/0004-bootstrap-and-identity.md) for package managers, locked versions, SQLAlchemy/Alembic, shared-session identity, local storage, and explicitly deferred hosted choices. ADR 0003’s PostgreSQL job transport now implements leased bounded UTF-8 source work. Restricted PDF extraction is implemented in ADR 0010; lexical index reconciliation is implemented in ADR 0011. See [build status](docs/16-build-status.md) for current gaps.

## Note organization

[ADR 0005](decisions/0005-note-organization.md) records the implemented M1 collections/tags slice, independent metadata revisions, safe removal behavior, naming limits and server-side filters. Source organization is implemented by ADR 0013. Note deletion is recorded below.

## Authored note connections

[ADR 0006](decisions/0006-note-connections.md) records note-only directed connections, authored provenance, scoped references, paginated backlinks and candidates, and idempotent create/removal behavior. Source connections are implemented by ADR 0013.

## Note deletion

[ADR 0007](decisions/0007-note-deletion.md) records revision-preconditioned tombstones, immediate visibility removal, durable database-only cleanup, narrowly privileged revision erasure, and retry protection. Source artifact cleanup is now implemented in ADR 0009; account erasure and backup restore replay remain future work.

## M1 identity and acceptance

The user chose to keep hosted sign-in provider-neutral. [ADR 0008](decisions/0008-provider-neutral-identity.md) records validated confidential-client OIDC, PKCE, server-side one-use state, operator provisioning/revocation and local M1 acceptance. Live vendor registration, MFA/recovery and remote deployment verification remain pre-hosting gates. See [the acceptance/runbook](docs/17-m1-acceptance.md).

## M2 text capture and reader

[ADR 0009](decisions/0009-text-capture-and-reader.md) records bounded UTF-8 admission, private original durability, leased processing, immutable canonical reader publication, cancellation/retry, deletion and orphan reclamation. Restricted PDF capture and page reading are implemented in ADR 0010. Replacement/reprocessing is implemented in ADR 0014; see local M2 acceptance below.

## M2 restricted PDF capture

[ADR 0010](decisions/0010-restricted-pdf-reader.md) records the isolated local parser image, runtime/resource limits, heartbeat/cancellation and abandoned-container recovery, immutable page maps, safe reader and persistent extraction diagnostics. Default uploads remain 2,000,000 bytes; 200 pages is a hard parser maximum. No OCR, visual layout accuracy or hosted sandbox is claimed; annotations are added by ADR 0012.

## Lexical search and exact evidence

[ADR 0011](decisions/0011-lexical-search-and-evidence.md) records independent atomic chunk publication, PostgreSQL simple full-text search over sources/authored notes, scoped snapshot pagination, immutable passage provenance, deletion/revision checks, and memory-only search drafts. This completes T08 locally; replacement/reprocessing is implemented in ADR 0014.

## Source annotations and note evidence

[ADR 0012](decisions/0012-source-annotations-and-note-evidence.md) records exact immutable source quotes, revision-protected authored commentary, optional structured note attachments, code-point selection/highlighting, retry guards and deletion redaction. Annotation references stay separate from note-body history. Replacement/reprocessing is implemented in ADR 0014.

## Source organization and authored source connections

[ADR 0013](decisions/0013-source-organization-and-connections.md) records source memberships with metadata revisions, shared label/search filters, source→source/source→note/note→source connections, scoped candidate pages, authored provenance, retry protection and deletion redaction. Existing note-only connection IDs/routes remain compatible. Replacement/reprocessing is implemented in ADR 0014.

## Source replacement and local M2 acceptance

[ADR 0014](decisions/0014-source-replacement-and-reprocessing.md) records immutable replacement originals, repeat extraction jobs with current-job fencing, old reader/search continuity, exact original downloads, published history, retry/conflict controls and all-revision cleanup. [M2 acceptance](docs/18-m2-acceptance.md) records local synthetic workflow acceptance. M3 local semantic/hybrid retrieval is implemented by ADR 0016; hosted release, exports/account erasure and backup restore remain later gates.

## M3 retrieval evaluation baseline

[ADR 0015](decisions/0015-retrieval-evaluation-baseline.md) records fifty frozen synthetic questions, exact gold-span recall/MRR, candidate/final scope and provenance audits, isolated database execution and per-case regression checks in `make check`. Initial keyword Recall@10 is 0.690; no semantic model quality is claimed. Local embeddings, resumable jobs and hybrid search are implemented by [ADR 0016](decisions/0016-local-hybrid-search.md). At this stage, M3 remained in progress for representative quality, capacity and actual model/deployment migration acceptance. Larger synthetic retrieval and staged profile contract checks are recorded in the evaluation guide.

## Delivery cadence and local hybrid retrieval

The user approved larger user-visible feature slices and targeted library reuse. Batch infrastructure/API/UI/acceptance into one feature, use focused checks while editing and run all required checks at completion. Keep the selected stack and durable worker; routine choices need no separate ADR. [ADR 0016](decisions/0016-local-hybrid-search.md) records the consequential new profile/storage/provider contract, optional FastEmbed model, pgvector-python integration and local-only processing.

## Search concurrency

[ADR 0017](decisions/0017-two-phase-search.md) separates authorized read-only repeatable-read candidate ranking from the existing guarded snapshot/evidence publication transaction. It addresses measured search/save lock contention while retaining membership/deletion ordering, live filter/current-evidence checks and bounded snapshot serialization. Global mutation/authorization lock modes, model profiles, ranking and cursor contracts remain unchanged.

## Public research quality diagnostic

The existing evaluator now also accepts a separate version-2, explicitly non-synthetic [public technical-document corpus](evals/public/README.md), with immutable upstream source URLs, reproduced licenses, byte hashes and exact evidence labels. No dependencies, hosted processing or application retrieval behavior change. Agent-authored labels need independent review before baseline adoption or representative-quality acceptance; the runner refuses baseline recording for this sample. Existing synthetic baselines retain their byte identity.

## Evidence-preserving meaning-search selection

[ADR 0018](decisions/0018-evidence-preserving-passage-selection.md) records retaining adjacent partially overlapping semantic/hybrid passages when they add immutable evidence, while suppressing contained ranges and retaining the three-per-document cap. The non-keyword retriever version advances to v3; model profiles/indexes and keyword behavior stay compatible. The public evaluator now supports tuning-only diagnostics and exact gold coverage in audited candidate branches; partial synthetic regression runs are refused.

## Hybrid fallback for natural-language queries

[ADR 0019](decisions/0019-hybrid-empty-keyword-fallback.md) records bounded broader keyword candidates only when hybrid has usable vector results and its strict keyword branch is empty. It reuses PostgreSQL stopword analysis with original terms, skips explicit syntax, and interleaves broader lexical/vector rankings before existing evidence/diversity checks. Other modes, keyword-outage fallback and strict-match fusion remain compatible. Non-keyword cursor identity advances to v4 without re-embedding or a new dependency.

## Bounded local query inference admission

[ADR 0020](decisions/0020-bounded-query-inference-admission.md) adds a bounded 1.5-second wait at the existing two-process inference limit and caps outstanding query calls at six per application process. Queue time consumes the original 15-second query deadline; document batches keep nonblocking admission and their existing lease/deadline behavior. Live authorization/evidence fences and labeled keyword fallback remain. No model/profile, ranking, schema, dependency or cache change is needed. Real HTTP measurements and remaining latency/deployment limits are recorded in the evaluation guide.

## M3 offline runtime and actual profile validation

[ADR 0021](decisions/0021-offline-onnx-and-real-profile-validation.md) retains bounded one-shot inference while avoiding unrelated FastEmbed/application imports. A 112-vector reference comparison is exact, the public hybrid quality rerun is unchanged, and the twenty-round real HTTP/background-indexing probe meets the proposed local budgets. A pinned FP32 BGE asset is staged separately for real source/note cutover, old-cursor continuity, rollback and all-profile erasure checks. At that point, independent label acceptance and actual deployment validation remained open; the author cannot self-approve an independent review packet. The later local-scope decision is recorded below.

## User-selected review and deployment target for local M3

The user requested Codex perform the quality review and use this machine for deployment. [ADR 0022](decisions/0022-agent-reviewed-local-m3-acceptance.md) records the resulting agent-reviewed, one-machine loopback M3 scope without claiming independent human review or hosted release. All fifty fixed cases are reviewed with contextual/negative-scope caveats; labels and synthetic baselines stay unchanged. A built Node/Caddy/API/worker deployment uses a separate persistent database, and actual browser, restart-durability and compiled-gateway load checks supply local acceptance evidence. Broader representative/private-beta/hosted validation remains in M5.

## First M4 answer transport

[ADR 0023](decisions/0023-durable-local-answer-transport.md) chooses a complete deterministic local/test run workflow before live generation: explicit evidence/consent, immutable server-resolved packets, private durable polling/history, atomic test-byte budgets, cancellation/leases, final validation and deletion/revocation fences. Reuses existing maintained libraries and shared worker. The only exposed adapter always abstains; no real generation provider, billing/token guarantee or claim-support acceptance is implied. M4 remains in progress.

## Optional real local generation

[ADR 0024](decisions/0024-local-qwen-generation.md) selects Ollama 0.40.4 and a pinned quantized Qwen3 1.7B manifest for experimental local drafts on this machine. It uses existing HTTPX/Pydantic and the durable worker, with cloud disabled, no tools, token accounting separate from fake bytes, model-bound consent, hard deadlines and lifecycle cancellation. Real usage is measured; unknown running work is conservatively charged without retry. No paid/external provider or production release is selected, and semantic support/M4 acceptance remain open.

## Answer retrieval scope

[ADR 0025](decisions/0025-scoped-answer-retrieval.md) adds selected-source and workspace retrieval alongside manual passages. It reuses scoped hybrid ranking, freezes bounded whole evidence passages at admission, labels fallback/limits and abstains without generation on no matches. Bounded repair is extended by ADR 0026 below; claim-support evaluation and final M4 acceptance remain open.

## Answer repair and recovery

[ADR 0026](decisions/0026-bounded-answer-repair-and-recovery.md) adds unchecked-by-default one-shot validation repair within a shared deadline/reserved budget, plus one explicit recovery of a failed/cancelled original run using pinned evidence and fresh consent. Unknown usage is charged only for possibly attempted calls, and no uncertain work is automatically retried. Semantic-support evaluation and final M4 acceptance remain open.

## Source-reviewed answer quality

[ADR 0027](decisions/0027-source-reviewed-answer-evaluation.md) freezes a synthetic 50-question local evaluation, retains exact evidence/output/review hashes and scores every claim and limitation separately from citation checks. All six holdout gates fail. Ordinary CI verifies artifact integrity without inference; the explicit quality gate remains nonzero. The evaluation group is delivered, while final M4 acceptance is blocked by quality remediation and a fresh unseen holdout. This is agent review, not independent human or private-beta approval.

## Question-specific prompt remediation

[ADR 0028](decisions/0028-question-specific-answer-prompt.md) versions the local prompt/profile to v2, isolates tuning-only inference and reuses verified model assets. On the same 20 tuning questions, output validity improves to 20/20 and correct abstention to 5/6, but comparison coverage remains 0/4. The [retained tuning record](evals/answers/prompt-v2-tuning/README.md) preserves every actual statement review. The v1 failed holdout is unchanged; fresh holdout acceptance remains pending further quality remediation.

## Staged generation candidate

[ADR 0029](decisions/0029-staged-generation-candidate.md) rejects three additional 1.7B prompt iterations and stages a separately pinned 4B adapter for synthetic tuning only. The deployed v2 model/prompt/consent remain unchanged. The evaluator reuses the bounded child and validates explicit candidate identities without exposing model selection through the application API. Every rejected run and source-context review is retained in [the comparison record](evals/answers/candidate-quality.md); M4 acceptance remains ungranted.

## Larger local candidate and asset cleanup

[ADR 0030](decisions/0030-8b-evaluation-and-model-cleanup.md) records the user-requested Qwen3 8B trial and deletion of older answer-model assets on this machine. The fixed candidate evaluator advances to 8B while all historical observations remain retained. The built app uses the labeled deterministic provider because its historical 1.7B installation descriptor was removed. Meaning-search embeddings are retained; no paid provider or quality acceptance is selected.

## Generation latency preference

The user accepts slow local generation and prioritizes completed, supported answers. [ADR 0031](decisions/0031-quality-before-generation-latency.md) removes the one-minute acceptance assumption for the isolated candidate experiment, records actual elapsed time, and allows an explicit longer stalled-request guard. Cancellation, budgets and evidence-quality requirements remain. The unqualified candidate is still unavailable through the application API.

## User-selectable local models

[ADR 0032](decisions/0032-selectable-local-answer-models.md) implements the user-requested Qwen3.5 4B trial alongside retained Qwen3 8B. Installed, pinned profiles are selectable with model-specific consent and durable run identities. The built local deployment uses a one-hour stalled-run guard and matching leases. Both choices remain experimental; semantic-support and fresh-holdout acceptance remain open.

## Conditional Qwen3 8B removal

The user requested removing 8B only if Qwen3.5 4B works well enough for Fieldnotes. The [full twenty-case tuning review](evals/answers/model-qwen35-tuning/README.md) retains valid outputs and correct abstention, but comparison coverage is 3/4 against the unchanged 4/4 requirement, with additional mixed-support statements. The condition is not met; both models remain installed, with 4B still the experimental default. No inference/profile/installation change or M4 acceptance is implied.

## Qwen3.5 quotation answers

[ADR 0033](decisions/0033-qwen35-evidence-quotation-answers.md) narrows 4B to selecting immutable passages copied verbatim by the server, with explicit quotation-mode consent and labeling. The twenty-case tuning trial preserves all four comparisons and six correct abstentions. This improves source fidelity without qualifying freeform synthesis or M4 acceptance; 8B remains installed in draft mode.

## Fresh quotation holdout

[ADR 0034](decisions/0034-fresh-quotation-holdout.md) records the user-authorized fifty-case unseen quotation evaluation, frozen before inference. Exact quotations and all ten comparisons pass, but answer coverage (31/35) and correct abstention (13/15) fail the unchanged 90% gates. A question ambiguity and scenario-metadata defects are disclosed without editing the frozen set. The holdout is consumed, M4 remains open, and both installed models are unchanged.

## Optional Groq drafts

[ADR 0035](decisions/0035-optional-groq-draft-provider.md) adds an explicit local/test Groq backend using the existing worker and HTTPX, strict output structure, model-bound external consent and server-only replacement credentials. Normal local startup preserves 4B/8B; there is no automatic cloud fallback. Runtime credentials are loaded only from local secret configuration. Retention is disclosed and the hosted model alias has no weight digest. Synthetic live connectivity, source-scoped generation and lifecycle checks pass; broader quality qualification remains open.

## Groq full tuning and replacement check

The user authorized all twenty tuning cases under the unchanged Groq profile to assess replacing local answer models. [The full source-reviewed result](evals/answers/groq-tuning/README.md) passes structure, factual support and six correct abstentions but fails complete-answer coverage (11/14) and comparisons (1/4), primarily by omitting required reasons/status/qualifications. The existing rubric and corpus remain unchanged; this is tuning, not fresh acceptance. Both local answer models and separate meaning-search assets remain installed. Groq stays an experimental remote draft option; M4 is open, and next work is comparison-completeness remediation rather than model deletion.


## Groq comparison prompt follow-up

[ADR 0036](decisions/0036-groq-comparison-prompt-trials.md) records three new complete twenty-case tuning trials. [The retained comparison](evals/answers/groq-v4-tuning/README.md) improves complete answers to 13/14 and comparisons to 3/4, but the latest candidate introduces unsupported adoption/causal claims and still fails qualification. None is promoted: the app stays on v1, no fresh holdout is consumed, both local answer models and BGE remain installed, and M4 is open. Versioned internal evaluation profiles preserve old consent identities and fail closed for stale work; they add no user-facing override.


## Gemini candidate evaluation

[ADR 0037](decisions/0037-gemini-candidate-qualification.md) records the user-authorized Gemini key check. Authentication succeeds; Flash 3.8 returns HTTP 503 without retry. A separate twenty-case Flash-Lite trial has 19/20 valid outputs, 16/18 supported claims, 10/14 complete answers and 1/4 complete comparisons, failing existing quality gates. The user confirmed a free-tier account, so only synthetic evidence was sent. Gemini remains evaluation-only; no private-library transfer, provider switch, fresh acceptance or local-model removal follows. [The report](evals/answers/gemini-tuning/README.md) distinguishes account data-use limits, availability and quality. M4 remains open.


## Functional completion with the accepted Groq baseline

The user accepted current deployed Groq performance for experimental development and requested completion of all remaining functional areas instead of further model benchmarking. [The delivered lifecycle slice](docs/23-functional-completion.md) adds owner-authorized durable exports, expiring/revocable downloads, whole workspace/account erasure, accurate settings/usage and a generation pause through the existing worker and stack. No new dependencies, failed-profile promotion, account/billing change or live model evaluation is required. AI quality, hosted operation and backup/restore acceptance remain release gates.


## Cloud-only local showcase

The user requested a populated demonstration library and removal of installed local AI models. Built startup now defaults to Groq with embeddings off and honest keyword fallback; Qwen/BGE weights and profiles were removed from this machine. Optional local adapters remain available only through explicit setup/selection. The additive [fictional research library](examples/showcase/README.md) uses ordinary authorized APIs and optional actual Groq calls with synthetic evidence, preserving existing material and provenance. No online embedding provider is silently chosen.


## Password access and individual provider keys

[ADR 0038](decisions/0038-password-invitations-and-user-keys.md) records the requested password sign-in, owner-managed email invitations, isolated expiring previews and per-account encrypted Groq credentials. The owner email is `hamzaafzal.dev@gmail.com`. The built local deployment disables password-free local admission and shared-key fallback while preserving the owner’s research library. Sidebar controls remain reachable on short screens, and disabled controls no longer advertise a loading cursor.
