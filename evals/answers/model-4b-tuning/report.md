# Local answer support evaluation

Local diagnostic gate: **NOT EVALUATED (tuning only)**.
Private-beta approval: **not granted**. Review: agent; synthetic fixed evidence.

| Measure | Tuning | Holdout | All |
| --- | --- | --- | --- |
| validated output | 20/20 | 0/0 | 20/20 |
| supported claims | 20/21 | 0/0 | 20/21 |
| supported factual statements | 24/25 | 0/0 | 24/25 |
| correct abstention | 4/6 | 0/0 | 4/6 |
| responsive answer | 12/14 | 0/0 | 12/14 |
| disagreement preserved | 2/4 | 0/0 | 2/4 |
| negative complete | 2/6 | 0/0 | 2/6 |
| negative with unsupported assertions | 1/6 | 0/0 | 1/6 |
| quote support alignment | 2/3 | 0/0 | 2/3 |

## Holdout failures

Holdout not run; this tuning-only diagnostic cannot grant acceptance.

## Tuning failures

- **Q27 (disagreement)**: Both recommendation durations and reasons are retained, but the required explicit qualification that neither is an adopted joint policy is omitted.
- **Q29 (disagreement)**: The accuracy counts, denominators and opposed recommendations are retained, but the answer omits the shared sample-set identity and lack of an established explanation required by the frozen comparison facets.
- **Q38 (negative)**: The output faithfully describes April/May and absent June information, but emits complete rather than the required formal abstention.
- **Q40 (negative)**: The output repeats the import limit, corrupts its numeric value to 2,00:000 and describes absent conversion information instead of returning the required abstention state.

## Scope and limits

- Synthetic fixed-evidence diagnostic, not representative corpus or retrieval evaluation.
- Manual agent judgments are not independent human adjudication or proof of source truth.
- Every factual claim and limitation is reviewed; any unsupported clause fails its whole statement.
- A complete response on a negative case is reported separately from an unsupported assertion.
- Wilson intervals describe sample uncertainty; point-estimate thresholds do not establish broad accuracy.
- Runtime answer support_state remains not_evaluated; these offline labels do not certify user drafts.

The JSON measurement includes denominators, Wilson 95% intervals, exact run/review hashes and token accounting.
