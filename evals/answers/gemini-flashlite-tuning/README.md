# Gemini 3.5 Flash-Lite tuning result

All twenty original synthetic tuning calls completed. **The profile fails qualification**: 19/20 final outputs validate, 16/18 whole claims are supported, 10/14 answers preserve required facets and 1/4 comparisons is complete. All six no-answer cases abstain correctly and all sixteen emitted exact quotations are supported/relevant. These successes do not override failed gates.

[run.json](run.json) retains exact key-free requests, pinned packets, validated outputs, model versions, usage and elapsed time. Q12 has no usable output; the response body and exact validator-rejection cause were not retained. [review.json](review.json) binds author-agent judgments to every retained statement and required facet. [measurement.json](measurement.json) includes unchanged thresholds, all denominators and Wilson intervals. This is neither independent human review nor fresh acceptance.

Measured usage is 17,522 tokens, with 137,993 reserved under a separate 180,000-token offline cap, no uncertain calls and no retries. All twenty attempts completing does not make the run's `finished` flag true: that flag requires every output to validate. The application remains unchanged, and no local model was removed. The user confirmed this is a free-tier key; no private research text was sent.

See the [complete Gemini report](../gemini-tuning/README.md) for the prior Flash 3.8 availability failure, source-level misses, privacy limits and reproduction commands. Integrity is checked by the shared [scorer](../gemini-tuning/score.py); quality remains a separate nonzero gate.
