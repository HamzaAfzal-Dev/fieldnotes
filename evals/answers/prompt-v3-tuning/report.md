# Local answer support evaluation

Local diagnostic gate: **NOT EVALUATED (tuning only)**.
Private-beta approval: **not granted**. Review: agent; synthetic fixed evidence.

| Measure | Tuning | Holdout | All |
| --- | --- | --- | --- |
| validated output | 20/20 | 0/0 | 20/20 |
| supported claims | 17/17 | 0/0 | 17/17 |
| supported factual statements | 23/25 | 0/0 | 23/25 |
| correct abstention | 6/6 | 0/0 | 6/6 |
| responsive answer | 11/14 | 0/0 | 11/14 |
| disagreement preserved | 1/4 | 0/0 | 1/4 |
| negative complete | 0/6 | 0/0 | 0/6 |
| negative with unsupported assertions | 0/6 | 0/0 | 0/6 |
| quote support alignment | 0/0 | 0/0 | 0/0 |

## Holdout failures

Holdout not run; this tuning-only diagnostic cannot grant acceptance.

## Tuning failures

- **Q27 (disagreement)**: The two recommendations and their difference are preserved, but the answer omits reduced storage versus investigations and the explicit non-adopted-joint-policy qualification required by the frozen facets.
- **Q28 (disagreement)**: The output abstains on an answerable comparison and falsely denies evidence sufficiency despite explicit distinct values in the supplied passages.
- **Q29 (disagreement)**: The output abstains on an answerable comparison and falsely denies evidence sufficiency despite explicit distinct values in the supplied passages.

## Scope and limits

- Synthetic fixed-evidence diagnostic, not representative corpus or retrieval evaluation.
- Manual agent judgments are not independent human adjudication or proof of source truth.
- Every factual claim and limitation is reviewed; any unsupported clause fails its whole statement.
- A complete response on a negative case is reported separately from an unsupported assertion.
- Wilson intervals describe sample uncertainty; point-estimate thresholds do not establish broad accuracy.
- Runtime answer support_state remains not_evaluated; these offline labels do not certify user drafts.

The JSON measurement includes denominators, Wilson 95% intervals, exact run/review hashes and token accounting.
