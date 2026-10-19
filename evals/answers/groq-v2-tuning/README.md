# Groq v2: explicit comparison instructions

Rejected isolated tuning candidate. Generic comparison-completeness instructions were added to the original policy; model, output schema, limits, twenty evidence packets, gold and rubric were unchanged. All twenty calls completed with verified usage. Support and abstention pass, but only 11/14 answers and 1/4 comparisons retain all required facets. Q27, Q28 and Q29 remain incomplete. This version is not active in the application.

[Exact requests and outputs](run.json), [manual source review](review.json) and [recomputed measurement](measurement.json) are retained. The authoring agent reviewed every actual claim and limitation; this is not independent review or fresh acceptance. Usage: 22,084 actual tokens, 125,233 reserved under a separate 180,000-token offline cap, no uncertain calls or retries. No private notes were used and no local models were removed.

See the [combined protocol and results](../groq-v4-tuning/README.md). Run `uv run --inexact --project services/api python evals/answers/groq-v2-tuning/score.py` for offline integrity verification; add `--gate` for the expected nonzero quality result.
