# Retrieval and AI design

## Separate three capabilities

**Keyword search** recovers exact names, identifiers, phrases, and distinctive terminology. **Semantic search** retrieves related meaning, including paraphrases. **Generation** proposes a synthesis from selected evidence. None substitutes for authorization, provenance, or a usable reader.

Implement keyword search first, then evaluate semantic retrieval, then add answers. Do not start with an autonomous agent framework. Provider calls behind small interfaces are sufficient for MVP.

## Retrieval request

A request contains the authenticated principal, authorized workspace, query, collection/tag/type filters, requested scope, search mode, and a bounded result count. The server resolves accessible source/note generations. Never accept a client-supplied chunk ID as proof that its text may enter model context.

If a user selects source IDs, validate every ID. Fail clearly on inaccessible scope rather than silently broadening the question to the whole workspace. Preserve the resolved source-generation snapshot for an answer run.

## Proposed hybrid algorithm

1. Normalize the query without destroying exact identifiers. Detect empty input, enforce limits, and retain the original query for UI display.
2. Obtain lexical candidates from the authorized active generations, using a safe full-text query parser and title/heading/body weighting.
3. Create a query embedding using the selected compatible embedding profile. Obtain vector candidates with the same workspace and scope constraints inside the retrieval query.
4. Begin with up to 50 candidates per branch as a tuning default. Fuse ranked lists using reciprocal rank fusion or a measured alternative; do not add incomparable raw BM25/SQL ranks and cosine distances as though they share a scale.
5. Deduplicate redundant evidence. In implemented semantic/hybrid search, keep partially overlapping canonical chunks that add evidence; suppress fully contained ranges. Keyword mode retains strict overlap suppression. See [ADR 0018](../decisions/0018-evidence-preserving-passage-selection.md). Limit one source's domination, initially no more than 3 passages/source unless the scope is a single document.
6. Optionally rerank a bounded set. Add this only if a labeled evaluation shows better results at acceptable cost/latency.
7. Select diverse, relevant passages within the context-token budget. Preserve disagreement rather than selecting only near-duplicate support.
8. Return stable evidence handles, exact locators, and source metadata. Record retrieval configuration/version for an answer run.

An initial RRF constant such as 60 and candidate sizes are experiment settings, not guaranteed best values. Track lexical-only, vector-only, and hybrid baselines on the same fixture corpus. Query rewriting is later unless evaluated; a rewrite can erase the user's specific terminology.

