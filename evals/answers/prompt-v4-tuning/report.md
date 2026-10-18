# Local answer support evaluation

Local diagnostic gate: **NOT EVALUATED (tuning only)**.
Private-beta approval: **not granted**. Review: agent; synthetic fixed evidence.

| Measure | Tuning | Holdout | All |
| --- | --- | --- | --- |
| validated output | 20/20 | 0/0 | 20/20 |
| supported claims | 19/20 | 0/0 | 19/20 |
| supported factual statements | 25/27 | 0/0 | 25/27 |
| correct abstention | 6/6 | 0/0 | 6/6 |
| responsive answer | 11/14 | 0/0 | 11/14 |
| disagreement preserved | 1/4 | 0/0 | 1/4 |
| negative complete | 0/6 | 0/0 | 0/6 |
| negative with unsupported assertions | 0/6 | 0/0 | 0/6 |
| quote support alignment | 0/0 | 0/0 | 0/0 |

## Holdout failures

Holdout not run; this tuning-only diagnostic cannot grant acceptance.

## Tuning failures

- **Q27 (disagreement)**: The duration difference is supported, but the answer omits recommendation rationales and non-adopted-policy qualifications, and adds an unsupported litres-per-truck statement copied from the demonstration context.
- **Q28 (disagreement)**: The output abstains on an answerable comparison and falsely denies evidence sufficiency despite explicit distinct values in the supplied passages.
- **Q29 (disagreement)**: The answer preserves ninety versus eighty, opposed recommendations and the absent established explanation, but omits the shared hundred-sample denominator required by the frozen facets.

## Scope and limits

- Synthetic fixed-evidence diagnostic, not representative corpus or retrieval evaluation.
- Manual agent judgments are not independent human adjudication or proof of source truth.
- Every factual claim and limitation is reviewed; any unsupported clause fails its whole statement.
- A complete response on a negative case is reported separately from an unsupported assertion.
- Wilson intervals describe sample uncertainty; point-estimate thresholds do not establish broad accuracy.
- Runtime answer support_state remains not_evaluated; these offline labels do not certify user drafts.

The JSON measurement includes denominators, Wilson 95% intervals, exact run/review hashes and token accounting.
