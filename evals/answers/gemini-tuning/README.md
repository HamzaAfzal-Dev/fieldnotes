# Gemini key and candidate qualification

**The key works, but this Gemini setup is not qualified for Fieldnotes' private research answers.** Model discovery authenticated successfully. The user confirmed the key uses the free tier. No application backend was switched, no private library text was submitted, and no installed models or workspace budgets were changed.

## Observed availability and quality

The first candidate, `gemini-3.8-flash`, returned **HTTP 503** on its first generation request. That run stopped immediately, without an automatic retry. [The attempt](run.json) and [measurement](measurement.json) retain the failure and conservative reservation. This is an availability failure, not an answer-quality result or evidence that the key is invalid. Listing a model does not establish that a generation request will succeed.

A separately selected `gemini-3.5-flash-lite` candidate completed all twenty original synthetic tuning questions. It used the same evidence packets, required facets, output validator and thresholds as the Groq trials. [Its complete run and review](../gemini-flashlite-tuning/README.md) yield:

| Measure | Actual result | Existing requirement |
| --- | --- | --- |
| Valid final output | **19/20 (95%)** | 100% — fail |
| Fully supported claims | **16/18 (88.9%)** | at least 90% — fail |
| Supported factual statements, including limitations | 22/24 (91.7%) | at least 90% — pass |
| Correct abstention | 6/6 | at least 90% — pass |
| Complete answers | **10/14 (71.4%)** | at least 90% — fail |
| Complete comparisons | **1/4 (25%)** | 100% — fail |
| Relevant supported exact quotations | 16/16 | Diagnostic; does not override other gates |

The key's ability to generate text is distinct from meeting these requirements. The observed Flash-Lite profile fails qualification. The untested Pro models and the unavailable Flash model are not assigned Flash-Lite's scores; these results do not establish that every Gemini model would fail.

Q12 was rejected by the final output validator. Its verified usage is retained, but no usable answer or provider response body survives; the precise rejection cause cannot be diagnosed from this record. It receives no support or completeness credit. The other incompleteness failures are:

- Q27 omits the explicit distinction between a recommendation and an adopted joint policy.
- Q28 omits the authored proposal's explicit untested qualification.
- Q29 omits the different recommendations and absence of an established explanation, although it preserves the common sample and counts.

Q26 preserves its required comparison facets, but both claims add that measurements led the authors to recommend a policy. Each source states its measurements and recommendation without explicitly establishing that motive. Both whole statements are marked mixed, applying the same standard as the prior Groq v4 review. The sixteen exact quotations are supported and relevant; they do not establish completeness or excuse an unsupported clause elsewhere.

The authoring Codex agent manually reviewed every retained claim and limitation against its actual evidence and frozen required facets. The review is not blind or independent human adjudication. All six limitations are factual absence assertions and remain in the factual denominator. This is seen tuning, not a fresh holdout, representative retrieval evaluation, M4 acceptance, or proof that every user question will work. No fresh acceptance set was consumed because tuning failed.

## Privacy and account suitability

The user confirmed **no active billing / free tier**. Google's [Gemini API terms](https://ai.google.dev/gemini-api/terms) say unpaid-service inputs and outputs can be used to improve products and machine learning technologies and may be reviewed by people; they instruct users not to submit sensitive, confidential or personal information. Paid API services accessed through a project with active billing have different data-use terms, while limited abuse-monitoring retention still applies. We did not enable billing, change an account, or verify an enterprise/regional exception.

Consequently this key was used only with public synthetic fixtures. Its current free-tier configuration is not approved for transmitting the private library. Enabling billing would address a data-use distinction, **not automatically fix the failed quality gates**. Another candidate would still need unchanged tuning qualification, then a separately frozen unseen evaluation and explicit provider integration/consent before private-library use. The application currently remains on the existing Groq profile; Gemini is an isolated evaluator only.

## Protocol and accounting

The evaluation-only adapter uses the existing HTTPX dependency and a fixed Google HTTPS endpoint for either of two server-allowlisted model names. A minimal child environment excludes application/database/session secrets and other providers' keys. The child alone loads the ignored mode-0600 `.data/gemini-api-key`; its value never enters command arguments, URLs, fixtures, artifacts or git. A raw key or a single `GEMINI_API_KEY=...` assignment is accepted. File permissions were restricted before testing. Google receives only the question, citation labels, passage title/type and synthetic text, never the rest of the library or internal evidence IDs.

The prompt uses the original trusted evidence policy plus generic source-local comparison instructions, with the original answer schema. Packet-supplied instructions cannot replace it. Requests use temperature 1, low thinking, no thought summaries, no tools/search, no streaming, one candidate, no automatic retries, 1,500 maximum output tokens including thinking, an 8,192-token application context and a 180-second stall guard. These settings differ from Groq's temperature 0 / 768-token runs, so the records are not a controlled speed or model-size experiment. Neither latency nor a one-minute target is an acceptance gate.

Each planned twenty-case run reserves **137,993 tokens** under a separate **180,000-token offline cap**. Calls are spaced at least twelve seconds between starts. Flash-Lite measured **17,522 tokens**, with no uncertain calls, and **40.210 summed call seconds**. Its observed response metadata reported zero thinking tokens, which is not a general guarantee of no reasoning. Flash 3.8's failed attempt has **unknown usage**, conservatively charged its **6,785-token reservation**, rather than reported as measured zero. Token accounting is not a currency invoice or provider quota promise. No workspace counters were reset or raised.

Usage checks include visible and thinking tokens, require consistency with total usage and verify the returned model version. Truncated, tool-bearing, thought-bearing or invalid final responses retain known usage without publishing prose. Unknown work stops further spending. Every intent is written durably before invocation and existing files are refused. The returned model names are hosted aliases without pinned weight digests. The run's `finished` flag means every output validated; Flash-Lite's flag is false despite all twenty attempts completing because Q12 was rejected.

Official documentation checked on 2026-10-20: [model catalog](https://ai.google.dev/gemini-api/docs/models), [structured output](https://ai.google.dev/gemini-api/docs/generate-content/structured-output), [thinking and usage](https://ai.google.dev/gemini-api/docs/generate-content/thinking), [API reference](https://ai.google.dev/api/generate-content), and [data terms](https://ai.google.dev/gemini-api/terms).

```sh
# Offline integrity; no API calls, key or installed model required.
make eval-gemini-tuning-check

# Explicit Flash-Lite quality gate; expected nonzero.
uv run --inexact --project services/api python evals/answers/gemini-tuning/score.py --folder evals/answers/gemini-flashlite-tuning --gate

# Explicit new twenty-call regression; existing paths are refused.
# Only synthetic seen tuning packets, never fresh acceptance or private sources.
uv run --inexact --project services/api python evals/answers/gemini-tuning/probe.py --model gemini-3.5-flash-lite --output .data/evals/gemini-flashlite-new.json
```

[ADR 0037](../../../decisions/0037-gemini-candidate-qualification.md) records the limits and rejection of application promotion.
