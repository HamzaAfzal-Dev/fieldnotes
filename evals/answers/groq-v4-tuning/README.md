# Groq comparison-completeness prompt trials

Three new profiles were implemented and each ran all twenty original tuning questions against `openai/gpt-oss-120b`. **None qualifies for promotion or local-model replacement.** The app remains on `groq-evidence-draft-v1`; no model was removed. Questions, evidence packets, required facets and thresholds are unchanged. These are seen tuning cases, not fresh acceptance.

| Measure | Original v1 | Explicit policy v2 | Context fields v3 | Separate coverage fields v4 |
| --- | --- | --- | --- | --- |
| Valid output | 20/20 | 20/20 | 20/20 | 20/20 |
| Supported claims | 19/19 | 18/18 | 19/19 | **17/19** |
| Supported factual statements, including limitations | 25/25 | 24/24 | 25/25 | 23/25 |
| Correct abstention | 6/6 | 6/6 | 6/6 | 6/6 |
| Complete answers (requires at least 90%) | 11/14 | 11/14 | 12/14 | 13/14 |
| Complete comparisons (requires 100%) | 1/4 | 1/4 | 2/4 | 3/4 |
| Overall tuning gate | Fail | Fail | Fail | Fail |

Claim support requires at least 90%; v4's 17/19 is 89.5% and fails independently of comparison completeness. All factual statements requires at least 90% too; its 23/25 passes but does not cancel the failed claim metric. Denominators differ because each profile chooses how many claims to emit. The original [v1 record](../groq-tuning/README.md), [v2 record](../groq-v2-tuning/README.md) and [v3 record](../groq-v3-tuning/README.md) remain separate and intact. Each run is one observation, not a replicated statistical comparison of model quality.

## What changed and what happened

V2 adds generic instructions to preserve each comparison source's reasons, status, shared sample and qualifications. It repeats the original Q27/Q28/Q29 completeness failures.

V3 adds required nullable `reason`, `evidence_status` and `qualification` fields to each claim. Every generated field becomes visible answer text before the ordinary final validator runs; none is discarded or treated as private reasoning. This fixes Q27's reasons and unadopted-policy distinction. Q28 still omits the explicitly untested proposal; Q29 still omits the shared-sample basis. One exact quotation, in Q03, is source-supported and relevant. All claims and limitations are supported, but the completeness gates still fail.

V4 independently requests `reason`, `adoption_status`, `testing_status`, `sample_basis` and `qualification`, with generic schema descriptions. It includes the previously omitted untested qualification and common sample. It also introduces factual problems:

- Q26 preserves the actual measurements, shared trace and opposing recommendations, but says the measurements led the authors to those recommendations. The sources state measurements and recommendations without explicitly establishing that causal motivation. The whole claim is marked mixed; the merged caveat also loses source-local attribution. This is distinct from inventing an explanation for why experiments differ, which it does not do.
- Q29 labels Laboratory A's recommendation **adopted** without source support. Its entire first claim is mixed, including the otherwise correct ninety-out-of-one-hundred result. It also omits Laboratory A's actual recommendation and the lack of an established explanation, so the comparison fails completeness.

Q27 meets its required reasons/status facets. Q28 receives completeness credit for the adopted contract, proposal duration and explicit untested field read together. Both contain awkward sentence fragments, and Q28 does not produce the requested source-separated claims. We retain those defects in the actual output rather than silently polishing or ignoring fields. Structural validity does not establish useful prose or grounded meaning.

Every actual claim and limitation was manually read against its supplied evidence by the authoring Codex agent. Reviews bind the full assembled statements, text hashes and source spans; a single unsupported clause fails the whole statement. The review is neither blind nor independent human adjudication. Limitations describing absent information remain in the factual denominator. The unchanged rubric separately measures completeness and factual support; a complete but mixed claim can receive completeness credit while failing support. No fresh holdout was consumed because no candidate passed tuning.

## Usage and reproduction

Each candidate uses the same fixed model, low reasoning, temperature zero, 768-completion-token limit, 60-second guard, repair disabled and 8,192-token application context. Only the trusted prompt/schema and the explicit assembly of requested fields change. The hosted alias has no pinned model-weight digest.

| Profile | Actual measured tokens | Reserved tokens | Summed call seconds |
| --- | --- | --- | --- |
| v2 | 22,084 | 125,233 | 16.463 |
| v3 | 23,514 | 127,853 | 20.626 |
| v4 | 26,263 | 142,173 | 16.162 |

Each twenty-call run stayed under its separate 180,000-token offline cap, with twelve-second minimum spacing between starts, verified usage, no automatic retries and no uncertain calls. The three runs total **71,861 measured tokens**. Larger prompts/schema increased reservations and measured usage; these observations are not a speed guarantee or billing reconciliation. No application workspace counters were reset or raised. Only synthetic evidence was sent; credentials and private library material are absent from the retained files.

[run.json](run.json) preserves the exact wire requests, packets, bounds, outputs and raw context fields. [review.json](review.json) binds every statement judgment; [measurement.json](measurement.json) includes all rates, failures and Wilson intervals. The candidate is explicitly selected only by the internal evaluation harness; there is no new browser/API profile override. Consent identity includes each version's exact policy and schema. Old consent and unstarted work fail closed if the operator changes the active profile.

```sh
# Offline artifact checks; no calls, credential or model required.
make eval-groq-prompt-trials-check

# Explicit v4 quality gate; expected to exit nonzero.
uv run --inexact --project services/api python evals/answers/groq-v4-tuning/score.py --gate

# Optional new bounded twenty-call trial; refuses existing files.
# This reuses seen tuning questions and cannot establish fresh acceptance.
uv run --inexact --project services/api python evals/answers/groq-v4-tuning/probe.py --output .data/evals/groq-v4-new.json
```

Next work should test a source-attributed coverage check that distinguishes explicit evidence from inferred status, rather than promote one of these failed profiles. Any further candidate must pass the same tuning gates before a separately frozen unseen evaluation. Local 4B/8B and BGE assets remain installed; Groq remains experimental and M4 stays open.
