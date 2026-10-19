# Answer candidate comparison

The retained experiments below were collected while the application used the pinned 1.7B/v2 adapter. At the user’s request, the older answer-model assets have since been removed and the [8B runtime trial](model-8b-tuning/README.md) subsequently returned one supported direct answer with a longer wait and changed cache/decoding settings; the built app now uses its labeled deterministic test provider. See [ADR 0030](../../decisions/0030-8b-evaluation-and-model-cleanup.md). Three additional prompt candidates failed the original tuning requirements and were rejected. No original corpus bytes, labels, thresholds or holdout evidence were changed. No fresh acceptance holdout has been consumed.

## Retained prompt experiments

All candidates use the same 20 tuning questions and exact evidence bodies, 768-token output cap, 60-second deadline, deterministic inference settings and repair disabled. Every actual claim and limitation was reviewed against its cited/supplied evidence by the authoring Codex agent, with explicit individual rationales and anchors. This is neither blind nor independent human review. Expected wording or citation identity alone was never used as proof of support.

| Measure | Deployed v2 tuning | Few-shot v3 | Few-shot v4 | Instruction-only v5 |
| --- | --- | --- | --- | --- |
| Validated output | 20/20 | 20/20 | 20/20 | 19/20 |
| Supported claims | 21/23 | 17/17 | 19/20 | 25/27 |
| All factual statements | 26/28 | 23/25 | 25/27 | 27/29 |
| Correct formal abstention | 5/6 | 6/6 | 6/6 | 2/6 |
| Responsive answer with required facets | 9/14 | 11/14 | 11/14 | 9/14 |
| Preserved comparisons with required facets | 0/4 | 1/4 | 1/4 | 0/4 |

The claim denominator changes with emitted content. In v3, two answerable comparisons incorrectly abstain and falsely deny evidence sufficiency; a perfect supported-claim rate does not establish success. V4 copies a litres-per-truck demonstration into an unrelated retention answer despite citing allowed E1. V5 removes demonstrations but regresses abstention, repeats the clock-start error, assumes a reported manufacturer and loses one output to validation. No candidate meets every frozen requirement. Full records: [v3](prompt-v3-tuning/README.md), [v4](prompt-v4-tuning/README.md), [v5](prompt-v5-tuning/README.md).

The three prompt runs made 60 real local calls and measured 66,227 tokens, each under its own 180,000-token offline cap. They used no private application data or workspace quota. Policies, exact wire-prefix/suffix snapshots, raw-prompt digests, evidence/output hashes and rejected-output status are retained; rejected prose is discarded.

## Staged model result

The [completed 4B benchmark](model-4b-tuning/README.md) uses byte-identical prompts to v5 and improves validated output to 20/20, responsive coverage to 12/14, comparison coverage to 2/4 and formal abstention to 4/6. It failed qualification; its installation was later removed. Q40 corrupts a critical numeric value despite an accurate quotation, and source-name/revision-label transcription defects are visible. The model completed 20 calls on this 8 GiB machine in approximately 254.6 seconds, with 18,186 measured tokens. These are local tuning observations, not generalization or production-performance claims.

## Staged model evaluation

The current fixed evaluator stages Qwen3 8B in the private asset directory; the 4B benchmark above is retained as historical evidence. Its manifest is pinned separately and verified before and after every call, using the same fixed loopback runtime, bounded subprocess, schema validator and conservative byte-based reservation/verified usage accounting. The instruction-only candidate contains no factual demonstrations. [Ollama's model page](https://ollama.com/library/qwen3:8b) identifies the quantized 8B model; the exact registry manifest, not a mutable tag alone, identifies these candidate bytes.

Staging writes `candidate-profile.json`; it does not create the application’s `profile.json` or change Settings, consent or UI. The server rejects a candidate provider ID supplied by a client. Only the explicit synthetic evaluator flag can route to the separate fixed child module. A staged model is neither a selected production provider nor an accepted quality result. The machine has 8 GiB RAM; inference performance and successful completion must be measured rather than inferred from download size.

```sh
# Stop the owned generation service before setup; existing asset files are reused.
make stage-generation-candidate
make generation-serve
make eval-answers-8b-tuning
```

The tuning command uses a separate ignored output path, `--candidate --selection tuning`, an explicit 180,000-token cap and safe resume. Completed/ambiguous calls are never repeated. Changed model/prompt/selection/budget cannot resume an existing run. Full-suite offline default caps and application quotas are unchanged. Ordinary `make check` verifies retained reports and deterministic adapter/lifecycle tests without downloading or invoking a model.

```sh
make eval-answers-candidates-check
make validate-grounding
```

The last command is a separate opt-in real-model API/PostgreSQL/worker witness and formal-status gate in a unique synthetic test workspace. It checks generation states, explicit recovery, immutable evidence, actual usage, durable rereads and deletion clearing. It uses the deployed adapter and preserves the built application's existing daily quota. It is a lifecycle witness, not semantic adjudication or an acceptance holdout. Normal CI skips both opt-in live tests. The retained [deployed-model witness](../local-answer-lifecycle-status.json) passes recovery, pinned evidence, actual usage and deletion clearing, but its absent-cost question returns complete status. At collection time `make validate-grounding` exited nonzero after writing the witness; this is a measured quality failure, not a passing acceptance check. Rerunning that historical application-adapter probe now requires explicitly reinstalling its deleted 1.7B assets. No workspace usage was reset.

Further acceptance requires a candidate that meets tuning requirements and a fresh frozen unseen holdout. Do not relabel old cases, drop contradictory limitations, lower comparison requirements or call any staged result M4/private-beta acceptance.

## User-requested 8B trial

The [8B runtime record](model-8b-tuning/README.md) retains two explicit synthetic Q01 attempts after installing the pinned model and removing the older answer-model assets. Both failed at the 60-second bound (60.659 and 60.395 seconds including child cleanup), with no answer or verified usage. The full 20-question semantic benchmark was not started; no grounding/comparison improvement can be claimed. The two unknown-usage calls retain 9,420 upper-bound tokens, independently of workspace quota. The inference service was stopped; only 8B remains installed and the app uses labeled deterministic answer mode. The separate meaning-search model remains verified and available.

## Extended runtime observation

The user accepts slow generation. [ADR 0031](../../decisions/0031-quality-before-generation-latency.md) records an explicit extended candidate guard and safe-resume binding. The [extended trial](model-8b-tuning/README.md) completed synthetic Q01 in 676.678 seconds with q8_0 context cache, Flash Attention and JSON output. It measured 808 input and 82 output tokens; a manual source-context review finds the returned retention claim and quotation supported. The default-cache/schema attempt was operator-cancelled after 1,602.862 seconds without an answer, and the q8_0/schema attempt was cancelled after 434.534 seconds to investigate decoding. Neither reached the 3,600-second guard. These differently terminated, memory-contended experiments cannot isolate a causal speedup or establish how long the cancelled calls would have needed.

One completed direct answer is not a 20-case tuning evaluation or a comparison/abstention/holdout gate. No model promotion, application integration or M4 acceptance follows. Concurrent PostgreSQL checks suffered connection closures during the first memory-heavy trial and were rerun with inference stopped; concurrent application operation remains unqualified.
