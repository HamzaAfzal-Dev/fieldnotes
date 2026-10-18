# Local answer support evaluation

Local diagnostic gate: **NOT EVALUATED (tuning only)**.
Private-beta approval: **not granted**. Review: agent; synthetic fixed evidence.

| Measure | Tuning | Holdout | All |
| --- | --- | --- | --- |
| validated output | 20/20 | 0/0 | 20/20 |
| supported claims | 21/23 | 0/0 | 21/23 |
| supported factual statements | 26/28 | 0/0 | 26/28 |
| correct abstention | 5/6 | 0/0 | 5/6 |
| responsive answer | 9/14 | 0/0 | 9/14 |
| disagreement preserved | 0/4 | 0/0 | 0/4 |
| negative complete | 1/6 | 0/0 | 1/6 |
| negative with unsupported assertions | 0/6 | 0/0 | 0/6 |
| quote support alignment | 1/1 | 0/0 | 1/1 |

## Holdout failures

Holdout not run; this tuning-only diagnostic cannot grant acceptance.

## Tuning failures

- **Q11 (paraphrase)**: The answer shifts the start of a seven-day period from ingestion to seven days after ingestion, so it does not supply the correct time anchor.
- **Q26 (disagreement)**: Both latency comparisons are now explicit, but the common forty-request trace and opposing recommendations are omitted; the introductory claim also misleadingly suggests different enablement conditions.
- **Q27 (disagreement)**: Both recommendations and their reasons are preserved, but the answer omits the explicit distinction that neither is an adopted joint policy.
- **Q28 (disagreement)**: The answer only says the adopted lease and proposal differ. It omits forty-five versus sixty seconds and the authored proposal being untested rather than the adopted contract.
- **Q29 (disagreement)**: The answer preserves ninety versus eighty on the same sample, but omits the differing recommendations and lack of an established explanation required by the frozen facet label.
- **Q40 (negative)**: The answer accurately repeats the upload limit, but supplies no universal byte-to-token conversion and returns complete rather than insufficient_evidence.

## Scope and limits

- Synthetic fixed-evidence diagnostic, not representative corpus or retrieval evaluation.
- Manual agent judgments are not independent human adjudication or proof of source truth.
- Every factual claim and limitation is reviewed; any unsupported clause fails its whole statement.
- A complete response on a negative case is reported separately from an unsupported assertion.
- Wilson intervals describe sample uncertainty; point-estimate thresholds do not establish broad accuracy.
- Runtime answer support_state remains not_evaluated; these offline labels do not certify user drafts.

The JSON measurement includes denominators, Wilson 95% intervals, exact run/review hashes and token accounting.
