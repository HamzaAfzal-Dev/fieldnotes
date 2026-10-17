# Synthetic retrieval evaluation

Run `make infra` once, then `make eval-retrieval`. `make check` also runs this gate, so the existing CI workflow evaluates retrieval without a model account. The command creates a randomly named `fieldnotes_eval_*` database on local PostgreSQL, migrates it, loads synthetic fixtures, queries the real API under the non-owner application role, and drops the database on normal/error completion. It never resets development or browser-test workspaces. A hard process kill can leave its generated database or temporary blob directory for operator cleanup.

The catalog contains five invented imported sources from [the original examples](../examples/README.md) and two invented authored notes. Its fifty questions include the original fourteen questions, exact phrases, paraphrases, code identifiers, Unicode, disagreement, source/type/label filters, malicious imported instructions and negative cases. The frozen cases and reports declare tuning/holdout membership explicitly. Each category is assigned deterministically across both splits where sample size permits. Holdout questions are visible in the repository, frozen before model comparison, and must not be used to tune a provider/ranker.

## What is measured

- **Gold-span Recall@5/10/20:** fraction of a question's labeled spans fully contained in a returned immutable passage at that cutoff. Matching a source title or part of a span earns no coverage. Results are macro-averaged over answerable questions.
- **MRR@20:** reciprocal rank of the first passage containing any gold span, or zero for a miss. Negative questions are excluded from recall/MRR, rather than counted as successful retrieval.
- **Duplicate burden:** fraction of returned passages repeating an earlier exact body hash or overlapping an earlier range in the same document.
- **Scope and provenance:** both production candidate branches are audited before deduplication, and every returned passage must match workspace/type/source/collection/tag scope. Evidence is resolved through the API and checked against the exact fixture revision, generation, canonical text/ranges and hash. Any violation fails the run.
- **Negative cases with candidates:** a diagnostic count. Retrieving no candidates is not proof that an answer generator abstains correctly. This runner produces no answers and does not assess citation support, truth or resistance of a model to prompt injection.

The report includes category and split summaries. Query p50/p95 measure one in-process authenticated HTTP pass; database setup, separate candidate auditing and evidence lookup are excluded. These tiny, mixed cold/warm samples are not production performance measurements.

## Baseline and repeatability

[corpus.json](corpus.json) fixes bytes, SHA-256 hashes, canonical code-point spans, typed versions and organization. [cases.json](cases.json) fixes questions, allowed scope, labels, categories and splits. [lexical-baseline.json](lexical-baseline.json) records quality and stable fixture handles/ranges, without bodies, queries, runtime timings, random database names or session identifiers. Corpus/case digests, normalization, chunker, retriever and evaluator identities are recorded.

The default command compares each answerable case's recall cutoffs and reciprocal rank against the reviewed keyword baseline; any decrease fails, even if an aggregate improves. Scope/provenance violations always fail. A changed corpus, label set, normalization, evaluator or chunker requires a new reviewed baseline. A different retriever version can be compared on the same fixture identity. Opt-in local-model modes use the same labels and audit boundaries but do not overwrite or weaken the lexical regression baseline; a hash fake must never be presented as semantic quality.

A successful run writes the full safe report, including timings, to ignored `.data/evals/lexical-latest.json`. A completed regression run writes that report before failing the comparison. Interrupted or integrity-failed runs do not produce a new complete report. For an intentional, reviewed fixture/evaluator change, record with:

```sh
uv run --project services/api python -m fieldnotes.retrieval.evaluation_runner --record-baseline
```

Inspect the changed cases, identity digests, per-case misses and split/category metrics before committing. Do not rebaseline merely to make a failed check pass.

Local credentials use the existing disposable Compose cluster. Optional `FIELDNOTES_EVAL_ADMIN_URL` and `FIELDNOTES_EVAL_APP_URL` are environment-only overrides: both must identify the same loopback cluster, the application user must be `fieldnotes`, and the owner must be a separate role. URL query overrides are rejected; explicit loopback addresses also prevent libpq host-address/service defaults from redirecting a run. The database component is replaced with the generated sandbox name; no existing database name is used for evaluation. The owner role needs create/drop database and extension/migration permission. No remote cluster, model keys, private corpus or external provider is accepted by this command.

## Current result and limits

The initial keyword baseline has **42 answerable and 8 negative cases**, overall gold-span Recall@10 **0.690** and MRR@20 **0.679**, with zero scope/provenance failures and zero duplicate burden. Exact-phrase and identifier coverage is strong; natural-language paraphrases account for most misses. Eight negative questions returned no candidates, which says nothing about a future generator's support/abstention behavior.

This is a seven-document synthetic regression set. It does not meet a representative-corpus acceptance gate or demonstrate claim grounding, production latency, large-tenant filtering performance, or robust generalization. A proposed Recall@10 goal of 0.85 remains a future measured M3 gate; this baseline does not satisfy it. Preserve these misses for lexical/vector/hybrid comparisons and add permissioned representative material before accepting the initial local model for broader use.

