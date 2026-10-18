# ADR 0027 — Source-reviewed answer evaluation

Status: Accepted for local diagnostic evaluation; M4 quality acceptance blocked.

## Decision

Evaluate the default pinned local generation configuration on 50 frozen synthetic questions with exact allowed evidence, stratified 20/30 tuning/holdout splits and fixed thresholds. Reuse the production bounded subprocess, prompt and output validator. Keep inference opt-in and separate from ordinary CI, application data and workspace quotas. Persist intent before each call, conservatively charge ambiguous work, reject mixed-configuration resume, and never automatically retry uncertain calls. Retain policy/profile/budget snapshots so historical evidence can still be checked after future prompt changes.

Bind explicit source-context judgments to every claim and limitation, actual output, allowed anchors and run digest. Report semantic support, output validity, correct abstention, responsive coverage and preserved disagreement separately. Exact quotes and allowed IDs are necessary structural checks, not semantic proof. Include denominators, uncertainty, per-case failures and quote-relevance diagnostics. No empty-claim perfect scores, post-observation threshold changes or automatic model judges.

## Observed consequence

The real local run uses 50 calls and 30,189 measured tokens. All six frozen holdout gates fail: 27/30 validated outputs, 29/34 supported claims, 69/85 supported factual statements including limitations, 0/9 correct abstentions, 16/21 responsive answers and 2/6 preserved comparisons. The Codex author reviewed the evidence; this is neither an independent human assessment nor a representative-domain acceptance study. No private-beta approval is granted.

`make check` verifies retained artifacts offline. `make eval-answers-gate` separately requires quality to pass and currently exits nonzero. A green integrity check must not be described as quality acceptance. The evaluation delivery group is complete; the remaining M4 acceptance group requires quality remediation and a fresh unseen holdout. The examined holdout becomes a retained regression. No application provider, prompt, model, quota, schema or UI behavior changes in this decision.

See [protocol and commands](../evals/answers/README.md), [report](../evals/answers/report.md) and [review packet](../evals/answers/review-packet.md). Existing lifecycle/persistence/browser checks remain separate. Wider domain coverage, appropriate independent human review and production/private-data gates remain in M5.
