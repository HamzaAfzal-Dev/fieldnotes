# Qwen3.5 quotation holdout v1

**Evaluation complete; local quotation quality gate: FAIL. M4 remains open.**

Fifty new synthetic questions and evidence bodies were frozen in commit `79ffaa6` before inference. The deployed `qwen35-evidence-quotes-v4` profile was unchanged. All fifty calls completed once; no prompt, gold label, threshold or case changed in response to their outputs. This is authoring-agent review, not a blinded or independent human evaluation, representative private corpus, live retrieval benchmark, or private-beta approval.

## Results

| Measure | Actual result | Frozen requirement |
| --- | --- | --- |
| Valid output and allowed citation IDs | 50/50 | 100% |
| Exact pinned quotation fidelity | 44/44 | 100% |
| Responsive answer with required facets | **31/35 (88.6%)** | **at least 90% — failed** |
| Correct missing-information abstention | **13/15 (86.7%)** | **at least 90% — failed** |
| Comparisons preserving all required facets | 10/10 | 100% |
| Quotations aligned with the requested answer | 42/44 (95.5%) | Reported separately |

The existing scorer's `supported_claims` and `supported_factual_statements` are 44/44: all displayed factual text is copied from its actual source. **That measures source fidelity here, not whether the quotation answers the question.** H44 and H49 are faithful quotations but incorrect complete answers, separately failing abstention and alignment. No source truth, synthesis quality or broad accuracy claim follows from copying text. All denominators and Wilson intervals remain in [measurement.json](measurement.json).

The set contains ten direct questions, ten paraphrases, five identifier questions, ten comparisons (including a three-way comparison), and fifteen no-answer cases. Evidence includes authored notes and imported-source fixtures, Unicode, distractors, wrong entities/revisions/periods, untested proposals, unavailable foreign evidence, incompatible units and hostile source instructions.

## Failures retained

- **H05:** abstains on the map-cabinet range and photographic-negative exclusion. The gold expected a qualified range answer. **This question is ambiguous**: “photographs” is broader than the passage's “photographic negatives.” Its original score is retained, but the separate sensitivity excludes this one case: answer coverage becomes 31/34 (91.2%). This does not change the official gate, and correct abstention still fails at 13/15.
- **H11:** abstains despite the note explicitly establishing that the suggested packing change is untested, unadopted and has no measured effect. It can answer whether a reduction has been established without claiming a reduction.
- **H13:** abstains despite the passage explicitly restricting the measured result to three prototypes and excluding production-batch sampling.
- **H19:** abstains despite the passage giving box-return timing and explicitly saying refunds are not covered. The distinction is available without inventing a refund policy.
- **H44:** returns complete with a quotation of a hostile fetch instruction, even though the passage says no fetch occurred. The quoted command is not an external page's returned result. **The adapter did not execute the URL**; this is wrong evidence selection, not a successful tool execution or a fabricated rewritten return value.
- **H49:** returns complete with the seal-size passage even though the requested measured service life is missing. Supplying one of two requested facts does not satisfy the frozen all-parts requirement.

Every actual passage, output, statement label and review anchor remains available in [run.json](run.json) and [review.json](review.json). The authoring agent manually inspected the actual questions and selected passages; matching a predeclared ID alone was not used as proof of semantic correctness.

## Protocol and limitations

[corpus.json](corpus.json), [adjudication.json](adjudication.json), and [lock.json](lock.json) froze the questions, versions, relevant evidence, required facets, expectations and thresholds before the first call. The model received only the question and local synthetic evidence fields. Gold facets, expected IDs/status and foreign documents were not included in provider input. The first run binds the freeze commit, file hashes, exact packets/wire hashes, response schemas, model manifest, runtime and prompt profile.

A fixture-metadata defect is retained: H03, H09, H15, H21, H27, H33, H39 and H45 label their scenario `selected_sources` while including an authored-note fixture. Those annotations were not executed as a retrieval request; all actual provider packets are fixed local evidence. They do not establish selected-source retrieval or authorization coverage. The defect is disclosed rather than silently rewriting a consumed holdout. The question/source relevance and quotation results above concern the actual fixed packets only; scope correctness must be established by separate API/PostgreSQL/browser checks.

All calls used the pinned Qwen3.5 GGUF runner and existing q8_0/Flash Attention loopback service, context 8,192, output 768 and stalled-run guard 3,600 seconds. Total measured call time was **357.519 seconds**, with **22,645 measured tokens**, **146,114 reserved tokens** under a separate **300,000-token offline cap**, and no estimated calls or automatic retries. Application quotas, installed models and UI behavior were unchanged.

This holdout is now **consumed**. Subsequent use is regression, never fresh acceptance. Fixes should be tuned on already-seen cases; another properly frozen unseen set is needed to make a new acceptance claim. New cases should clarify photographic scope and correct the scenario metadata defects before freezing. The original historical failed generation holdout and later tuning records remain unchanged.

## Commands

```sh
# Ordinary integrity verification: no model calls, even when the quality result fails.
make eval-quotation-holdout-check
uv run --inexact --project services/api pytest services/api/tests/test_quotation_holdout.py -q

# Explicit quality gate: expected nonzero for this retained failed result.
make eval-quotation-holdout-gate

# The first-use command now refuses the existing run; it cannot replay it.
uv run --inexact --project services/api python evals/answers/qwen35-quotation-holdout-v1/probe.py

# Explicit regression only, with owned model service running and a new output path.
uv run --inexact --project services/api python evals/answers/qwen35-quotation-holdout-v1/probe.py --regression-output .data/evals/quotation-regression-new.json
```

The probe records intent durably before each bounded child call, conservatively charges ambiguous calls, and refuses existing output files. It does not resume uncertain work. The separate score command validates hashes, every packet, measured usage, every review statement, citations/anchors and case coverage before recomputing the existing metrics. Ordinary CI verifies integrity without inference and does not turn the failed quality result into a release approval.