## Opt-in real local model comparison

```sh
make semantic-setup       # explicit dependency/model download; no source upload
make eval-semantic       # real local vector retrieval; disposable database
make eval-hybrid         # real local RRF hybrid retrieval; disposable database
```

The commands require the installed model, fail on incomplete indexing/degradation or any candidate/final scope/provenance violation, and write full reports to ignored `.data/evals/semantic-latest.json` and `.data/evals/hybrid-latest.json`. They do not compare against an accepted semantic-quality target or run in ordinary CI. `--record-baseline` is keyword-only. [Local model results](local-model-results.json) records profile/assets, fixture digests and category/split diagnostics for this delivery. [ADR 0016](../decisions/0016-local-hybrid-search.md) defines the adapter and preprocessing.

| Mode | Gold-span Recall@5 | MRR@20 | Negative cases with candidates |
| --- | --- | --- | --- |
| Keyword | 0.690 | 0.679 | 0 / 8 |
| Local semantic | 1.000 | 0.881 | 8 / 8 |
| Local hybrid | 1.000 | 0.937 | 8 / 8 |

All three runs had zero scope/provenance violations. Hybrid MRR was 0.944 on tuning and 0.922 on the frozen holdout. No parameters or labels were changed after inspecting the holdout. Recall@10/20 for both model modes is 1.000 but is largely saturated by only seven short documents; it is not a meaningful broad quality claim. Nearest-neighbor search returns unrelated material even for negative questions. These modes supply candidate passages for human inspection, not verified answers. Representative long documents, larger distractor pools, negative relevance policy, latency/capacity and profile migration acceptance remain open M3 work.

## Larger synthetic stress suite

```sh
make eval-retrieval-stress   # keyword baseline and scope/evidence gate; also in make check
make eval-semantic-stress    # opt-in installed local model, vector-only
make eval-hybrid-stress      # opt-in installed local model, RRF hybrid
```

[The versioned generator](../services/api/fieldnotes/retrieval/stress_corpus.py) preserves the starter's original bytes and fifty questions, then adds 84 short distractors, four multi-chunk documents and twenty explicit gold/negative questions. All material is invented and deterministic. It creates temporary fixture files, validates them with the existing canonical/path/hash/scope checks, then removes them. There are **95 documents, 116 chunks, 120,895 characters, 70 questions (60 answerable / 10 negative) and two workspaces**. The main workspace has more than fifty sources before any note candidates are added. Gold decisions occur after the first 4,000 characters, with fixed paraphrase, exact and source/type/collection/tag requests. The new tuning/holdout splits were frozen before the first model run; no ranking parameters or labels were tuned after viewing holdout results.

The runner scores the first twenty results and audits both raw candidate branches plus every returned evidence range. Additional pages and candidate truncation are expected on this suite and recorded as `bounded_queries`; they no longer cause evaluation failure merely because more results exist. Recall/MRR still use the same 5/10/20 cutoffs. Model degradation, unfinished indexing, scope/provenance failures and keyword per-case regressions still fail. [The stress keyword baseline](stress-lexical-baseline.json) is separate from the original baseline, which is unchanged. Intentional stress-fixture changes require reviewing `--suite stress --record-baseline`; ordinary runs never rewrite either baseline.

[Stress model results](stress-model-results.json) record fixture/profile identity, category/split metrics and every incomplete Recall@10 case:

| Mode | Recall@5 | Recall@10 | MRR@20 | Negative cases with candidates |
| --- | --- | --- | --- | --- |
| Keyword | 0.583 | 0.583 | 0.575 | 0 / 10 |
| Local semantic | 0.825 | 0.875 | 0.734 | 10 / 10 |
| Local hybrid | 0.925 | 0.942 | 0.867 | 10 / 10 |

All runs had zero scope/provenance violations and zero returned duplicate burden. Hybrid Recall@10 was 0.934 on tuning and 0.955 on holdout. Hybrid misses remain on Q04 (partial disagreement coverage) and Q55/Q56/Q58 (archive decisions); the report retains those failures. This is a repeatable stress diagnostic, not representative research data, a semantic-support/abstention evaluation or a production capacity pass. Real-model modes were run concurrently locally; their ignored timing reports are diagnostics, not a controlled latency comparison. The proposed representative-corpus target remains unaccepted by these synthetic measurements alone.

Vector retriever `hybrid-rrf60-diverse-exact-cosine-v2` limits each document to three candidates **before** the global branch limit. One extra row detects whether candidates were cut off. This prevents a long document from exhausting the entire pool while preserving exact filtered cosine search. RRF still uses up to fifty entries per branch and constant 60. The search response/page labels any branch truncation and preserves it across cursors. Keyword ranking and the original regression baseline are unchanged.
