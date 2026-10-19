# Groq v3: source context fields

Rejected isolated tuning candidate. A required nullable reason, evidence status and qualification are requested with each claim; the server joins every generated field into visible text before ordinary citation/output validation. Model, limits, twenty original tuning packets, gold and thresholds remain unchanged. This version is not active in the application.

All twenty calls completed. All 19 claims and six factual limitations are source-supported, with 6/6 correct abstentions. Complete answers improve to 12/14 and complete comparisons to 2/4, still failing the existing requirements. Q27 now preserves reasons and unadopted policy status, but Q28 omits untested status and Q29 omits the shared-sample basis. Q03's one actual quotation is supported and relevant. Some output repeats facts or contains sentence fragments, all retained in full.

[Requests, raw fields and assembled outputs](run.json), [manual source review](review.json) and [measurement](measurement.json) remain inspectable. The authoring agent reviewed every actual statement; this is not independent or fresh acceptance. Usage: 23,514 actual tokens, 127,853 reserved under a separate 180,000-token offline cap, no uncertain calls or retries. No private notes were used and no local models were removed.

See the [combined protocol and results](../groq-v4-tuning/README.md). Run `uv run --inexact --project services/api python evals/answers/groq-v3-tuning/score.py` for offline integrity verification; add `--gate` for the expected nonzero quality result.
