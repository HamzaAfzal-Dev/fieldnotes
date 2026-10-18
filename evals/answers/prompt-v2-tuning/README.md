# Prompt v2 tuning diagnostic

The experimental local provider now uses `qwen3-raw-evidence-v2` and packet policy `evidence-only-v2`. This is a tuning improvement, **not M4 acceptance**. The original [failed v1 holdout](../report.md), corpus bytes, labels and thresholds are unchanged. No holdout calls were made for this iteration; a fresh unseen holdout remains required after tuning succeeds.

## Behavior changed

The prompt requires sufficiency for the exact requested entity, revision, period and units before answering. Missing facts use the explicit insufficient-evidence shape. It asks for direct supported claims, whole-passage reading, source-specific comparison conditions and attribution, and no invented execution results. Complete answers are instructed to use no limitations and to put source-stated uncertainty into the cited claim. Exact quotes remain optional; a model may use null rather than a paraphrased quotation.

These are model instructions, not semantic validators. The server still validates schema, citations and exact quotes; it does not silently rewrite statuses, remove generated limitations or certify semantic support. Runtime support remains `not_evaluated`. Source truth is outside this review.

The raw prompt and provider identity were versioned. Previous consent is rejected for new calls, queued work admitted under old prompt/profile identities fails before inference, and completed old outputs retain their original evidence. Context reservations include the longer prompt; passage admission may admit less text. Budgets, deadlines, optional repair and lifecycle fences remain in force. No model, dependency, output schema or migration changed.

## Paired tuning results

The same 20 tuning questions and exact evidence bodies were run once with the same model, runtime, deterministic inference settings, 768-token output cap, 60-second deadline and repair disabled. The candidate used 20 calls, 82,009 reserved tokens within an explicit 120,000-token evaluation budget, and 15,374 measured charged tokens; there were no estimated calls. Workspace quotas and private application data were not used.

| Measure | Original v1 tuning | Candidate v2 tuning |
| --- | --- | --- |
| Validated output | 17/20 | 20/20 |
| Supported claims | 17/20 | 21/23 |
| Supported factual statements including limitations | 47/55 | 26/28 |
| Correct formal abstention | 2/6 | 5/6 |
| Responsive answer with required facets | 9/14 | 9/14 |
| Preserved disagreement with required facets | 0/4 | 0/4 |
| Negative cases with unsupported assertions | 2/6 | 0/6 |

Claim/statement denominators differ because these are actual emitted statements, not a fixed set of expected claims. Fewer unsupported caveats and fewer invalid responses are useful improvements; complete coverage has not improved. These small tuning observations do not establish generalization or a population accuracy gain.

Every actual claim and limitation received a new source-context review by the authoring Codex agent, with exact allowed anchors and individual rationales. This is neither independent nor blind human review. [The packet](review-packet.md), [review](review.json), [run](run.json), [measurement](measurement.json) and [report](report.md) preserve the complete observation.

Remaining failures are concrete: Q11 still shifts the start of a seven-day clock to seven days after ingestion; Q40 answers an upload-limit question instead of abstaining on a missing universal conversion. Q26 adds a misleading enablement distinction and omits shared conditions/recommendations; Q27–Q29 omit required policy/proposal or comparison qualifications. None of the four comparison cases meets all frozen facets. Do not lower those requirements or spend a fresh holdout to hide tuning failures.

## Commands and rollout

```sh
make eval-answers-tuning-check
make eval-answers-tuning
```

The first verifies retained artifacts offline and is part of `make check`. The second is an opt-in bounded live tuning-only job; resume never repeats completed or ambiguous calls and refuses a changed selection/prompt/profile. Full-suite generation remains available as a separate explicit `make eval-answers-live` job, with a new candidate path and 300,000-token evaluation cap to accommodate the longer prompt. It was not run here. These caps affect offline evaluation only; application quotas are unchanged.

`make eval-answers-gate` still enforces the retained failed v1 baseline and exits nonzero. Tuning-only scoring has zero holdout cases, reports unknown holdout rates and cannot grant local diagnostic or private-beta approval. Any new run requires its own review bound to the exact outputs and run digest.

Stop the local app and its owned generation service before updating a running installation. `make generation-setup` recognizes the existing v1 asset manifest, verifies the exact same pinned model/runtime and refreshes only its protocol metadata; it downloads nothing. Unknown asset hashes/protocols remain rejected. Then restart `make generation-serve` and `make local-deploy` (or the development API/worker). Model assets need no rebuild. The updated built deployment is checked with positive generation and a real absent-cost abstention, durable reload, usage, retrieval, recovery and deletion workflows.

Next work is comparison completeness and the remaining temporal/irrelevant-answer failures on tuning evidence, followed by a fresh frozen holdout before final M4 acceptance. Broader representative-domain, independent human and private-data gates remain in M5.
