# Qwen3.5 4B: full tuning check before conditional 8B removal

The user requested removing `qwen3:8b` **if** Qwen3.5 4B works well enough for Fieldnotes' requirements. On 2026-10-19, all twenty frozen tuning questions were run under the existing application profile and manually reviewed against their exact evidence. The earlier three-case smoke was insufficient to establish broader adequacy.

**The condition is not met. Qwen3 8B remains installed and selectable.** This does not establish that 8B is better or qualified; it preserves the installation while the requested replacement condition remains unsatisfied. Qwen3.5 remains the experimental application default. No model assets, installed-profile descriptors, application budgets or model settings changed.

## Results

The existing frozen rubric is applied as a **tuning diagnostic**, not as fresh-holdout/M4 acceptance:

| Measure | Source-reviewed result | Existing threshold |
| --- | --- | --- |
| Validated output | 20/20 | 100% |
| Supported claims | 26/28 (92.9%) | 90% |
| Supported factual statements, including limitations | 32/34 (94.1%) | 90% |
| Correct missing-information abstention | 6/6 | 90% |
| Responsive answers with required facets | 13/14 (92.9%) | 90% |
| Disagreement and comparison facets preserved | 3/4 (75%) | **100% — failed** |

The authoring Codex agent inspected every claim and limitation; this is not independent human adjudication. The unchanged corpus/labels/rubric and the existing metric calculation are used. Source support is separate from schema, citation and quotation validation.

Specific deficiencies:

- **Q27:** the seven-day and thirty-day recommendations are cited correctly, but the answer omits their reasons (reducing stored data versus supporting investigations) and the explicit statement that neither is an adopted joint policy. Required comparison coverage is incomplete. The earlier three-case smoke answered this case more fully under the same recorded profile; that result did not establish stable behavior. The cause of the variation has not been determined.
- **Q29:** the answer says both laboratory reports explicitly disclaim accuracy on a different population. Only Laboratory A's supplied passage says that. The classification counts, shared sample and recommendations are retained, but the attribution is overstated.
- **Q26:** the second claim retains the measurements, recommendation and missing explanation, but its causal wording links the disabling recommendation to the unexplained difference without that reason being established in the passage. The claim receives mixed support.
- **Q03:** the same supported forty-five-second lease answer appears twice. Duplication is retained in the observation.

All six unanswerable questions correctly abstain within the supplied packet. Durations range from **9.415 to 16.316 seconds**, totaling **257.040 seconds** of measured calls. Speed is descriptive, not a qualification threshold. Repair was off. No uncertain call was retried. No new/fresh acceptance holdout was created or consumed, and M4 acceptance remains open.

## Retained evidence and reproduction

[run.json](run.json) contains all twenty fresh observations, immutable fixture packets, bounded reservations, actual measured usage and per-call durations. [protocol.json](protocol.json) freezes the prompt prefix/suffix, model-profile material and each rendered prompt hash. [review.json](review.json) binds every statement and source anchor to this run; [measurement.json](measurement.json) records the failed replacement check. Ordinary integrity tests independently reconstruct the wire prompts, validate usage/output/citation boundaries and recompute the existing metrics from those explicit source-review labels. They do not infer semantic truth automatically.

The selected manifest, runtime, JSON decoder, 8,192 context, 768 output cap, q8_0/Flash Attention service options and 3,600-second stalled-run guard match [the earlier application smoke](../model-qwen35-smoke/README.md). The snapshot preserves the exact protocol separately from future prompt changes.

```sh
# Keep the existing owned service running in another terminal:
make generation-models-serve
# Choose a new output file; existing observations are never overwritten:
uv run --inexact --project services/api python evals/answers/model-qwen35-tuning/probe.py --output .data/evals/qwen35-tuning-new.json
# Verify retained evidence without downloading or invoking a model:
uv run --inexact --project services/api pytest services/api/tests/test_qwen35_tuning.py -q
```

[probe.py](probe.py) selects only the twenty frozen tuning cases and reserves at most 180,000 tokens before inference. Intent and results are durable, cancellation closes the bounded child, and an existing output is refused even under `python -O`. This is a separate explicit synthetic evaluation budget; the application quota was not reset or raised. The application and both installed model identities were checked after the trial.
