# Local answer generation

Current machine update: the user requested cloud-only inference. Project Qwen and BGE model files were removed, the project Ollama daemon stopped, and built startup now defaults to Groq with keyword fallback. The local installation descriptions and measurements below are historical; no local model is currently available without explicit reinstallation. See [the current deployment](20-local-deployment.md).

Fieldnotes can select exact evidence quotations with Qwen3.5 4B or generate experimental drafts with Qwen3 8B. No model key or paid service is needed. Keep use within the project's synthetic/licensed-public scope while M4 quality acceptance and private-beta gates remain open.

## Current machine configuration

The user requested Qwen3.5 4B alongside retained Qwen3 8B, with an **Answer model** selector at `/answers`. [ADR 0032](../decisions/0032-selectable-local-answer-models.md) supersedes the earlier candidate-only restriction. Both are experimental: inspect each claim against its evidence; M4 quality acceptance remains open. Existing saved runs retain their model identity when you choose another model. Changing the selector resets initial and recovery consent. Explicit recovery can select another advertised model with fresh consent and the original pinned evidence.

```sh
make generation-models-setup # explicit download/verification, retains existing models
make generation-models-serve # separate terminal; loopback-only owned service
make local-deploy-setup     # another terminal: build and migrate
make local-deploy           # recognizes the verified two-model descriptor
```

Open **http://localhost:5183/answers**. The built deployment defaults to Qwen3.5 4B and advertises Qwen3 8B as the second choice. These models use JSON decoding, a quantized q8_0 cache and Flash Attention; the profile binds those settings. Keep the matching `generation-models-serve` command running. A stopped service fails the run without blocking notes or search. Setup refuses unknown manifests/listeners and does not remove older models. No paid provider or login service is installed.

The local deployment uses a **3,600-second stalled-run guard**, with a lease thirty seconds longer; it does not impose a one-minute acceptance requirement. Slow generations remain cancellable. One active run per workspace and the shared daily token budget apply across both models. Only one model loads at a time. The single worker delays other queued work while generating, so avoid multiple heavy jobs on this 8 GiB machine. Concurrent capacity is not qualified.

For development, both API and worker can use `FIELDNOTES_ANSWER_BACKEND=ollama FIELDNOTES_ANSWER_MODELS=qwen3.5:4b,qwen3:8b FIELDNOTES_ANSWER_MODEL=qwen3.5:4b FIELDNOTES_ANSWER_TIMEOUT_SECONDS=3600 make dev`. Ordinary development remains off; fake remains the labeled deterministic test provider. The historical single-model setup below is retained for reproduction and is not required for this machine.

## Current Qwen3.5 quotation mode

[ADR 0033](../decisions/0033-qwen35-evidence-quotation-answers.md) changes the default 4B behavior to **AI-selected quotations**. Choose “qwen3.5:4b · quotations” and consent to selecting cited quotations. The model selects up to three evidence IDs; the server copies whole pinned passages and rejects rewritten prose. Quotes retain source qualifications, but relevance, completeness and source truth still need review. No new packages, model downloads or paid services are required.

Each passage must fit 2,000 Unicode characters, the prompt must fit the existing context budget, and expanded output must fit 16,000 UTF-8 bytes. Token usage measures the selection call; server-copied quotations are not generated tokens. Old saved drafts keep their style; old queued profiles fail before inference and need fresh consent for the new profile. The 8B draft choice, installation descriptor and assets are unchanged.

The [retained quotation trial](../evals/answers/model-qwen35-grounding/README.md) covers fourteen answerable questions, four comparisons and six unanswerable questions successfully on the existing tuning set, in 136.495 seconds total. This narrower behavior does not qualify freeform synthesis or satisfy fresh-holdout/M4 acceptance. 8B remains installed.

## Historical Qwen3.5 draft observations

The [retained three-case smoke](../evals/answers/model-qwen35-smoke/README.md) completed a direct answer in 18.234 seconds, a qualified comparison in 19.171 seconds and correct missing-information abstention in 9.807 seconds. Manual authoring-agent source review supports those specific results. Actual built UI/worker calls completed a direct answer in 19.259 seconds and correct absent-cost abstention in 14.059 seconds; source-scoped generation and explicit recovery also passed. One UI draft duplicated a supported claim, which remains recorded. This is promising local functionality, not full tuning, fresh-holdout, independent-human or M4 quality acceptance. The retained 8B assets were not removed or requalified through a new full UI completion.

## Historical conditional 8B cleanup check

