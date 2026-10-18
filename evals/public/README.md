# Public technical research corpus

This offline diagnostic tests research over actual published technical writing. It supplements the frozen synthetic suites; it does not establish representative-user acceptance. The fifty questions and exact evidence labels were authored by the implementation agent and frozen before the first retrieval run. **Codex source/context review is complete for local M3; independent human review remains a broader-release gate.** See the [current local acceptance](#user-requested-agent-review--local-m3-acceptance). The first observation below predates retrieval changes; later controlled experiments are recorded separately. Source bytes, questions and labels remain unchanged.

## Sources and permission

The twelve source records contain eleven distinct, unmodified UTF-8 Markdown documents, stored with `.txt` extensions so repository documentation tooling does not treat upstream links or template directives as project documentation. Original code includes and linked pages are not expanded. One pgvector document is deliberately duplicated into an isolated workspace. All fixture identities, sessions, revisions and workspace memberships are invented; the source writing is real public material.

- Ten FastAPI documentation pages at release 0.115.0, commit `40e33e492dbf4af6172997f4e3238a32e56cbe26`, under the [upstream MIT license](https://github.com/fastapi/fastapi/blob/40e33e492dbf4af6172997f4e3238a32e56cbe26/LICENSE): concurrency, dependencies, yield cleanup, background tasks, CORS, testing, response models, WebSockets, middleware and lifespan.
- pgvector 0.8.0 README at commit `2627c5ff775ae6d7aef0c430121ccf857842d2f2`, under the [upstream PostgreSQL license](https://github.com/pgvector/pgvector/blob/2627c5ff775ae6d7aef0c430121ccf857842d2f2/LICENSE).

[The corpus catalog](corpus.json) records each immutable upstream URL, source SHA-256, license URL, local license copy and license SHA-256. Both licenses are reproduced under `licenses/`. The loader requires same-repository/same-commit source and license URLs, explicit public origin/schema, bounded repository paths, matching hashes, canonical NFC/LF bytes, exact gold offsets and accessible gold scope. Corpus fingerprints include catalog bytes, source bytes and license bytes. Evaluation never downloads or follows these URLs.

These pinned historical docs are research evidence, not current implementation guidance or dependency recommendations. Redistribution permission applies to this fixture set; it does not authorize importing arbitrary private documents or web crawling.

## Questions, review and execution

[The fifty cases](cases.json) contain 43 answerable and 7 negative questions, split into 20 tuning and 30 holdout cases. They include natural paraphrases, exact identifiers, source/collection/tag restrictions and a second workspace. The existing starter/stress suites retain authored-note, adversarial, Unicode, deletion and profile coverage; this smaller public sample does not replace those checks.

Gold spans identify a specific directly relevant passage rather than every potentially relevant passage. An independent reviewer should check question clarity, complete support, alternative valid evidence, negative scope, split independence and how well these topics reflect intended users. Visible holdout labels are fixed evaluation fixtures, not a blind benchmark. After that review, record a new version and an explicit baseline-adoption decision. The runner currently refuses `--record-baseline` for this dataset.

```sh
make eval-retrieval-public  # actual PostgreSQL + authenticated API, no model
make eval-semantic-public  # optional installed local BGE-small model
make eval-hybrid-public    # same fixed cases, real local model
```

Run `make semantic-setup` first if the optional model is absent. Ordinary CI never downloads model assets. Each command creates and cleans a disposable loopback database and private temporary originals; reports go to ignored `.data/evals/public-{lexical,semantic,hybrid}-latest.json`. Candidate scope and exact returned evidence are audited independently. Reports contain fixture handles, hashes, offsets and metrics, not source bodies or question text.

The ordinary test suite validates the entire public fixture and runs all fifty keyword queries against real PostgreSQL. It tests source/license tampering, unsafe paths, mutable or mismatched upstream revisions, incorrect origin/schema, missing attribution, inaccessible gold and refusal to overwrite reviewed baselines. Existing synthetic per-case baselines and the exact legacy-query oracle are unchanged.

Parser fidelity is excluded: the runner seeds canonical text and uses the production chunker, index publication, embeddings and search/evidence APIs. Unexpanded Markdown directives differ from a rendered reader. The corpus has 59 chunks, so it is a quality diagnostic with long-document passages, not a capacity benchmark. The three-per-document diversity policy still applies; missing a late gold passage can therefore occur even when a document is retrieved. Retrieval candidates never establish answer support or abstention.

## First observation — 2026-10-18

| Mode | Gold-span Recall@5 / @10 / @20 | MRR@20 | Negative cases with candidates | Scope/provenance violations |
| --- | --- | --- | --- | --- |
| lexical | 0.047 / 0.047 / 0.047 | 0.047 | 0 / 7 | 0 / 0 |
| semantic | 0.651 / 0.651 / 0.651 | 0.502 | 7 / 7 | 0 / 0 |
| hybrid | 0.628 / 0.628 / 0.628 | 0.512 | 7 / 7 | 0 / 0 |

[The recorded observation](measurement.json) contains fixture/evaluator/chunker/model identities, split metrics and all missed case IDs, without private text or runtime timing. It is a measured observation, not an adopted regression baseline. The raw reports retain exact ranked ranges locally. This first observation remains recorded unchanged as the pre-fix comparison.

Hybrid misses Q02, Q03, Q11, Q12, Q15, Q23, Q24, Q25, Q33, Q34, Q35, Q36, Q37, Q39, Q40 and Q42 at all three cutoffs. The labeled document is present for each of these misses, but its returned passage does not cover the gold span. Adjacent 600-character chunk overlap, suppression of overlapping hits, the three-passages-per-document cap, model ranking and long-chunk vector pooling are candidates for controlled follow-up experiments; these measurements alone do not isolate the cause. Increasing the result cutoff alone did not recover the missing evidence. Keyword matching is strict over query terms, so these mostly natural-language questions are difficult for the existing lexical mode. Seven unsupported questions still receive semantic/hybrid candidates, which cannot be presented as supported answers.

**The proposed 0.85 Recall@10 target is not met.** Keep M3 quality acceptance open. Review labels and alternative evidence first, then measure any retrieval change on the tuning cases while preserving the fixed holdout and both synthetic regression suites. No parser, ranking, model profile, production latency or hosted acceptance claim follows from this run.

## Evidence-preserving selection — 2026-10-18

[ADR 0018](../../decisions/0018-evidence-preserving-passage-selection.md) fixes strict overlap suppression for effective semantic/hybrid results. Adjacent passages that add evidence now survive, while fully contained passages are suppressed and the three-per-document cap remains. Model, embeddings, canonical chunks, question text and gold spans are unchanged. Keyword selection and both synthetic lexical baselines are unchanged. Non-keyword v2 cursors require a fresh search; exact old evidence handles remain readable through their normal access checks.

The controlled twenty-question tuning run isolates five losses: Q03, Q11, Q15, Q33 and Q37 had gold vector candidates discarded by the old selection policy. The change recovers all five, raising tuning hybrid Recall@10 from 0.55 to 0.80 and MRR@20 from 0.429 to 0.531. Four tuning misses have no gold in either bounded branch. One tuning case, Q13, moves its first relevant passage from rank 2 to rank 3 because an additional passage now precedes it; aggregate MRR improves despite that local regression. The policy was then fixed before running the complete sample; there was no further tuning against the full/holdout results. These visible, previously measured holdout labels are not a blind benchmark.

| Mode | Recall@5 | Recall@10 / @20 | MRR@20 | Holdout Recall@10 | Negative cases with candidates |
| --- | --- | --- | --- | --- | --- |
| semantic | 0.791 | 0.837 / 0.837 | 0.576 | 0.870 | 7 / 7 |
| hybrid | 0.814 | 0.837 / 0.837 | 0.601 | 0.870 | 7 / 7 |

Full hybrid Recall@10 improves from 0.628 to 0.837 and MRR@20 from 0.512 to 0.601. Both modes pass candidate/final scope and exact evidence audits. The remaining seven misses in each mode are Q23, Q24, Q25, Q35, Q36, Q39 and Q42: none has a gold passage in either bounded candidate pool. No gold candidate is now lost from the final returned evidence in this sample. Inspect candidate ranking, the per-document candidate cap and long-chunk embedding granularity next; changing output selection or the display cutoff again cannot recover these absent candidates.

[The second recorded observation](selection-v3-measurement.json) preserves model/fixture identities, split metrics, tuning comparison, remaining misses and candidate-coverage diagnostics. It supplements the unchanged first observation. The existing duplicate-burden hit fraction rises to 0.386 because it counts all overlapping adjacent passages. The repeated portion is approximately 7% of returned passage characters (summed per case and same document, using interval unions). Shared context is the deliberate tradeoff for retaining additional evidence; exact quotations are never trimmed or merged.

For faster controlled iteration while retaining the whole indexed corpus:

```sh
uv run --inexact --project services/api python -m fieldnotes.retrieval.evaluation_runner --suite public --split tuning --mode hybrid
```

This writes `public-hybrid-tuning-latest.json` and records `evaluated_split=tuning`; the full corpus/case digests still identify the fixed complete files. `--split holdout` is also available for explicit measurement. Partial synthetic baseline evaluation is refused.

**Overall Recall@10 is still below 0.85 and independent label review is pending.** The 0.870 holdout result alone does not close quality acceptance. Model candidates on all seven negative questions still establish neither support nor abstention. Representative load and real-model cutover remain separate M3 gates.

## Hybrid empty-keyword fallback — 2026-10-18

[ADR 0019](../../decisions/0019-hybrid-empty-keyword-fallback.md) adds broader lexical candidates only when usable vectors exist but there are no strict keyword candidates across either type. It reuses PostgreSQL stopword analysis, preserves 2–16 original tokens and skips explicit phrase/OR/negative syntax. Broader lexical/vector rankings alternate before the unchanged three-passages-per-document and exact evidence guards. Strict-match hybrid queries retain RRF60. Semantic-only, keyword, model-outage fallback, immutable chunks and model profiles are unchanged.

The fixed tuning set measured Recall@10 0.80 with broader lexical candidates plus RRF60; agreement still suppressed useful lexical-only hypotheses. Interleaving measures 0.85, versus v3's 0.80, and MRR@20 0.584 versus 0.531. The policy was then frozen for full evaluation. No source byte, question, gold span or model profile changed, and previous observations remain intact. The visible holdout has been measured before and is not a blind benchmark.

| Measurement | v3 | v4 |
| --- | --- | --- |
| Public Recall@5 | 0.814 | 0.837 |
| Public Recall@10 / @20 | 0.837 / 0.837 | 0.860 / 0.860 |
| Public MRR@20 | 0.601 | 0.591 |
| Tuning Recall@10 | 0.800 | 0.850 |
| Holdout Recall@10 | 0.870 | 0.870 |
| Holdout MRR@20 | 0.662 | 0.598 |
| Negative cases with model candidates | 7 / 7 | 7 / 7 |
| Scope/provenance failures | 0 / 0 | 0 / 0 |

The proposed 0.85 recall number is met on this public sample. This is a tradeoff, not a uniform quality improvement: Q23, Q24 and Q36 recover evidence, while Q16 and Q40 lose their previous coverage within ten results. Five tuning cases lose reciprocal rank (Q01, Q09, Q17, Q27 and Q29); the [new observation](hybrid-v4-measurement.json) records exact before/after values. Full MRR falls slightly and holdout MRR falls more. All six remaining misses (Q16, Q25, Q35, Q39, Q40 and Q42) and audited candidate coverage remain recorded. Q16/Q40 demonstrate that broader hypotheses and the per-document cap can displace existing candidates. Independent label/support/alternative-evidence review and a decision on this recall/ranking tradeoff are still required before representative-quality acceptance or baseline adoption.

The separate seventy-question synthetic hybrid run retains Recall@10 0.992 and improves MRR@20 from 0.883 to 0.922, with zero scope/provenance failures and all ten negative questions still receiving candidates. Ordinary CI still uses deterministic fakes and the unchanged keyword baselines; real-model quality runs remain explicit opt-ins. There is no claim of answer support, abstention, representative-user coverage or production load acceptance.

## Independent review and local engineering follow-up

The [review packet](review-packet.md) assembles all fifty fixed questions, exact gold quotes, scope filters and fixture digests for independent review. Reviewer findings and the decision on the v4 recall/ranking tradeoff are pending; the author's follow-up flags do not constitute independent acceptance. The fixed corpus/cases and baseline-adoption refusal remain unchanged.

The [M3 local validation record](m3-local-validation.json) now adds exact parity for 112 direct-ONNX/reference vectors, an unchanged public hybrid quality rerun, passing extended local HTTP timing targets and real quantized/FP32 asset-profile switching/rollback/erasure checks. The second asset is the same BGE family, staged separately rather than promoted as a new model default. See [ADR 0021](../../decisions/0021-offline-onnx-and-real-profile-validation.md) and [the evaluation guide](../README.md#m3-direct-runtime-parity-and-real-profile-checks) for commands and limits. These local engineering results do not close independent quality or selected-deployment acceptance.

## User-requested agent review — local M3 acceptance

The user subsequently requested Codex perform the review and use this machine as the local deployment target. [The completed agent review](agent-review.json) and [annotated packet](review-packet.md) now review all fifty cases against pinned source context and permitted scope. Four anchors need qualifications/context; no frozen labels were changed. The v4 recall/ranking tradeoff is accepted for local passage inspection. This is an agent review from the author lineage, not independent human adjudication, and the public suite is not adopted as an independent regression baseline. The original case-file adjudication strings and earlier pending-review observations remain unchanged historical evidence.

[ADR 0022](../../decisions/0022-agent-reviewed-local-m3-acceptance.md) and [M3 acceptance](../../docs/19-m3-acceptance.md) record the resulting completed local scope, built application deployment, browser/restart checks and passing compiled-gateway timing sample. Independent human/broader-domain and hosted/private-beta evidence remain broader release gates, rather than a requirement to source another reviewer or cloud account before local M4 development.