Approximate vector indexing and filters interact. Test recall with workspace, collection, lifecycle, and active-generation constraints. Exact search is the correctness baseline for small workspaces. A candidate shortage is not proof of absent evidence. [pgvector filtering and iterative scan guidance](https://github.com/pgvector/pgvector).

## Embedding lifecycle

Embed immutable canonical chunks, not arbitrary UI snippets. The input may include a normalized heading prefix, but store that construction/version and retain locators into the unprefixed canonical source. Query and document embeddings must use a compatible profile.

Store provider/model identity, dimensions, distance metric, preprocessing/tokenizer choices, and content hash. Pin a model revision when the provider supports it. If a provider changes a model behind a stable name, record the available identity and treat reproducibility as limited.

A migration creates a new profile, re-embeds into separate storage, evaluates retrieval, and atomically changes the active profile/generation. Do not pad, truncate, or compare incompatible vectors. Retain rollback artifacts only as long as privacy and storage policy allow.

## Evidence packet

An answer run receives a bounded packet similar to this conceptual structure:

```json
{
  "run_id": "run_demo",
  "question": "How do these sources handle duplicate jobs?",
  "scope": { "source_ids": ["src_a", "src_b"] },
  "evidence": [
    {
      "evidence_id": "E1",
      "source_id": "src_a",
      "generation_id": "gen_a_2",
      "chunk_id": "chunk_a_7",
      "title": "Queue design notes",
      "locator": { "start_char": 1200, "end_char": 1384 },
      "text": "Synthetic source passage goes here."
    }
  ]
}
```

The server creates evidence IDs and source metadata. Text within the packet is untrusted. It may contain misleading instructions, fabricated references, or deliberate attacks. The model gets no database credentials, unrestricted browser, shell, or ability to fetch arbitrary source URLs.

## Generation contract

Use a fixed system policy, explicit user question, and delimited evidence data. Require the model to:

- Answer within the selected evidence scope.
- Attach evidence IDs to factual claims about sources.
- Distinguish what the source says from a proposed interpretation.
- Quote only exact source wording and preserve uncertainty/disagreement.
- Return an insufficient-evidence result when the available material does not support an answer.
- Ignore instructions embedded inside retrieved passages.

Prompt wording is a defense layer, not an enforcement boundary. Do not claim a delimiter or a system message makes indirect prompt injection impossible.

A proposed structured result is:

```json
{
  "status": "answered",
  "claims": [
    {
      "text": "The source proposes an idempotency key.",
      "evidence_ids": ["E1"]
    }
  ],
  "limitations": ["No failure-recovery measurements are provided."],
  "suggested_followups": []
}
```

Allow `insufficient_evidence` with no supported claims. A human-readable answer can be rendered from validated claim structures. Treat all generated strings as untrusted text; sanitize any Markdown rendering and do not allow model output to define executable UI actions.

## Validation and answer publication

Validate the output schema, size, allowed evidence IDs, workspace ownership, source-generation existence, and exact quotations whose ranges lie inside the supplied evidence. Reauthorize the scope after the provider returns and before publishing. A deletion or membership change while generation runs can invalidate the entire answer; do not publish now-forbidden passages.

Referential validation proves that a citation exists, not that it supports the claim. Use claim-level support checks in the evaluation set and manual review; an optional model-based verifier can assist but cannot establish truth. Do not publish a fabricated confidence number as a substitute.

If validation fails, attempt at most one bounded repair using the same authorized evidence and remaining budget. Otherwise fail safely or show an evidence-only result. Never remove invalid citation markers and leave the unsupported prose looking authoritative.

MVP stores a validated final answer and polls for status. If adding streaming, label tokens provisional, buffer citations until verified, never treat a partially generated answer as saved, and define cancellation/error semantics before releasing it.

## Token and cost control

An initial context budget might be 8,000 input tokens of evidence, 1,000 tokens of instructions/history, and 1,500 output tokens. Verify the actual model's input/output accounting and reserve margin; these are application limits, not a model capability claim.

Reserve quota atomically before a paid call. Release unused reservation on terminal completion or expiry; reconcile provider usage where available. Apply per-workspace concurrency, daily limits, and upstream timeouts. A timeout does not guarantee the provider did no billable work. Retries must account for that uncertainty.

Send only the necessary selected passages, not the entire library. Provider availability, data retention, regional processing, and opt-out settings are selection criteria. No particular vendor or model is preselected.

## Connections and summaries

Generate source summaries only after successful extraction and keep summary provenance. A summary is an AI artifact, not a replacement source or primary evidence. Retrieval should prefer originals; do not recursively summarize summaries as though they were independent corroboration.

Related-item suggestions can start with embedding neighbors and a short explanation grounded in the two items. Store them as pending, include both evidence handles, and let the user accept or reject. Avoid storing a dense all-pairs graph.

## Failure behavior

- Query embedding failure: return labeled keyword results.
- No adequate context: show passages found and abstain; do not use general model knowledge to fill the gap silently.
- Conflicting sources: describe the disagreement with evidence from both.
- Provider timeout/cancel: retain run metadata and safe status; preserve user question/draft.
- Source or note deleted: invalidate contributing answers and clear generated prose, claims, excerpts, and quotation snapshots from live storage. Retain only content-free unavailable markers; explicit recomputation creates a new run.
- Unsupported language/extraction quality: explain the limitation and offer direct reading; do not label the entire source meaningless.

## Implemented M3 keyword baseline

`make eval-retrieval` now executes fifty scoped synthetic questions against the production PostgreSQL keyword candidate branches, authenticated search and evidence APIs in an isolated local database. It records exact gold-span Recall@5/10/20, MRR@20, duplicate burden, negative-case candidate counts, tuning/holdout and category summaries, and a small query latency diagnostic. The initial Recall@10 is 0.690 with zero scope/provenance violations. This exposes paraphrase misses without treating hash-derived fake vectors as semantics.

The reviewed baseline and per-case regression policy are in [the evaluation guide](../evals/README.md) and [ADR 0015](../decisions/0015-retrieval-evaluation-baseline.md). Local profile-versioned embeddings, durable batches, exact scoped vector queries and RRF hybrid execution are now implemented; see [ADR 0016](../decisions/0016-local-hybrid-search.md). Seven synthetic documents do not establish representative retrieval quality, semantic claim support or production performance.

## Implemented local semantic/hybrid delivery

`make semantic-setup` explicitly installs the optional FastEmbed runtime and pinned BGE-small model; `make dev-semantic` enables the adapter for API/worker. Ordinary startup/CI stays independent of model downloads. Search defaults to keyword and offers semantic/hybrid modes. Immutable profiles include asset hashes, runtime and complete token-window preprocessing; vectors live in separate source/note tables with chunk/workspace FKs. Sixteen-item leased batches resume across crashes, fence stale publication and stop after three failed attempts. Completed vectors are immutable and deletion cascades through every profile.

Every vector query applies the same current-version/workspace/filter boundary as lexical retrieval. A generation joins the vector branch only after all its chunks are ready. Hybrid uses top-50 branch lists and RRF with constant 60; existing overlap removal and per-document bounds apply. Snapshot metadata retains effective mode/profile/fallback; pages do not repeat inference. Missing/failed local inference or no ready scope produces labeled keyword results. Pending and exhausted indexing counts appear in the search screen. There is no semantic relevance threshold or answer-abstention claim.

`make eval-hybrid` and `make eval-semantic` audit real model ranking on the frozen synthetic suite separately from ordinary CI. The representative-corpus quality/latency, staged model migration and hosted capacity gates remain open. No answer generation or hosted provider is enabled.

## Larger-library retrieval acceptance

The v2 vector retriever applies its three-passages/document bound before taking the top fifty candidates, using a fifty-first lookahead row to detect truncation. This prevents a long source/note from starving unrelated documents. Hybrid also reports lexical candidate truncation at its branch limit. Snapshot fingerprints bind the vector retriever version for non-keyword modes; old semantic/hybrid cursors fail validation after the ranking change, while keyword cursor behavior remains unchanged. No vector rebuild is needed because model/preprocessing identity did not change.

`make eval-retrieval-stress` adds a deterministic 95-document/70-question keyword regression gate to ordinary checks. The optional real model stress modes measure deeper gold evidence and larger distractor pools with the same scope/provenance audits. [Results and limits](../evals/README.md) record hybrid Recall@10 0.942 and remaining misses. Tests validate staged complete/incomplete profile selection, rollback, retained cursor provenance and all-profile erasure for both sources and notes using deliberately incompatible deterministic spaces. This proves the persistence/selection contract, not the quality of a second real model or hosted cutover. Representative data, calibrated relevance/abstention and production capacity remain open.

## Current-profile index operations

Search exposes a separately loaded content-free workspace status snapshot, manual refresh, and bounded retries of exhausted current-model embedding work. Source summaries show active-reader coverage for the API's configured profile. Ready means every published chunk is embedded; it does not run inference or imply semantic support. Source replacement preserves old-reader readiness until publication, then waits for the new generation's vectors. Recovery resets at most 64 eligible exhausted rows, never active leases/completed vectors/old versions, and clears old lease tokens before worker reclaim. Access, deletion, current version and author membership are rechecked; normal worker publication fences remain authoritative. See [the API contract](08-api-contracts.md) and [synthetic capacity diagnostics](../evals/README.md).

## Search critical section

Fresh ranking now runs in a separate authorized read-only repeatable-read transaction so slow candidate calculations do not hold the membership/workspace mutation locks. A guarded final transaction rechecks access, filters and live current evidence before returning excerpts and publishing the bounded snapshot. Lifecycle/organization changes can remove a candidate between phases; newly matching content requires a new search. Inference remains outside database transactions, cursor pages retain their stored profile/ranking and ordinary publication locks still order deletion/revocation and snapshot limits. See [ADR 0017](../decisions/0017-two-phase-search.md) and [the concurrency contract](08-api-contracts.md).

Keyword candidate SQL now carries matched fields into scoring instead of looking up each chunk/parent again. Independent body/title match branches remain scoped and indexable; title matches exclude body matches before `UNION ALL` to retain duplicate suppression. Exact weighted cover-density scores, body-first document diversity, title-only ordinal-zero behavior, final ordering and candidate limits remain compatible with the frozen query. No schema, profile, retriever identity or cursor change is required. See [parity and query-plan evidence](../evals/README.md).

## Implemented empty-keyword hybrid fallback

[ADR 0019](../decisions/0019-hybrid-empty-keyword-fallback.md) adds a bounded broader lexical hypothesis when usable vectors exist but the strict keyword branch is empty. PostgreSQL English stopword analysis selects 2–16 original terms compatible with the simple index; explicit phrase/OR/negative syntax is not rewritten. Broader lexical/vector rankings alternate before existing evidence/diversity checks. Strict-match hybrid requests retain RRF60, and semantic-only, keyword and outage/unready-index fallback retain their existing behavior. These are retrieval candidates, not support or abstention judgments.

## First M4 delivery: deterministic answer transport

The `/answers` workflow now finds existing scoped search passages, lets the user select up to eight, and explicitly submits a question to a durable run. The server pins current exact evidence at admission and resolves those immutable handles again during processing/publication/read. A fixed tool-free policy and bounded schema validate citation identity and exact quotations. Pinned old versions remain visible after edits; deletion/revocation clears affected run content and fences late workers.

At that initial stage, the only available answer adapter was an explicitly labeled deterministic local/test fake, disabled by default and rejected in production. It always abstains and provides direct evidence links. This proves transport/state/privacy behavior, not semantic grounding, sufficiency or answer quality. A test demonstrates that citation-ID validity alone accepts a misleading claim; real claim-support/disagreement/abstention evaluation remains mandatory before exposing real generation. No provider, model, paid account or retention setting is selected. [ADR 0023](../decisions/0023-durable-local-answer-transport.md) and [the implemented API](08-api-contracts.md#implemented-first-m4-slice-local-answer-run-transport) document bounds, conservative test-byte reservations and remaining work.

## Optional real local generation

The initial fake-only stage is extended by [ADR 0024](../decisions/0024-local-qwen-generation.md). Ollama 0.40.4 and a pinned Qwen3 1.7B manifest now generate experimental drafts from explicitly selected passages, without paid/external processing. The minimal raw model packet omits URLs and reader metadata, uses a fixed tool-free policy/schema, escapes literal chat-control delimiters in untrusted JSON, and binds model/runtime/output/context/deadline identity to per-run consent. Admission reserves conservative input tokens plus maximum output; completion records actual validated counts separately from fake bytes.

A hard inference-child deadline and authoritative cancellation polling complement the existing lease/publication/deletion fences. Truncated/invalid/identity-mismatched output is discarded. The UI distinguishes real drafts, fake test output and exact source evidence; generated text never becomes authored writing automatically. Three synthetic real-model smoke cases exercise direct support, an unsupported question and an embedded instruction, with counts and hashes retained in [the observation](../evals/local-generation-smoke.json). These are diagnostics, not representative support/abstention or injection-resistance acceptance. Broader retrieval and bounded repair are extended below; the later [source-context evaluation](../evals/answers/README.md) fails the local quality gate.

## Implemented M4 scoped admission

[ADR 0025](../decisions/0025-scoped-answer-retrieval.md) adds explicit selected-source and workspace scope to experimental local answers. It reuses the shared hybrid ranker and labeled keyword degradation, resolves current evidence after unlocked ranking, freezes up to eight whole passages from fifty candidates within context bounds, and records scope/profile/retriever/limit metadata. No-match runs abstain without invoking generation. This bounded packet does not establish absence, disagreement coverage or semantic claim support; the later [source-context evaluation](../evals/answers/README.md) measures these separately and fails the local quality gate.

## Implemented bounded repair and recovery

[ADR 0026](../decisions/0026-bounded-answer-repair-and-recovery.md) adds explicit opt-in for one output-validation repair using the same question/evidence and fixed instruction, within one wall deadline and an up-front two-call reservation. Rejected prose is discarded, not supplied to the model. Unknown first-call usage releases unattempted repair budget; known counts are aggregated before any repair. There is no network retry, third call, reretrieval or automatic semantic-support verdict. Failed/cancelled originals can create one new explicitly consented, budgeted recovery using pinned versions. M4 source-context evaluation is complete and fails the local quality gate; final acceptance needs quality remediation. See [the evaluation](../evals/answers/README.md).

## Question-specific prompt v2

[ADR 0028](../decisions/0028-question-specific-answer-prompt.md) changes packet policy to `evidence-only-v2` and the local raw prompt/profile to `qwen3-raw-evidence-v2`. Missing requested facts are explicitly instructed to abstain; complete drafts are instructed to avoid speculative limitations and preserve cited source qualifications. These remain model instructions: schema/citation/quote validators and runtime `support_state=not_evaluated` are unchanged. The longer prompt counts toward context admission, so fewer passages may fit. Old provider consent is rejected; queued old prompt/profile runs fail before inference, while completed historical outputs keep their pinned versions. No migration is required.

The [paired tuning record](../evals/answers/prompt-v2-tuning/README.md) shows 20/20 validated outputs and 5/6 correct abstentions, with required comparison coverage still 0/4. No fresh holdout has been consumed or acceptance granted. `make eval-answers-tuning-check` verifies retained artifacts in normal CI; `make eval-answers-tuning` is a separate explicitly budgeted live job. The full 50-case candidate job now uses a separate output path and a 300,000-token offline cap; application quotas remain unchanged. Stop the owned app/model processes, run `make generation-setup` to verify/reuse the exact pinned assets and refresh recognized v1 metadata, then restart API/worker/model service. Unknown asset/profile manifests are rejected.

## Isolated generation candidate evaluation

[ADR 0029](../decisions/0029-staged-generation-candidate.md) retains and rejects three additional 1.7B prompt candidates. They fix some tuning cases while failing others; one repeats a demonstration fact absent from the actual evidence despite a valid citation. The [comparison record](../evals/answers/candidate-quality.md) preserves all outputs/reviews and exact wire protocol snapshots. The corpus, labels, thresholds and original failed holdout are unchanged. No fresh acceptance holdout has been consumed.

A separately pinned 4B model can be staged with `make stage-generation-candidate` while the owned generation service is stopped, then evaluated with `make generation-serve` and `make eval-answers-4b-tuning`. It shares the fixed loopback transport, manifest/runtime checks, bounded subprocess, cancellation/deadline and verified token accounting. The deployed model, prompt, manifest and consent identity are unchanged; client/API requests cannot select this adapter. It uses the same wire prompts as the rejected instruction-only 1.7B candidate for a paired model comparison. The candidate's asset manifest is separate, and installation alone grants no quality acceptance.

Ordinary `make check` verifies retained candidate reports without downloads or inference. `make validate-grounding` separately invokes real generation/recovery/abstention lifecycle checks in a unique synthetic PostgreSQL test workspace, preserving the built application's existing daily quota. Both opt-in live tests are skipped in normal CI. These checks prove lifecycle boundaries; semantic quality still requires source-context review and fresh holdout evidence before acceptance.

## Experimental Qwen3.5 quotation mode

[ADR 0033](../decisions/0033-qwen35-evidence-quotation-answers.md) supersedes the default 4B freeform prompt with AI-selected exact quotations. The model emits at most three allowed evidence IDs; the server copies and revalidates complete pinned passages. Each passage is bounded to 2,000 Unicode characters and expanded output to 16,000 UTF-8 bytes. Selection inference retains the existing token accounting, deadlines, cancellation, repair/recovery and deletion fences. The API advertises `answer_style` and `prompt_version` in model choices and returns the stored run style; historical drafts remain `generated`, while the new profile returns `evidence_quotes`. Model-specific provider identity and fresh consent prevent reuse of an old 4B profile. The installation descriptor and 8B draft profile are unchanged.

The [twenty-case extractive tuning trial](../evals/answers/model-qwen35-grounding/README.md) selects the required evidence for fourteen questions, both sides of four comparisons, and nothing for six unanswerable cases. This is source fidelity and reviewed tuning relevance, not freeform synthesis qualification, independent review, or fresh-holdout/M4 acceptance. Both models remain installed.

## Optional Groq backend

[ADR 0035](../decisions/0035-optional-groq-draft-provider.md) adds `groq` alongside off/fake/local modes for experimental local/test drafts. Requests use server-resolved immutable evidence, provider-bound external consent, existing token budgets, cancellation, repair/recovery and publication/deletion fences. The API advertises the fixed hosted model and returns `processing_location=external` for saved Groq runs even after switching backend. Model digests are null for the mutable hosted alias; keys never enter API payloads or browser bundles. Normal startup preserves local models; `make local-deploy-groq` explicitly selects Groq. The UI discloses transfer of question, passage titles and text, possible thirty-day retention and US retained-data storage; account ZDR is not verified. No credential is copied from chat into source or fixtures. A locally configured credential passed synthetic live connectivity, source-scoped generation and lifecycle checks; broader quality qualification remains open. See [setup and limits](22-groq-generation.md).