The user requested uninstalling Qwen3 8B if Qwen3.5 4B met Fieldnotes' requirements. A [full twenty-case tuning run and source review](../evals/answers/model-qwen35-tuning/README.md) completed with 20/20 valid outputs and 6/6 correct abstentions, but comparison coverage was 3/4 against the existing 4/4 requirement. One answer omitted recommendation reasons and the unadopted-policy qualification; another overstated a source attribution. The condition was not met, so **8B remains installed and selectable**. This is not a qualification of 8B. Qwen3.5 remains the experimental default, and M4 quality acceptance remains open. That cleanup check changed no model settings, quotas or assets; the later quotation-mode improvement is documented above.

## Historical single-model setup

Ollama **0.40.4** is installed on this Mac with Homebrew. The project still uses uv/Python 3.13; Homebrew's runtime dependencies do not change the application interpreter. The selected runtime/model identities are pinned in [ADR 0024](../decisions/0024-local-qwen-generation.md); review compatibility before upgrading them.

```sh
# On a compatible machine without the selected runtime: install Ollama first.
make generation-setup  # explicit ~1.4 GB model download; verifies the pinned manifest
make generation-serve # separate foreground terminal, loopback 11435, cloud disabled
```

Stop the generation service before repeating setup: setup refuses to adopt an unknown listener. An existing matching profile is verified without another download; it is not overwritten with a different model. Assets and the public profile descriptor live in ignored `.data/generation-models`. Download interruption leaves resumable assets but does not enable the adapter until profile verification succeeds. No system/login-time service is enabled.

For the built local deployment, keep the generation terminal running, then use another terminal:

```sh
make local-deploy-setup # build and forward-migrate the existing separate local database
make local-deploy      # chooses real generation when the matching setup profile exists
```

Open **http://localhost:5183/answers**. Choose exact passages, selected sources, or the workspace; enter a question and review the local-model notice and explicitly choose **Generate draft**. A stored draft has exact evidence links and a visible AI label. Inspect each claim; current validation does not establish semantic support.

For ordinary development, run `make migrate`, then `FIELDNOTES_ANSWER_BACKEND=ollama make dev` with the generation service running. API and worker must share the backend and limits. Defaults keep generation off; `fake` remains available for deterministic local/test workflows. Model outage fails the run without blocking reading, editing or search. A model/profile change requires fresh consent and a new explicit run rather than automatic regeneration.

## Limits and accounting

- One active answer per workspace, twenty accepted requests/day by default.
- Real daily token limit: `FIELDNOTES_ANSWER_DAILY_TOKENS=20000`.
- Output limit: `FIELDNOTES_ANSWER_MAX_OUTPUT_TOKENS=768` (128–1,500).
- Stalled-run guard: `FIELDNOTES_ANSWER_TIMEOUT_SECONDS=60` by default (5–3,600 seconds); built multi-model deployment uses 3,600.
- Context: 8,192 tokens; the complete raw prompt is conservatively bounded before admission. Fewer/shorter passages may be required even below the general 12,000-character selection cap.

Daily limits use the accepted request's UTC creation day. The active-run limit spans days. Reserve input upper bound plus maximum output first, reconcile validated reported input/output counts on completion, and conservatively retain the full charge when usage is unknown. The UI labels these upper-bound charges. Earlier test runs keep a separate byte budget; bytes are never relabeled as tokens. Local inference has no paid API-provider fee; power/hardware costs are not accounted here.

Cancellation prevents publication and closes the inference connection; it does not promise immediate cessation of all local GPU work. Expired/ambiguous running work is not automatically retried. Invalid citations, quotations, schema, truncation or identity/usage mismatch produce a failed run without output. Create a new explicit run to try again. Optional bounded repair is described below.

## Privacy, shutdown and checks

The generation server binds only 127.0.0.1:11435. Browser requests use the existing authenticated same-origin API; Caddy does not expose Ollama. Cloud features are disabled, output logging is discarded, no interactive chat history is created and model unload is requested after each call. Source URLs, credentials and other workspace material are not sent in the model packet. Questions and validated output remain private application records; deleting contributing evidence or revoking the requesting member clears them and fences late publication. Memory/swap, backups and broader private-beta retention remain separate release concerns.

Ctrl+C stops `make generation-serve` and its owned server; Ctrl+C in `make local-deploy` stops the application separately. Stopping generation preserves application data and leaves reading/search usable. A stopped or sleeping machine cannot provide inference.

```sh
make validate-generation  # three synthetic real-model smoke cases; service must be running
make local-deploy-check   # compiled browser workflow, including the actual worker/model when enabled
```

