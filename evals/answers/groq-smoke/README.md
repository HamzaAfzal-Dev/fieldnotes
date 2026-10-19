# Groq integration smoke

The user requested Groq and configured a credential in a private local file. No credential is present in these records. The app can now use `openai/gpt-oss-120b` through Groq with explicit external consent. **Connectivity/lifecycle work; broader answer quality and M4 acceptance remain open.** [ADR 0035](../../../decisions/0035-optional-groq-draft-provider.md) records the integration and privacy tradeoff.

## Three actual transport calls

All three existing synthetic tuning cases completed once under the first Groq profile, with no repair or automatic retry:

| Case | Actual behavior | Elapsed call time |
| --- | --- | --- |
| Q01 | Supported seven-day retention after ingestion for application event logs | 0.840 s |
| Q27 | Correctly states disagreement and seven versus thirty days; **omits required reasons and explicit unadopted joint-policy qualification** | 0.971 s |
| Q36 | Correct missing-home-address abstention | 0.755 s |

[run.json](run.json) retains the exact synthetic evidence, request/output hashes, provider identity and measured usage. [review.json](review.json) records manual authoring-agent source-context review. These were three already-seen tuning cases, not a fresh holdout or independent human review. Measured usage totals **2,127 tokens**, with **12,711 reserved** under an explicit offline cap of 30,000 tokens. Durations describe these calls, not an end-to-end latency promise or controlled comparison with local models.

## Real PostgreSQL/API/worker lifecycle

[lifecycle.json](lifecycle.json) records an isolated real-provider recovery call in a unique test workspace: queued original cancellation, explicit fresh recovery consent, unchanged pinned evidence, actual prompt/completion usage, durable reread, and deletion clearing both original and recovered runs. It returned `insufficient_evidence` for a phrase-extraction question rather than a complete answer. That result is a semantic limitation, not a lifecycle failure.

The first version of the witness made one known completed call, returned insufficient evidence and stopped at an overly strict complete-status assertion before export/deletion verification. That first call's usage was not exported; the retained report discloses it and its conservative call bound. The witness then explicitly repeated the question in a new synthetic workspace to finish lifecycle checks. Its second insufficient-evidence result, 564 input/78 output tokens, is retained unchanged. This was an explicit diagnostic repeat, not an adapter retry, uncertainty replay or acceptance result. The revised test accepts either validated terminal state while keeping semantic adequacy separate, so abstention cannot prevent testing redaction. No application workspace quota was reset.

## Browser and implementation validation

`make check` passed with **518 backend tests, two opt-in skips**, formatting/lint/types, migration/evaluation checks and a production build. The subsequently added retained smoke check passed separately; the new Groq live witness is skipped in ordinary CI. Ten Chromium answer tests passed, including explicit unchecked external consent, unavailable-credential disablement, source transfer/retention disclosure, mobile reflow and accessibility.

Against the built Groq deployment, authenticated save/index/evidence and actual source-scoped Groq generation passed. The direct/abstention pair and built recovery test skipped because conservative persistent daily budget headroom was insufficient. Those skips are not live passes. Isolated PostgreSQL recovery was exercised separately as described above. Initial built checks also exposed two outdated backend allowlists in the test harness; they were extended to recognize Groq and rerun without changing application quotas.

The credential was accessed only inside provider execution, never printed or written into observations. Ordinary tests use synthetic credentials/HTTP responses. Both local Qwen model installations remain unchanged. The built app uses Groq only through the explicit backend selection; no automatic local-to-cloud routing exists.

## Reproduction

With a private rotated credential configured as in [the setup guide](../../../docs/22-groq-generation.md):

```sh
# New output path each time. This is three already-seen cases, not acceptance.
uv run --inexact --project services/api python evals/answers/groq-smoke/probe.py --output .data/evals/groq-smoke-new.json

# Actual local API/PostgreSQL/worker witness: opt-in, one live call per test execution.
# The output path must be unused; retain/move a previous report before repeating.
FIELDNOTES_LIVE_GROQ=1 uv run --inexact --project services/api pytest services/api/tests/test_groq_live.py -q

# Ordinary offline artifact check, with no provider request.
uv run --inexact --project services/api pytest services/api/tests/test_groq_smoke.py -q
```

The transport probe refuses existing output, saves intent before each call, stops after its first failed call, and conservatively charges unknown usage. The live model is a hosted alias without a pinned weight digest. API schema validity and valid citation IDs do not establish semantic support or answer completeness.
