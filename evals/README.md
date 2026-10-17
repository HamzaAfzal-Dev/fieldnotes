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

The default command compares each answerable case's recall cutoffs and reciprocal rank against the reviewed keyword baseline; any decrease fails, even if an aggregate improves. Scope/provenance violations always fail. A changed corpus, label set, normalization, evaluator or chunker requires a new reviewed baseline. A different retriever version can be compared on the same fixture identity. Cross-mode/profile comparisons will be added with semantic retrieval; a hash fake must never be presented as semantic quality.

A successful run writes the full safe report, including timings, to ignored `.data/evals/lexical-latest.json`. A completed regression run writes that report before failing the comparison. Interrupted or integrity-failed runs do not produce a new complete report. For an intentional, reviewed fixture/evaluator change, record with:

```sh
uv run --project services/api python -m fieldnotes.retrieval.evaluation_runner --record-baseline
```

Inspect the changed cases, identity digests, per-case misses and split/category metrics before committing. Do not rebaseline merely to make a failed check pass.

Local credentials use the existing disposable Compose cluster. Optional `FIELDNOTES_EVAL_ADMIN_URL` and `FIELDNOTES_EVAL_APP_URL` are environment-only overrides: both must identify the same loopback cluster, the application user must be `fieldnotes`, and the owner must be a separate role. URL query overrides are rejected; explicit loopback addresses also prevent libpq host-address/service defaults from redirecting a run. The database component is replaced with the generated sandbox name; no existing database name is used for evaluation. The owner role needs create/drop database and extension/migration permission. No remote cluster, model keys, private corpus or external provider is accepted by this command.

## Current result and limits

The initial keyword baseline has **42 answerable and 8 negative cases**, overall gold-span Recall@10 **0.690** and MRR@20 **0.679**, with zero scope/provenance failures and zero duplicate burden. Exact-phrase and identifier coverage is strong; natural-language paraphrases account for most misses. Eight negative questions returned no candidates, which says nothing about a future generator's support/abstention behavior.

This is a seven-document synthetic regression set. It does not meet a representative-corpus acceptance gate or demonstrate semantic retrieval, claim grounding, production latency, large-tenant filtering performance, or robust generalization. A proposed Recall@10 goal of 0.85 remains a future measured M3 gate; this baseline does not satisfy it. Preserve these misses for lexical/vector/hybrid comparisons and add permissioned representative material before choosing a real embedding model.
