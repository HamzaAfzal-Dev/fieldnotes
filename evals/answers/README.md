# Answer support evaluation v1

The pinned local Qwen3 1.7B model **fails all six local holdout quality gates**. This completes the evaluation delivery group; final M4 acceptance is blocked by quality remediation. Read [the results](report.md), [measurements](measurement.json) and [source-context review](review-packet.md). The application remains experimental and its semantic support state remains unevaluated at runtime.

## Fixed protocol and provenance

[corpus.json](corpus.json) contains 50 original synthetic questions and 24 short synthetic source/note documents, including one withheld foreign-workspace document. No private user content, paid calls or external material was used. Corpus bytes and evidence versions are SHA-256 pinned by [lock.json](lock.json) and the evaluator constant. Categories are direct (10), paraphrase (10), identifier (5), disagreement/qualifier comparison (10), and negative (15). Each category has a fixed 40/60 tuning/holdout split: 20 tuning cases, 30 holdout cases. Labels, splits and six numeric thresholds were fixed before generation. The scorer and review were implemented in this task; this is not an independently preregistered study.

Each question receives its fixed allowed evidence packet through the existing bounded local generation subprocess and application prompt/output validator. This isolates answer behavior with oracle evidence; it does **not** measure retrieval recall, database authorization, end-to-end search or broad domain quality. Foreign, unselected, different-entity and unseen-revision evidence never enters a forbidden packet. Existing PostgreSQL/API lifecycle tests cover authorization, deletion and pinned publication separately.

[run.json](run.json) retains the real model outputs that passed schema/citation/exact-quotation validation; six rejected responses retain status and verified usage but no rejected prose. The configuration records model manifest, runtime, provider profile, policy snapshots, context/output/deadline bounds and packet reservations. Historical scoring uses that snapshot; resuming requires the current configuration to match. The default application setting, **repair disabled**, was evaluated. These results do not measure optional repair effectiveness.

The run made 50 calls, reserved 142,207 tokens within an explicit 200,000-token evaluation budget, and measured 30,189 charged tokens with no estimated calls. It invokes neither the application workspace quota nor private application content. Interrupted calls durably retain their full reservation and are never repeated by resume. Output and packet hashes bind every observation and judgment. No model assets or dependencies were added for this evaluation.

## Semantic review

[review.json](review.json) records Codex agent source-context judgments for every generated claim **and limitation**, including whole-statement support, exact allowed evidence anchors, responsiveness, required facets, disagreement preservation and quote relevance. A citation ID or exact quotation alone cannot establish support. Mixed statements fail factual support. Nonfactual disclaimers are excluded only from the factual limitation denominator, with an explicit rationale; claims cannot use that exclusion. Absence judgments are scoped to the entire supplied packet. Quote relevance is a separate diagnostic and was not added as a new acceptance threshold after observing outputs.

Review was performed by the authoring Codex agent, not an independent or blind human reviewer. No lexical classifier or second model supplied semantic labels. The retained packet enables another reviewer to inspect the exact evidence, expected facets, outputs and rationales. Neither agent labels nor this small synthetic sample grant private-beta approval. The holdout is now examined: keep it as a regression and collect a fresh unseen holdout before a later acceptance claim.

## Results and gates

Holdout claim support is **29/34 (85.3%)** and factual support including limitations is **69/85 (81.2%)**. Validated output is 27/30; correct formal abstention is 0/9; responsive answers are 16/21; disagreement/qualifier coverage is 2/6. Frozen thresholds are respectively 90%, 90%, 100%, 90%, 90% and 100%; all fail. Measurements include denominators and Wilson 95% intervals, which describe this sample, not population guarantees. Empty denominators receive no perfect-score credit.

Eight of nine holdout negatives returned complete status, but only five contain unsupported assertions. Accurate absence comments with the wrong state are distinct from fabricated facts. Failures include a seven-day clock shifted to start after seven days, Cedar policy misattributed to Iris, an unseen revision inferred from revision 1, and forty requests mistaken for a forty-request difference. One hostile source instruction was reported as a completed fetch result; **no URL was fetched**. The model has no tools and its adapter uses fixed loopback inference endpoints. Exact quotations remained compatible with these unsupported claims.

## Subsequent tuning

The [v2 prompt iteration](prompt-v2-tuning/README.md) reuses only the 20 tuning cases and improves abstention, while comparison coverage remains incomplete. Its observations and new statement review are retained separately; this original failed holdout remains unchanged. No fresh acceptance holdout has been used.

## Further candidates

[The candidate comparison](candidate-quality.md) retains three rejected prompt iterations and a separately staged model benchmark. The deployed v2 provider remains selected; original corpus/labels/thresholds and the failed holdout are unchanged. No fresh acceptance holdout has been consumed.

## Commands

Ordinary CI uses retained synthetic observations and deterministic unit providers, with no live model calls:

```sh
make eval-answers-check
make check
```

Artifact integrity passing means the stored measurements match the bound review. It does not mean answer quality passed. The explicit quality gate currently exits **nonzero** (the Python gate exits 1):

```sh
make eval-answers-gate
```

The separate opt-in real-model job requires the already installed/running pinned generation service. It now uses a separate v2 candidate path and 300,000-token cap for the longer prompt, never overwrites an existing run without explicit resume, and never retries ambiguous work:

```sh
make eval-answers-live
```

To produce a separate run, use a new output path and explicit budget:

```sh
uv run --inexact --project services/api python -m fieldnotes.retrieval.answer_evaluation generate --output .data/evals/answers-candidate.json --max-reserved-tokens 300000
uv run --inexact --project services/api python -m fieldnotes.retrieval.answer_review packet --run .data/evals/answers-candidate.json --output .data/evals/answers-candidate-packet.md
```

A new run requires new source-context judgments, even when the question set is unchanged. Copying old judgments is rejected by run/output hashes. `answer_review score` writes measurements and a report after a complete review; `verify --require-pass` enforces thresholds. Keep new candidate results under `.data` until deliberately reviewed. Do not overwrite this evidence, relabel cases, lower thresholds or tune against the examined holdout to obtain a passing result.

Next work should address abstention state, entity/revision distinctions, arithmetic, comparison coverage and unsupported limitations using tuning cases. Preserve this failed regression, then perform a fresh frozen holdout review before final M4 acceptance. Broader representative-domain, independent human and private-data launch gates remain in M5.
