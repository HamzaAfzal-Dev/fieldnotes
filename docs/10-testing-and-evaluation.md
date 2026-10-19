# Testing, evaluation, and acceptance gates

## Test strategy

Test domain invariants with unit tests, persistence boundaries with integration tests against the actual database/vector extension, API behavior with contract tests, and user workflows in a browser. Use deterministic provider fakes in the ordinary CI pipeline; live provider evaluation is separately authorized, budgeted, and never required for editing a note.

An in-memory database or mocked repository cannot establish PostgreSQL transaction, RLS, vector, or query-plan behavior. Fixtures should include at least two workspaces and malicious content from the beginning.

## Layered test inventory

| Layer                      | Examples                                                                                                                  |
| -------------------------- | ------------------------------------------------------------------------------------------------------------------------- |
| Pure unit                  | Code-point offset conversion, canonicalization, range validation, chunk boundaries, typed error mapping, quota arithmetic |
| DB integration             | Composite constraints, active-generation filtering, leased jobs, note compare-and-set, usage reservation races            |
| Object storage integration | Unauthorized download denial, orphan cleanup, deletion, export expiry                                                     |
| Parser integration         | Multi-page PDF, scan-only detection, encrypted/corrupt files, deadlines, Unicode, table caveats                           |
| API contract               | Validation, status/error shapes, pagination binding, idempotency replay, CSRF/preconditions                               |
| Browser                    | Capture, save/conflict, search/evidence navigation, keyboard operation, reduced motion, narrow layouts                    |
| Adversarial                | Cross-tenant access, prompt injection, unsafe HTML, delete/retry race, oversized input                                    |
| Operational                | Restore, deletion-ledger replay, graceful shutdown, expired-lease recovery, provider outage                               |

## Retrieval evaluation set

The included [synthetic corpus](../examples/README.md) is a starter sanity check, not enough to establish real-world quality. Build a manually labeled evaluation set from material you have permission to use. Begin with at least 50 questions covering exact wording, paraphrase, entity names, code identifiers, disagreement, no-answer cases, and mixed-note/source scope.

Separate tuning and holdout questions. Keep question text, relevant source/version IDs, relevant spans/chunks, allowed scope, expected abstention, and adjudication notes. Version the corpus, chunker, embedding profile, retriever, and relevance labels together.

Metrics:

- Recall@k: whether relevant evidence is retrieved, reported at 5/10/20 as useful.
- MRR or nDCG: whether useful evidence appears early; relevance labels need consistent definitions.
- Scope leakage: any out-of-scope/other-workspace candidate is a failure, not a quality tradeoff.
- Duplicate burden: overlapping near-identical passages occupying the answer budget.
- No-answer false support: how often unrelated passages produce an answer instead of abstention.
- Query latency and embedding cost by mode and corpus-size bucket.

Proposed initial target on the chosen labeled set: Recall@10 at least 0.85 with no security leakage. This is a project gate to tune with evidence, not an expected benchmark result. Report lexical/vector/hybrid separately; a new model is not accepted merely because its answers sound better.

## Generation evaluation

Score factual claims against the actual cited passages. Track valid citation references, quotation accuracy, supported-claim proportion, missing citations, handling of disagreement, and abstention on unanswerable prompts. Source truth is a separate question from faithful reporting of that source.

Proposed gates: 100% of emitted citation IDs resolve to authorized evidence; 100% of quoted spans match canonical text under the chosen policy; at least 90% of factual claims supported in a manually reviewed sample; at least 90% correct abstention on the deliberately unanswerable set. Report sample sizes and failure examples. A small sample does not justify a product-wide accuracy claim.

Model-based judges may assist evaluation, but manual adjudication of a representative sample remains required. Keep evaluator instructions separate from retrieved source instructions and check judge disagreements. Use paired comparisons when changing a prompt/model/profile so corpus changes do not confound the result.

## Fault-injection scenarios

