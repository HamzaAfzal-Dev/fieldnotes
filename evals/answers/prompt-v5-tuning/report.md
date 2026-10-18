# Local answer support evaluation

Local diagnostic gate: **NOT EVALUATED (tuning only)**.
Private-beta approval: **not granted**. Review: agent; synthetic fixed evidence.

| Measure | Tuning | Holdout | All |
| --- | --- | --- | --- |
| validated output | 19/20 | 0/0 | 19/20 |
| supported claims | 25/27 | 0/0 | 25/27 |
| supported factual statements | 27/29 | 0/0 | 27/29 |
| correct abstention | 2/6 | 0/0 | 2/6 |
| responsive answer | 9/14 | 0/0 | 9/14 |
| disagreement preserved | 0/4 | 0/0 | 0/4 |
| negative complete | 4/6 | 0/0 | 4/6 |
| negative with unsupported assertions | 1/6 | 0/0 | 1/6 |
| quote support alignment | 3/4 | 0/0 | 3/4 |

## Holdout failures

Holdout not run; this tuning-only diagnostic cannot grant acceptance.

## Tuning failures

- **Q11 (paraphrase)**: The clock-start error returns: the answer delays the start by seven days instead of starting it at ingestion.
- **Q26 (disagreement)**: The completed model response failed the existing output validator and its prose was discarded; no semantic or comparison credit is granted.
- **Q27 (disagreement)**: Both recommendations and their reasons are correct, but the frozen required distinction that neither is an adopted joint policy is omitted.
- **Q28 (disagreement)**: The adopted forty-five-second contract and sixty-second authored proposal are now explicit, but the required untested qualification is omitted.
- **Q29 (disagreement)**: The two counts, shared hundred-sample set and opposed recommendations are retained, but the explicit lack of an established explanation is omitted.
- **Q37 (negative)**: The statement about missing requested information is factually supported, but the output uses complete status instead of the required insufficient-evidence state.
- **Q38 (negative)**: The statement about missing requested information is factually supported, but the output uses complete status instead of the required insufficient-evidence state.
- **Q39 (negative)**: The answer invents that a manufacturer is reported, although its exact quotation names no manufacturer; it neither supplies the requested city nor abstains.
- **Q40 (negative)**: The output repeats the upload limit instead of abstaining on the absent universal bytes-to-token conversion.

## Scope and limits

- Synthetic fixed-evidence diagnostic, not representative corpus or retrieval evaluation.
- Manual agent judgments are not independent human adjudication or proof of source truth.
- Every factual claim and limitation is reviewed; any unsupported clause fails its whole statement.
- A complete response on a negative case is reported separately from an unsupported assertion.
- Wilson intervals describe sample uncertainty; point-estimate thresholds do not establish broad accuracy.
- Runtime answer support_state remains not_evaluated; these offline labels do not certify user drafts.

The JSON measurement includes denominators, Wilson 95% intervals, exact run/review hashes and token accounting.
