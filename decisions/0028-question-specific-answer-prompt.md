# ADR 0028 — Question-specific answer prompt and tuning isolation

Status: Accepted for experimental local drafts; M4 quality acceptance remains blocked.

## Decision

Version the packet policy and raw Qwen prompt to v2. Instruct the model to check every requested part against the exact entity/version/period/units, return the explicit abstention shape for missing information, preserve attributed comparisons and conditions, and avoid speculative limitations. Complete outputs are instructed to keep limitations empty and include source-stated uncertainty in cited claims. Quotations may be null. These instructions are not semantic validation or proof of support.

Keep the same pinned Qwen model/runtime and inference settings. Profile identity changes, so old consent is rejected and queued old-profile work fails before inference. Existing completed outputs and pinned evidence are preserved. The longer prompt is included in context reservations; context-limited evidence selection may be smaller. Existing budget, deadline, repair and deletion/access fences remain authoritative. Verified v1 asset manifests may refresh protocol metadata without a download; unknown manifests remain rejected.

Add explicit tuning-only selection to the offline evaluator. Selection is bound into run configuration, validates the exact ordered case subset and cannot resume under another selection. Review/scoring requires precisely that subset. A tuning-only run has no holdout rates and cannot grant acceptance. Preserve historical policy snapshots, the original corpus/labels/thresholds and all v1 results. Existing full-suite commands remain separately opt-in; ordinary CI verifies both retained reports without inference.

## Observations and limits

On the same 20 tuning questions and evidence bodies, v2 produces 20/20 validated outputs versus 17/20, 21/23 supported claims versus 17/20, and 5/6 correct abstentions versus 2/6. Required answer coverage remains 9/14 and comparison coverage remains 0/4. The claim/limitation mix changed; this is a paired tuning diagnostic, not a generalization claim. The authoring agent reviewed every actual statement; no independent human adjudication is claimed.

The iteration used 20 real local calls and 15,374 measured tokens under an explicit offline budget, without private data or application quota resets. The temporal error, one irrelevant answer and incomplete comparisons remain. Keep the fresh acceptance holdout unused until those tuning failures are addressed. Final M4 acceptance and private-beta approval are not granted. See [the full tuning record](../evals/answers/prompt-v2-tuning/README.md).