1. Kill a worker after storing 30% of embeddings; retry must not publish a partial generation or duplicate all costs unnecessarily.
2. Let a lease expire, then allow the old worker to finish; old completion must be rejected.
3. Delete the source while a provider call is in flight; no late searchable content or private answer can appear. Previously completed answers that used it lose prose, claim text, and evidence snapshots as well as citation access.
4. Replace a source revision during extraction; only the intended current generation may become active.
5. Edit the same note in two tabs; preserve the losing draft and show a resolvable conflict.
6. Remove workspace membership during export/answer generation; downloads/publication must deny now-invalid access.
7. Lose a provider response after billing may have occurred; bound retries and make accounting uncertainty visible operationally.
8. Restore a backup containing deleted content; replay tombstones before enabling user access.
9. Exhaust an AI budget with two simultaneous requests; only valid reservations proceed.
10. Run with every AI provider unavailable; manual note/reader/keyword workflows still work.

## Security and browser coverage

For each entity family, attempt another workspace's IDs on read, write, list, job, citation, download, search, export, and delete paths. Test both application authorization and the intended DB role. Include stale caches, invalid signed URLs, and cursor manipulation.

Browser workflows cover Chromium, Firefox, and WebKit where supported by CI. Perform at least one physical mobile-device and one screen-reader check before a broader release. Test representative widths 360, 390, 768, 1024, and 1440 px, short viewports, 200% zoom, keyboard-only flows, and OS reduced-motion preference.

## Proposed performance envelope

Use a documented representative corpus, initially 10,000 chunks/workspace and 100,000 total, with a small concurrent-user load. Proposed targets: keyword search p95 below 750 ms, hybrid retrieval p95 below 1.5 seconds excluding generation, note-save API p95 below 500 ms under normal conditions, and ordinary text-source ingestion under 60 seconds when providers are healthy. Record region, hardware, payload sizes, concurrency, and cold/warm behavior. Revisit these budgets after measurement.

Generation latency and parsing time vary materially by provider and document. Report time to readable, time to lexical search, time to hybrid search, and time to validated answer separately. Avoid turning a nominal “average” into a promise.

## Requirements traceability

| Requirement | Minimum proof                                                 |
| ----------- | ------------------------------------------------------------- |
| FN-01       | API/DB cross-workspace denial suite                           |
| FN-02       | Format fixtures and upload/extraction fault tests             |
| FN-03       | Reader locator/version navigation tests                       |
| FN-04       | Save acknowledgment and conflict browser/API tests            |
| FN-05       | Scoped organization and non-destructive removal tests         |
| FN-06       | Exact phrase/entity retrieval and filter tests                |
| FN-07       | Labeled recall comparison and degraded-mode test              |
| FN-08       | Exact quote/Unicode anchoring and version-change test         |
| FN-09       | Citation integrity, claim support, abstention, cancellation   |
| FN-10       | Cross-workspace link rejection and explicit acceptance        |
| FN-11       | Export manifest/hash verification and expiry tests            |
| FN-12       | Tombstone, late-job rejection, artifact purge, restore replay |
| FN-13       | Concurrent quota reservation and provider-consent tests       |

## CI and release gate

Pull requests run formatting, lint, type checks, unit/integration tests, schema/migration checks, deterministic retrieval tests, browser smoke tests, and client-secret scanning. Keep paid live-provider tests separate and require explicit credentials/budgets for them.

A release candidate additionally passes the fixed evaluation set, security gate, backup restore, deletion replay, browser accessibility review, and actual production build. If a gate is intentionally deferred, keep the deployment private and record the limitation; do not describe the unmet requirement as complete.

## Implemented deterministic retrieval gate

The first M3 slice adds `make eval-retrieval`, also run by `make check` and its existing CI workflow. [The evaluation guide](../evals/README.md) describes fifty synthetic tuning/holdout questions over five imported sources and two authored notes, exact span-level scoring, candidate/final workspace/filter audits, provenance validation, isolated PostgreSQL creation/cleanup and the reviewed per-case baseline. `test_retrieval_evaluation.py` tests arithmetic/negative denominators, invalid labels/paths/hashes, quality regression, owner/remote guards, real app-role queries, injected candidate leakage and persisted text corruption.

Initial keyword gold-span Recall@10 is 0.690 and MRR@20 is 0.679 across 42 answerable questions; 8 negative questions returned no candidates. This is not a semantic-model result, answer support/abstention evaluation, representative-corpus pass or production performance benchmark. The local embedding/profile lifecycle tests and opt-in real FastEmbed comparisons are now implemented by [ADR 0016](../decisions/0016-local-hybrid-search.md); representative quality and hosted capacity remain M3 gates.