These are opt-in local checks. Ordinary `make check` uses synthetic HTTP/subprocess responses and deterministic providers. The [retained smoke observation](../evals/local-generation-smoke.json) is not a broad answer-quality benchmark. A separate [live lifecycle witness](../evals/local-generation-lifecycle.json) covers real in-flight cancellation, a stopped model service and content clearing after deletion. See [the M4 plan](12-implementation-plan.md#m4--evidence-backed-answers) for remaining work.

## Source and workspace scope

The evidence selector also offers selected imported sources or the workspace (sources and notes). Selected-source scope requires 1–20 accessible source IDs and excludes authored notes. Workspace scope uses only the current authorized workspace. Scoped questions are also search queries, limited to 1,000 characters and a nonblank single line; manual questions retain 4,000 characters. Changing scope or source selection clears consent.

Hybrid retrieval reuses the existing local meaning model with keyword fallback. The run displays its effective mode, ranked candidate count, context/candidate-limit notice and exact pinned passages. It considers at most fifty candidates and passes up to eight whole passages within context bounds. This does not read all saved content or guarantee coverage of disagreements. Missing indexes and bounded retrieval can miss evidence. If no matches are found, the stored insufficient-evidence result uses no generation tokens; the accepted request still counts daily. Retrieval errors do not become no-match results.

Exact request retries reopen the same stored packet without searching again. Later edits, replacements and index changes cannot retarget citations. Deleting contributing evidence, deleting any explicitly selected source, or revoking the requester invalidates and clears the stored run. See [ADR 0025](../decisions/0025-scoped-answer-retrieval.md). Optional repair/recovery is described below; the completed source-context evaluation fails the local quality gate and final acceptance requires quality remediation; see [the evaluation](../evals/answers/README.md).

## Optional repair and explicit recovery

**Allow one repair if output validation fails** is off by default. Enabling it reserves budget for up to two calls. Only completed output with verified usage can be repaired; the same question/evidence and a fixed instruction are used, without rejected prose or new retrieval. The original wall deadline still applies. A valid abstention is final, and uncertain network/model/deadline failures are not automatically retried. The run displays recorded attempts and whether repair occurred. Passing output checks still does not prove claim support.

A failed or cancelled original offers **Recover this run** with fresh provider consent. It creates one new run using the original question and pinned versions, even if newer revisions exist, and reserves a new budget while retaining prior usage. Recovery runs cannot create another recovery. Missing/deleted evidence requires a new explicit selection; stale runs cannot recover. Lost-response recovery retries keep the original immutable request/key. A changed displayed provider clears both consent controls.

Known usage across calls is summed. Unattempted repair allocation is released. Unknown first-call usage charges only that call's upper bound; an unknown repair charges its upper bound plus the known first call. Visible input/output counts may cover only completed calls when total usage is labeled estimated. Source deletion, membership revocation and cancellation apply these rules atomically. Forward-migrate and restart API/worker after updating; model assets need no download.

An explicit real-runtime check uses an isolated synthetic test workspace and two actual calls, with a deliberately corrupted first citation:

```sh
FIELDNOTES_LIVE_REPAIR=1 uv run --inexact --project services/api pytest services/api/tests/test_answer_repair_live.py -q
```

The service must already be running. It writes a content-free observation under `.data/evals/local-repair-smoke.json`. Ordinary CI skips this test and uses deterministic providers. The [retained observation](../evals/local-repair-smoke.json) reports two real calls, 1,062 measured tokens and 10.5 seconds. The probe does not measure natural failure rate or semantic support. See [ADR 0026](../decisions/0026-bounded-answer-repair-and-recovery.md). The claim-support/disagreement/negative-case evaluation is complete and fails the frozen local quality gate; final M4 acceptance remains blocked by quality remediation. See [the evaluation report](../evals/answers/report.md).

## M4 source-context quality evaluation

The [50-case answer protocol](../evals/answers/README.md) retains real pinned local model observations and explicit Codex agent judgments for every claim and limitation. All six frozen holdout gates fail; [the report](../evals/answers/report.md) records 29/34 supported claims, 0/9 correct formal abstentions and 2/6 preserved comparisons. Final M4 acceptance needs quality remediation. The examined holdout is retained as a regression; a future acceptance requires a fresh unseen holdout.

`make eval-answers-check` and ordinary `make check` verify immutable synthetic artifacts offline. `make eval-answers-gate` separately enforces quality and currently exits nonzero (the Python gate exits 1). `make eval-answers-live` is a separate opt-in loopback inference job with an explicit evaluation budget and safe resume, independent of workspace quotas. Structural validity, semantic judgments and lifecycle/database checks remain distinct. This evidence uses fixed oracle packets, repair disabled and authoring-agent review; it does not establish retrieval quality, independent human assessment or private-beta readiness.

## Question-specific prompt v2

[ADR 0028](../decisions/0028-question-specific-answer-prompt.md) changes packet policy to `evidence-only-v2` and the local raw prompt/profile to `qwen3-raw-evidence-v2`. Missing requested facts are explicitly instructed to abstain; complete drafts are instructed to avoid speculative limitations and preserve cited source qualifications. These remain model instructions: schema/citation/quote validators and runtime `support_state=not_evaluated` are unchanged. The longer prompt counts toward context admission, so fewer passages may fit. Old provider consent is rejected; queued old prompt/profile runs fail before inference, while completed historical outputs keep their pinned versions. No migration is required.

The [paired tuning record](../evals/answers/prompt-v2-tuning/README.md) shows 20/20 validated outputs and 5/6 correct abstentions, with required comparison coverage still 0/4. No fresh holdout has been consumed or acceptance granted. `make eval-answers-tuning-check` verifies retained artifacts in normal CI; `make eval-answers-tuning` is a separate explicitly budgeted live job. The full 50-case candidate job now uses a separate output path and a 300,000-token offline cap; application quotas remain unchanged. Stop the owned app/model processes, run `make generation-setup` to verify/reuse the exact pinned assets and refresh recognized v1 metadata, then restart API/worker/model service. Unknown asset/profile manifests are rejected.

## Extended candidate experiment

The user accepts slow local answers; the earlier sixty-second failures are not a semantic-quality verdict. [ADR 0031](../decisions/0031-quality-before-generation-latency.md) permits a longer offline trial. `make eval-answers-8b-tuning` now uses `--timeout-seconds 3600` and a separate `.data/evals/answer-8b-extended-tuning.json` artifact. This is a stalled-request guard, not a target or quality threshold. The provider profile and safe-resume identity bind that guard; earlier runs cannot be resumed with a different timeout. Transport and owning child both allow the extended duration, while cancellation and a shorter explicit parent deadline still take precedence.

Only the explicit synthetic candidate evaluator can use this override. The application adapter's settings and lease remain unchanged while the candidate is unqualified. Application integration needs a model-specific profile and suitable durable leases before it can offer long-running generation. Notes/search should remain useful during background inference; an isolated model answer cannot certify concurrent application behavior.

## Isolated generation candidate evaluation

[ADR 0029](../decisions/0029-staged-generation-candidate.md) retains and rejects three additional 1.7B prompt candidates. They fix some tuning cases while failing others; one repeats a demonstration fact absent from the actual evidence despite a valid citation. The [comparison record](../evals/answers/candidate-quality.md) preserves all outputs/reviews and exact wire protocol snapshots. The corpus, labels, thresholds and original failed holdout are unchanged. No fresh acceptance holdout has been consumed.

A separately pinned 8B model can be staged with `make stage-generation-candidate` while the owned generation service is stopped, then evaluated with `make generation-serve` and `make eval-answers-8b-tuning`. It shares the fixed loopback transport, manifest/runtime checks, bounded subprocess, cancellation/deadline and verified token accounting. The application adapter contract is unchanged; client/API requests cannot select this evaluation adapter. On this machine the historical application-model assets were explicitly removed, so the built deployment uses its deterministic test provider. It uses the same wire prompts as the rejected instruction-only 1.7B candidate for a paired model comparison. The candidate's asset manifest is separate, and installation alone grants no quality acceptance.

Ordinary `make check` verifies retained candidate reports without downloads or inference. The historical application-adapter probes require explicitly reinstalling the removed 1.7B assets; they cannot run against the evaluation-only 8B candidate. `make validate-grounding` separately invokes real generation/recovery/abstention lifecycle checks in a unique synthetic PostgreSQL test workspace, preserving the built application's existing daily quota. Both opt-in live tests are skipped in normal CI. These checks prove lifecycle boundaries; semantic quality still requires source-context review and fresh holdout evidence before acceptance.

## Follow-up replacement diagnostic

The user requested checking full 8B replacement. [Four new synthetic cases in both 4B modes](../evals/answers/model-qwen35-replacement/README.md) preserved comparisons and revision scope. Both modes abstained on missing cost; draft mode additionally strengthened “not a price” into “not a price factor,” an unnecessary wording overreach. The existing full draft benchmark still fails comparison coverage. Complete draft-role replacement is not qualified; the current quotation default and both installed models are unchanged. This is not evidence that 8B is superior or qualified.

## Fresh unseen quotation evaluation

The [new fifty-case holdout](../evals/answers/qwen35-quotation-holdout-v1/README.md) is complete under the unchanged 4B quotation profile. It preserves all ten comparisons and 44 exact quotations, but answer coverage (31/35) and correct abstention (13/15) fail the existing 90% requirements. One question ambiguity and scenario metadata defects are documented; even the ambiguity sensitivity leaves abstention below threshold. The set is now consumed. 4B remains experimental, M4 remains open, and 8B is retained without a quality claim. Remediation should address over-abstention on explicit qualifications and false complete results on insufficient/untrusted evidence before another fresh acceptance run.
