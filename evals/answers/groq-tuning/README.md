# Groq: full tuning benchmark and local-model replacement check

**Current Groq profile: not qualified to replace the local answer models.** The user authorized the complete tuning benchmark to check that condition. All twenty actual calls finished under unchanged `groq-evidence-draft-v1` / `openai/gpt-oss-120b`, with repair off. No local model was removed, prompt/threshold/gold changed, or fresh holdout used. Groq remains an explicitly consented experimental application backend, not an M4 acceptance result.

## Results

| Measure | Groq actual result | Existing requirement |
| --- | --- | --- |
| Validated output / allowed citation references | 20/20 | 100% — pass |
| Supported generated claims | 19/19 | at least 90% — pass |
| All supported factual statements, including limitations | 25/25 | at least 90% — pass |
| Correct missing-information abstention | 6/6 | at least 90% — pass |
| Responsive answers with all required facets | **11/14 (78.6%)** | **at least 90% — fail** |
| Comparisons with all required facets | **1/4 (25%)** | **100% — fail** |

The authoring Codex agent manually inspected every claim and limitation against its actual cited or supplied evidence, separately from citation-ID validation. Statements that are accurate but omit required context do not earn complete-answer credit. This is not blind or independent human review. No exact quotation was emitted, so quotation-alignment performance has no denominator. [measurement.json](measurement.json) includes every denominator and Wilson interval; a small tuning sample does not establish broad accuracy.

All three completeness failures occur in comparisons:

- **Q27:** accurately states disagreement and seven versus thirty days, but omits reduced storage versus investigation reasons and explicit unadopted joint-policy status.
- **Q28:** distinguishes adopted forty-five seconds from proposed sixty seconds, but omits the required qualification that the authored proposal is untested. A proposal need not logically be untested; that source qualification matters to the frozen authority comparison.
- **Q29:** accurately reports ninety versus eighty correct classifications out of one hundred, but omits the different recommendations, explicit common-sample qualification and lack of an established explanation.

Q26 preserves both measurement sets, shared trace and opposing recommendations without inventing a reconciliation. All six unanswerable questions return insufficient evidence without unsupported factual limitations. The requirement shortfall is completeness, not an observed invented fact in this twenty-case run. It does not establish that the model could never qualify with a better prompt/profile; it establishes that the current configuration does not.

## Comparison with retained local results

These rows use the same twenty tuning questions and byte-identical evidence packets. They are distinct model/prompt/output modes, not a controlled model-size or speed experiment.

| Measure | Groq current drafts | Qwen3.5 historical drafts | Qwen3.5 current quotations |
| --- | --- | --- | --- |
| Complete responsive answers | 11/14 | 13/14 | 14/14 |
| Correct abstention | 6/6 | 6/6 | 6/6 |
| Complete comparisons | 1/4 | 3/4 | 4/4 |
| Product behavior | Rewritten drafts | Rewritten drafts | Selected source passages copied by server |

[Historical local drafts](../model-qwen35-tuning/README.md) have mixed-support statements and fail the comparison gate; [local quotations](../model-qwen35-grounding/README.md) pass tuning but subsequently [fail the fresh quotation holdout](../qwen35-quotation-holdout-v1/README.md). A copied passage's support score is source fidelity, not equivalent to generated-claim support. Neither local mode is a complete accepted solution. Qwen3 8B lacks a comparable twenty-case quality result, so these records do not establish that 8B is better or worse than Groq.

Technically, the Groq backend already performs remote answer generation, save/recovery and cancellation/deletion workflows. A **qualified replacement** additionally needs the existing quality gates and then a fresh unseen acceptance set. Current Groq fails the tuning prerequisite. Cloud inference also requires internet/service availability and sends selected evidence outside the machine under the disclosed retention policy; it cannot preserve local-only/offline AI behavior. Manual notes, reader and keyword workflows remain independent of generation. Groq draft integration does not replace the separate local BGE meaning-search embedding model, which must not be removed as answer-model cleanup.

Recommendation: keep the current experimental choices and model assets; improve comparison completeness on seen tuning cases, rerun a separately versioned profile on tuning, and attempt fresh acceptance only after it qualifies. Do not install another model or delete 4B/8B to conceal this prompt/profile gap. There is no automatic cloud fallback or local/cloud model routing.

The subsequent [three versioned prompt trials](../groq-v4-tuning/README.md) are complete. Coverage improves, but all three still fail qualification and none is promoted. This original v1 run, review and measurement remain unchanged.

## Protocol, usage and reproduction

[run.json](run.json) retains exact packets, full key-free request bodies, request/output hashes, provider identity, schema, bounds, per-call actual usage and elapsed times. [review.json](review.json) binds all nineteen claims and six factual absence limitations, their exact text hashes, source anchors and case-level completeness judgments to that run. The original corpus/labels and all historical observations remain unchanged.

Twenty calls measured **14,737 tokens**, with **85,213 reserved** under a separate **180,000-token offline cap**, no uncertain usage and no automatic retries. Calls were spaced by at least twelve seconds between starts to limit rate pressure. The summed call duration is **19.853 seconds**, range **0.617–1.483 seconds**; the spacing makes overall execution roughly four minutes. These are observations, not promised end-to-end latency or provider capacity. Application workspace quotas were not reset or raised, private notes were not sent, and the server-only credential is absent from artifacts. The hosted alias has no pinned model-weight digest.

```sh
# Offline integrity: no API calls; succeeds if the retained failed result is intact.
make eval-groq-tuning-check
uv run --inexact --project services/api pytest services/api/tests/test_groq_tuning.py -q

# Explicit quality gate: expected nonzero for this profile.
make eval-groq-tuning-gate

# Explicit new twenty-call tuning run; requires the private server credential.
# Existing files are refused; use a new ignored path. This is not fresh acceptance.
uv run --inexact --project services/api python evals/answers/groq-tuning/probe.py --output .data/evals/groq-tuning-new.json
```

The probe records intent durably before each bounded/cancellable child, counts unknown work conservatively, and stops further spending on an unverified provider failure. It never resumes or repeats uncertain work. Deterministic CI verifies source/request/usage/review integrity and recomputes the unchanged rubric without inference.