The local hybrid slice adds real PostgreSQL tests for complete-generation readiness, profile separation, immutable vectors, claim/lease expiry, duplicate/stale deliveries, bounded failures, pre-inference scope validation, raw vector tenant/filter predicates, revision/membership/deletion publication fences, artifact cascade cleanup and stable cursor metadata. Browser checks cover native search-mode controls, keyword fallback, preserved mode, mobile reflow and axe scans. The real local model comparison remains outside ordinary CI and records both candidate and final evidence audits; see [evaluation results and limits](../evals/README.md).

The larger synthetic suite adds 95 documents and seventy questions without changing the starter fixtures. `make check` runs both per-case keyword baselines; real semantic/hybrid stress runs remain explicit opt-ins. The runner scores the first twenty returned passages while independently auditing all bounded raw candidates. Corpus dimensions and bounded-query counts distinguish genuine larger-pool evaluation from small-corpus recall saturation. Tests force one document to outrank more than fifty independent chunks, verify diversity before the branch limit and stable truncation/page metadata, and exercise staged profile selection, rollback, preserved cursors and erasure across profiles for sources/notes. See [the evaluation guide](../evals/README.md) for measured misses and remaining representative/capacity gates.

## Index operations and capacity diagnostics

Real PostgreSQL HTTP/worker tests cover current-profile source/status completeness, partial generations, profile conflicts, active third-attempt leases, bounded durable retries/replays, stale completion rejection, replacement publication, deleted/revised parents and revoked actors/authors. Browser workflows cover independent/offline status, model-conflict/lost-response refresh requirements, queued-versus-completed wording, axe and 320 px reflow. Browser retry responses are presentation fixtures; mutation/lifecycle acceptance comes from the real persistence tests.

`make bench-retrieval` now exercises the planned 10,000 chunks/workspace and 100,000 total as an opt-in synthetic database/API diagnostic. A 200-chunk smoke version runs in ordinary tests. The probe keeps deterministic fake vectors test-only, authenticates requests, audits returned scope and exact evidence, and cleans its isolated database/originals. It excludes inference and network/browser overhead, uses repetitive text and tied vectors, and runs sequential warm-cache requests. See [evaluation notes](../evals/README.md) for measurements and workload details. It does not close the representative-data, concurrent-user, cold-start, model-inference or hosted capacity gates above.

The opt-in `make bench-retrieval-load` adds four concurrent authenticated tabs to the capacity corpus: three reader/search workflows and one revision-protected note editor, first sharing a workspace and then spread across workspaces. It measures search, evidence, source reading, save and saved-note reads separately, verifies exact immutable evidence and durable Unicode drafts, rejects stale saves and inaccessible workspace/source scope, and aborts all waiting participants after an audit failure. A small mixed-load/failure/bounds version runs in ordinary PostgreSQL tests. See [the workload and measurements](../evals/README.md). Hardware-dependent timing budgets are reported rather than enforced in CI; this in-process synthetic burst workload excludes model inference, network/browser overhead and background indexing.

Search concurrency tests now pause real candidate queries and verify that saves, source deletion/cleanup, replacement publication, access revocation and organization changes can finish while ranking remains open. Publication rechecks current versions, live labels/assignments, workspace membership and session expiry. Independent tests prove repeatable-read coherence across branches, retained final membership/workspace locks, the twenty-snapshot bound under simultaneous requests and rollback/pool recovery after ranking/final-evidence deadlines. The follow-up capacity run met save/hybrid timing budgets but still missed the concurrent keyword target; see [the measured rerun](../evals/README.md) and [ADR 0017](../decisions/0017-two-phase-search.md).

Keyword query optimization now has an exact legacy-query oracle, separate from recall/MRR baselines. It compares full raw candidate records and ordering across both source/note branches, all seventy frozen stress cases, and seven additional syntax/Unicode/empty queries, with explicit body/title overlap, title-only and later-chunk fixtures. The optional capacity `--plans` flag records sanitized node/timing/buffer metadata after request measurements; tests cover real plan collection and exclusion of private expressions from summaries. See [query-plan diagnostics](../evals/README.md).

