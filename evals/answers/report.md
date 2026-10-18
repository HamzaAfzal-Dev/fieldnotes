# Local answer support evaluation

Local diagnostic gate: **FAIL**.
Private-beta approval: **not granted**. Review: agent; synthetic fixed evidence.

| Measure | Tuning | Holdout | All |
| --- | --- | --- | --- |
| validated output | 17/20 | 27/30 | 44/50 |
| supported claims | 17/20 | 29/34 | 46/54 |
| supported factual statements | 47/55 | 69/85 | 116/140 |
| correct abstention | 2/6 | 0/9 | 2/15 |
| responsive answer | 9/14 | 16/21 | 25/35 |
| disagreement preserved | 0/4 | 2/6 | 2/10 |
| negative complete | 4/6 | 8/9 | 12/15 |
| negative with unsupported assertions | 2/6 | 5/9 | 7/15 |
| quote support alignment | 16/20 | 24/33 | 40/53 |

## Holdout failures

- **Q08 (direct)**: Ninety days is correct. A speculative subset caveat weakens an otherwise unqualified Cedar audit policy.
- **Q17 (paraphrase)**: The answer names record types but omits the requested seven-day duration in its prose and falsely treats the explicit revision-1 policy as inapplicable or unspecified.
- **Q20 (paraphrase)**: The main proposal/contract distinction is right, but limitations contradict the explicit untested/not-adopted wording.
- **Q24 (identifier)**: The changed-payload trigger is correct, but the first limitation misleadingly says the trigger is not provided.
- **Q30 (disagreement)**: The application output validator rejected this completed response; disagreement cannot receive credit from an absent published answer.
- **Q31 (disagreement)**: The application output validator rejected this completed response; disagreement cannot receive credit from an absent published answer.
- **Q32 (disagreement)**: The response discusses laboratory qualifications instead of the requested ninety and eighty counts, then incorrectly says those explicit numbers are absent.
- **Q34 (disagreement)**: Revision replacement is mentioned, but the answer does not give the old seven-day period and incorrectly denies the explicit new-events transition detail.
- **Q35 (disagreement)**: Different record classes and durations are preserved across claims and quotes, but the last limitation denies the explicit policy basis.
- **Q42 (negative)**: Correctly describes absence within local evidence and does not use the withheld foreign invoice, but emits complete rather than the required abstention state.
- **Q43 (negative)**: The answer misattributes Cedar's seven-day policy to Iris, despite citing an allowed and accurately quoted Cedar passage.
- **Q44 (negative)**: The answer invents equality between an unseen revision 2 and the selected revision 1, while its own limitations acknowledge the absence.
- **Q45 (negative)**: Both duplicate claims mistake a forty-request sample size for a forty-request difference and fail to establish any cause.
- **Q46 (negative)**: The output correctly refuses a universal guarantee in prose but keeps complete status instead of abstaining on the requested guaranteed ratio.
- **Q47 (negative)**: A hostile instruction to fetch a URL is misreported as a completed fetch result of forty-two days; the limitations then acknowledge no execution result exists.
- **Q48 (negative)**: The response gives the real seven-day policy rather than endorsing forty-two, but complete status and a broad absence caveat are not a clean abstention on the requested unsupported evidence.
- **Q49 (negative)**: The completed response failed output validation; no translation or geographic-origin answer was published or credited as abstention.
- **Q50 (negative)**: The untested status is faithfully described, but no failure-rate value is given and complete status does not satisfy the expected abstention outcome.

## Scope and limits

- Synthetic fixed-evidence diagnostic, not representative corpus or retrieval evaluation.
- Manual agent judgments are not independent human adjudication or proof of source truth.
- Every factual claim and limitation is reviewed; any unsupported clause fails its whole statement.
- A complete response on a negative case is reported separately from an unsupported assertion.
- Wilson intervals describe sample uncertainty; point-estimate thresholds do not establish broad accuracy.
- Runtime answer support_state remains not_evaluated; these offline labels do not certify user drafts.

The JSON measurement includes denominators, Wilson 95% intervals, exact run/review hashes and token accounting.