## Licensed public research sample

The evaluator also supports a separately versioned non-synthetic corpus of pinned public technical documents, with complete upstream licenses and SHA-256 attribution. Ordinary tests validate source/license integrity, paths, immutable URLs, typed origin/schema, gold scope and baseline-adoption refusal, then exercise all fifty keyword cases through real PostgreSQL/search/evidence APIs. Optional semantic/hybrid runs use the installed local model and the same fixed labels. [The corpus guide](../evals/public/README.md) records measured quality and limits. Labels are agent-authored, not independently adjudicated; no representative acceptance, parser fidelity, answer support or production latency claim follows. Existing synthetic baseline identities are unchanged.

## Empty-keyword hybrid fallback checks

PostgreSQL tests exercise source/note evidence absent from the vector top-three pool, strict-empty hybrid interleaving, native keyword behavior, semantic-only and disabled/unready/failed-model fallback, explicit syntax/token bounds, original Unicode terms, workspace/type/source/collection/tag filters, immutable proof text, stable pages and deletion/revision/revocation during the added branch. The evaluator audits broader raw candidates independently. The capacity harness adds a verified strict-empty `hybrid_rescue` scenario while retaining fake-vector labeling and exact scope/evidence audits. See [ADR 0019](../decisions/0019-hybrid-empty-keyword-fallback.md) and [measured quality/tradeoffs](../evals/public/README.md).

## User-selected local M3 acceptance

The user selected Codex source/context review and this machine as the local deployment target. [ADR 0022](../decisions/0022-agent-reviewed-local-m3-acceptance.md) records the narrower local acceptance, preserving independent-human and hosted/private-beta limitations. Every fixed public case has a rationale and scoped evidence/negative judgment in the [agent review](../evals/public/agent-review.json); no label or threshold was changed. Tests bind the review to exact corpus/case digests and permitted context, and explicitly reject treating it as independent human adjudication. Such structural tests do not themselves prove semantic support.

The built local deployment uses Node/Caddy/API/worker with a separate persistent database. Its browser acceptance test verifies auth boundaries, same-origin enforcement, durable Unicode saves/reload, real local meaning indexing and exact evidence. A managed restart preserves session/revision/conflict behavior. The real-model load probe optionally adds the same compiled frontend/gateway using a disposable API/database and records the actual built artifact hash; local budgets pass for the declared twenty-round workload. Larger combined real-model scale, cold/remote behavior and broad human/domain acceptance remain M5 release evidence; see [local M3 acceptance](19-m3-acceptance.md) and [the deployment record](../evals/local-deployment-acceptance.json).


## First M4 answer transport checks

Ordinary CI now exercises answer admission and private polling/history against PostgreSQL using the non-owner application role. The focused suite covers scoped server-resolved evidence, immutable source/note identity, Unicode byte/context limits, explicit consent, backend/configuration guards, same-key replay and conflicting payloads, concurrent reservations, queued/running cancellation, expired leases without retry, deletion/revocation during a provider call, erasure of completed generated test prose, and rejection of late publication. Test-only injected output covers unknown citation IDs, inexact quotations, invalid status/schema/tool fields and oversized output; no such injection is exposed through HTTP. A deliberate misleading-claim witness demonstrates that valid IDs are not semantic grounding. The only exposed fake always abstains; its negative outcome is not an answer-quality metric.

`UV_NO_SYNC=1 sh scripts/e2e.sh tests/e2e/answers.spec.ts --project chromium` covers explicit passage selection/consent, durable reload, worker processing, exact evidence navigation, content clearing after deletion, lost-response retry without another reservation, cancellation, Axe checks and 320 px reflow. The compiled deployment check additionally drives the actual shared worker at `http://localhost:5183/answers`. Browser fixtures remain synthetic; transient requests stay in memory, traces are disabled, and screenshots are local ignored test artifacts. Real provider/model, token/cost/deadline handling, repair, semantic support/disagreement/abstention and final M4 acceptance remain unimplemented; see [ADR 0023](../decisions/0023-durable-local-answer-transport.md).

## Real local generation checks

Ordinary tests for the optional Ollama adapter use synthetic HTTPX transports and short-lived Python child processes. They verify fixed loopback/model/runtime pinning, minimized raw prompts/control-token escaping, bounded outputs/counts, no tool/URL execution path, hard deadlines/cancellation with process reaping, provider-bound consent and separate fake-byte/real-token accounting. PostgreSQL cases cover measured versus conservative charges, invalid citations after known usage, cancellation, deletion, revocation and lease expiry during a simulated real-provider call. Production rejects the experimental adapter. No Ollama install, model download or live inference is required by `make check`.

`make validate-generation` is an opt-in real-runtime probe over three fixed synthetic cases; its [retained observation](../evals/local-generation-smoke.json) records identities, hashes, statuses, counts and timing without prompts/output prose. The compiled browser check additionally processes a real synthetic cited answer through the actual shared worker when the local model is enabled. These checks complement the ordinary fake-provider browser workflows, including a changed-provider consent regression and preservation of new evidence selection while polling an older stale run. They do not establish broad semantic support, disagreement, abstention calibration, injection robustness or final M4 acceptance.

The [live synthetic lifecycle observation](../evals/local-generation-lifecycle.json) verifies cancellation after the actual model is loaded, a failed run while the owned model service is stopped, continued note/health access, and cleared question/output/reference content in PostgreSQL after witness deletion. These are local operational checks, not broad answer-quality acceptance. The application and model services remain separate so generation failure cannot stop ordinary reader/editor/search availability.

## M4 scoped answer retrieval checks

`tests/test_answer_scope.py` exercises source-only and workspace selection against real PostgreSQL indexes, cross-workspace exclusion, strict scope validation, whole-passage context selection, zero-generation no-match admission, exact retry without reranking, competing reservations and shared hybrid/profile/keyword-degradation behavior. It checks deletion/revocation/logout between unlocked ranking and admission, atomic metadata erasure, and deletion of a selected source that supplied no passage while generation is running. These are lifecycle/transport assertions, not semantic-support scores.

The five answer Chromium workflows include source/workspace selection, scope-change reconsent, pinned retrieval reload, source-only evidence despite a matching authored note, no-match abstention, native keyboard controls, Axe and 320 px reflow. The opt-in compiled deployment suite also imports a synthetic source, waits for real meaning readiness, generates from that source through the actual durable worker, checks frozen scope/profile metadata and measured usage, then verifies deletion invalidation. See [ADR 0025](../decisions/0025-scoped-answer-retrieval.md). Repair, semantic support/disagreement/negative evaluation and final M4 acceptance remain open.

## M4 repair and recovery checks

`test_answer_repair.py` covers one-shot repair, discarded rejected output, valid abstention without repair, no third call, sum of measured token counts, partial/unknown charges, release of unattempted repair allocation, cancellation/deletion/revocation/expiry during repair, original evidence-version recovery, single-recovery uniqueness, stable retries, foreign/stale access denial and changed context admission bounds. `test_local_generation.py` also verifies malformed completed JSON preserves verified usage without rejected prose and an actual subprocess respects the remaining absolute deadline.

Answer browser workflows include visible repair opt-in/attempts, explicit recovery consent, immutable lost-response retry without a second reservation, prevention of recovery chains, provider-change reconsent, accessibility and mobile reflow. The compiled-deployment suite additionally cancels its own original and generates a real recovery through the shared worker, checking pinned evidence, usage and deletion clearing. The opt-in `FIELDNOTES_LIVE_REPAIR=1` test makes two real local calls through the durable worker and PostgreSQL; its harness replaces the first completed response's citation before validation. This is a controlled recovery witness, not a semantic benchmark or a naturally observed model failure. See [ADR 0026](../decisions/0026-bounded-answer-repair-and-recovery.md).

## M4 source-context quality evaluation

The [50-case answer protocol](../evals/answers/README.md) retains real pinned local model observations and explicit Codex agent judgments for every claim and limitation. All six frozen holdout gates fail; [the report](../evals/answers/report.md) records 29/34 supported claims, 0/9 correct formal abstentions and 2/6 preserved comparisons. Final M4 acceptance needs quality remediation. The examined holdout is retained as a regression; a future acceptance requires a fresh unseen holdout.

`make eval-answers-check` and ordinary `make check` verify immutable synthetic artifacts offline. `make eval-answers-gate` separately enforces quality and currently exits nonzero (the Python gate exits 1). `make eval-answers-live` is a separate opt-in loopback inference job with an explicit evaluation budget and safe resume, independent of workspace quotas. Structural validity, semantic judgments and lifecycle/database checks remain distinct. This evidence uses fixed oracle packets, repair disabled and authoring-agent review; it does not establish retrieval quality, independent human assessment or private-beta readiness.

## Question-specific prompt v2

[ADR 0028](../decisions/0028-question-specific-answer-prompt.md) changes packet policy to `evidence-only-v2` and the local raw prompt/profile to `qwen3-raw-evidence-v2`. Missing requested facts are explicitly instructed to abstain; complete drafts are instructed to avoid speculative limitations and preserve cited source qualifications. These remain model instructions: schema/citation/quote validators and runtime `support_state=not_evaluated` are unchanged. The longer prompt counts toward context admission, so fewer passages may fit. Old provider consent is rejected; queued old prompt/profile runs fail before inference, while completed historical outputs keep their pinned versions. No migration is required.

The [paired tuning record](../evals/answers/prompt-v2-tuning/README.md) shows 20/20 validated outputs and 5/6 correct abstentions, with required comparison coverage still 0/4. No fresh holdout has been consumed or acceptance granted. `make eval-answers-tuning-check` verifies retained artifacts in normal CI; `make eval-answers-tuning` is a separate explicitly budgeted live job. The full 50-case candidate job now uses a separate output path and a 300,000-token offline cap; application quotas remain unchanged. Stop the owned app/model processes, run `make generation-setup` to verify/reuse the exact pinned assets and refresh recognized v1 metadata, then restart API/worker/model service. Unknown asset/profile manifests are rejected.

## Isolated generation candidate evaluation

[ADR 0029](../decisions/0029-staged-generation-candidate.md) retains and rejects three additional 1.7B prompt candidates. They fix some tuning cases while failing others; one repeats a demonstration fact absent from the actual evidence despite a valid citation. The [comparison record](../evals/answers/candidate-quality.md) preserves all outputs/reviews and exact wire protocol snapshots. The corpus, labels, thresholds and original failed holdout are unchanged. No fresh acceptance holdout has been consumed.

The current fixed candidate is pinned Qwen3 8B; the earlier 4B observations remain retained after its local model files were removed at the user's request. Stage with `make stage-generation-candidate` while the owned service is stopped, then use `make generation-serve` and `make eval-answers-8b-tuning`. The user accepts slow answers, so the explicit evaluator permits a longer stalled-request guard and records elapsed time rather than enforcing a one-minute acceptance target. Both child and transport allow the chosen duration, profiles/resume bind it, and tests retain cancellation and parent-deadline precedence. Client/API requests cannot select this adapter or override an application deadline. Installation alone grants no quality acceptance. See [ADR 0031](../decisions/0031-quality-before-generation-latency.md).

Ordinary `make check` verifies retained candidate reports without downloads or inference. `make validate-grounding` separately invokes real generation/recovery/abstention lifecycle checks in a unique synthetic PostgreSQL test workspace, preserving the built application's existing daily quota. Both opt-in live tests are skipped in normal CI. These checks prove lifecycle boundaries; semantic quality still requires source-context review and fresh holdout evidence before acceptance.

## Fresh quotation-mode evaluation

The [fifty-case Qwen3.5 quotation holdout](../evals/answers/qwen35-quotation-holdout-v1/README.md) was frozen in git before inference under the unchanged deployed profile. Authoring-agent review found 44/44 exact quotations and 10/10 complete comparisons, but 31/35 responsive answers and 13/15 correct abstentions fail the unchanged 90% gates. Quoting faithfully is distinct from selecting relevant/sufficient evidence. The report retains one ambiguous question, a diagnostic sensitivity and eight scenario-metadata defects; it claims no retrieval/access-control coverage from fixed packets. This set is now consumed. `make eval-quotation-holdout-check` verifies integrity without models; `make eval-quotation-holdout-gate` is the explicit failing quality gate. M4 is not closed by this evaluation; see [ADR 0034](../decisions/0034-fresh-quotation-holdout.md).
