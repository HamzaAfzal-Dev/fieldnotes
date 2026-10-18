# Retrieval evaluation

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

## Synthetic capacity probe

`make bench-retrieval` creates a generated disposable loopback database, migrates it, and builds ten workspaces with 200 documents each: 100 imported Markdown sources and 100 authored notes per workspace, each 170,600 canonical characters and fifty production chunks. Total: 100,000 chunks and 341,200,000 canonical characters; overlap is included in stored chunk text. Existing development/test databases are not reset. Temporary originals and the database are removed on exit. Chunk/vector constraints remain enabled and normal writes/reads use the non-owner role.

The probe bulk-populates normalized 384-dimensional deterministic test vectors, tied within each workspace. It measures actual authenticated in-process keyword/semantic/hybrid search and status/source-list HTTP requests, not embedding job throughput or model inference. Search alternates broad and single-source scope, audits returned workspace/source scope and exact evidence ranges, and denies foreign workspace reads/filters. It excludes one warm-up per route and reports twelve sequential warm-cache samples with nearest-rank p50/p95. Timing includes the API and database; HTTP transport/network and browser rendering are excluded. Raw metadata-only results go to ignored `.data/evals/capacity-latest.json`. A failed run exits nonzero without replacing that artifact.

For a small diagnostic, run `uv run --inexact --project services/api python -m fieldnotes.retrieval.capacity --workspaces 2 --documents 2 --samples 2 --output .data/evals/capacity-smoke.json`. The same small probe runs in ordinary PostgreSQL tests. Repetitive synthetic text, tied fake vectors and sequential warm requests cannot establish semantic quality, cold-cache performance, concurrent-user capacity, model latency or hosted acceptance. Use the real-model quality suites separately.

Measured on 2026-10-18: Apple M1, eight logical CPUs, 8 GiB host memory; Docker Desktop reported eight CPUs and 4,108,828,672 bytes of memory. PostgreSQL 17.10/pgvector ran locally in Docker; Python 3.13.16/API ran on macOS arm64. Other local development processes remained running. Seeding took 182.09 seconds; this is fixture construction with guarded bulk vector publication, not ingestion or embedding throughput.

| Route/mode | Samples | p50 ms | p95 ms |
| --- | ---: | ---: | ---: |
| Keyword search | 12 | 29.15 | 345.34 |
| Semantic search, test vectors | 12 | 84.72 | 545.88 |
| Hybrid search, test vectors | 12 | 78.11 | 574.39 |
| Index status | 12 | 135.33 | 269.36 |
| Source list, first 50 | 12 | 21.40 | 23.93 |

The run audited 22 distinct returned immutable evidence ranges and passed workspace/source-scope denial checks. Broad and source-scoped requests share each mode's distribution; twelve samples are a small diagnostic, not a confidence interval or service guarantee. Vector eligibility now materializes scoped ready parents so the complete-generation predicate runs once per document rather than once per chunk. This preserves exact cosine ranking, filters, complete-profile eligibility and candidate diversity without ANN or schema changes. The real-model seventy-question hybrid regression retained Recall@10 0.942/MRR@20 0.867 with zero scope/provenance violations. These separate results establish neither real-model end-to-end latency at capacity nor representative/concurrent/hosted acceptance.

## Concurrent reader/editor diagnostic

`make bench-retrieval-load` reuses the isolated 100,000-chunk corpus and adds two mixed-load phases after the sequential checks. Four simulated tabs share the application and PostgreSQL pool, each using its own authenticated HTTP client/cookie jar. Three tabs alternate keyword/hybrid searches, broad/single-source scope, exact evidence opens and 1,000-character pinned source-reader requests. One editor saves a small Unicode note with revision preconditions and rereads every accepted revision. Eight synchronized rounds keep the editor present for each reader burst. The first phase puts all tabs in one workspace; the second spreads them across four of the ten workspaces. This tests multiple tabs belonging to each workspace's existing synthetic owner; it does not introduce collaboration.

The report adds `concurrent_load`, with separate phase/operation p50/p95 distributions, request counts, burst duration, integrity audits, expected stale-save conflicts and cross-workspace denials. Unexpected request errors, scope leakage, changed evidence ranges, lost saved revisions or accepted stale overwrites fail the run. A failure aborts waiting peers and leaves database/original cleanup to the existing sandbox. Reports contain counts and timing/configuration metadata, not drafts, source text, queries, cookies or credentials.

Session/configuration warm-up and barrier waits are excluded from endpoint latency. The first measured search per tab is included; the already seeded corpus is cached to varying degrees. Synchronizing closed-loop bursts with no think time is deliberate; results do not describe sustained arrival rates. TestClient requests run in process through separate ASGI portals and a shared application/database pool. They exclude network/production server scheduling, browser rendering, embedding inference and background indexing. The small sample sizes and particular host are diagnostic. `observed_targets` reports whether that sample's p95 falls below the proposed 750 ms keyword, 1.5 s hybrid and 500 ms save budgets; it does not turn hardware timings into CI pass/fail thresholds.

A small version, including an injected integrity failure and invalid-load bounds, runs in ordinary PostgreSQL tests. To inspect it manually: `uv run --inexact --project services/api python -m fieldnotes.retrieval.capacity --workspaces 2 --documents 2 --samples 2 --users 4 --rounds 4 --output .data/evals/load-smoke.json`. Bounds are 2–8 tabs, 2–50 rounds; omitting `--users` preserves the sequential probe. Full mixed-load results go to ignored `.data/evals/load-capacity-latest.json` and only replace that artifact after successful audits. Representative, full-inference, background-indexing and hosted acceptance remain separate gates.

Measured on 2026-10-18 with the same Apple M1/8 GiB macOS host and local PostgreSQL 17.10 Docker setup as the sequential probe. Development services and project checks were also active, so this is not an isolated hardware benchmark. The corpus contains 100,000 chunks across ten workspaces; guarded fixture construction took 146.81 seconds. Each phase observed four HTTP requests in flight, completed 88 measured requests, passed 56 integrity audits, rejected one stale save and denied eight foreign-scope requests, with zero unexpected errors.

| Operation | Samples per phase | Shared workspace p50 / p95 ms | Four workspaces p50 / p95 ms |
| --- | ---: | ---: | ---: |
| Keyword search | 12 | 122.82 / 1436.26 | 31.84 / 571.68 |
| Hybrid search, test vectors | 12 | 191.84 / 1533.51 | 101.41 / 726.17 |
| Evidence open | 24 | 65.43 / 944.73 | 11.46 / 27.10 |
| Source reader, 1,000 characters | 24 | 15.96 / 39.53 | 13.70 / 23.52 |
| Note save | 8 | 19.41 / 764.02 | 19.23 / 26.38 |
| Saved-note read | 8 | 175.29 / 1515.09 | 13.59 / 16.64 |

**The shared-workspace phase missed all three proposed keyword/hybrid/save p95 targets.** The separate-workspace phase met them in this sample. Zero integrity errors is not latency acceptance. The current `authorize` helper takes an exclusive membership row lock, and search additionally holds the workspace lock across candidate queries, snapshot publication and evidence assembly. This orders access/deletion correctly but serializes same-workspace searches with save/read transactions. That measurement motivated the critical-section change and explicit revocation/deletion/snapshot-bound tests recorded in the follow-up below. Do not weaken access checks or treat a hardware-sensitive timing threshold as a substitute for those correctness tests.

## Search critical-section follow-up

[ADR 0017](../decisions/0017-two-phase-search.md) now ranks fresh searches in an authorized read-only repeatable-read transaction and retains the ordinary locks only for final access/filter/evidence checks and snapshot publication. The same four-tab/eight-round `make bench-retrieval-load` workload was rerun on 2026-10-18 over 100,000 chunks, with fixture construction taking 150.08 seconds. The Apple M1/8 GiB host and local PostgreSQL setup remained in use; development services, project checks and the separate local-model regression were active. These are successive diagnostics rather than an isolated causal benchmark or confidence interval.

| Operation | Samples per phase | Shared workspace p50 / p95 ms | Four workspaces p50 / p95 ms |
| --- | ---: | ---: | ---: |
| Keyword search | 12 | 94.71 / 888.00 | 83.18 / 790.85 |
| Hybrid search, test vectors | 12 | 446.94 / 1027.12 | 214.56 / 1084.91 |
| Evidence open | 24 | 71.61 / 250.83 | 19.21 / 31.77 |
| Source reader, 1,000 characters | 24 | 29.13 / 163.36 | 20.72 / 43.68 |
| Note save | 8 | 36.38 / 44.17 | 34.50 / 90.54 |
| Saved-note read | 8 | 22.14 / 92.02 | 30.01 / 85.33 |

Each phase again observed four in-flight requests and completed 88 measured requests, 56 integrity audits, one rejected stale overwrite and eight scope denials with zero unexpected errors. The shared-workspace save p95 changed from 764.02 to 44.17 ms and hybrid p95 from 1533.51 to 1027.12 ms. Save and hybrid samples met their proposed budgets in both phases. **Keyword p95 still missed the proposed 750 ms target in both phases.** Remaining query cost and host contention need measurement on representative workloads; the result does not close M3 performance acceptance.

Deterministic PostgreSQL tests establish the concurrency mechanism separately from those noisy timings: a save finishes while candidate ranking is paused, candidate branches share one read snapshot, changed/deleted/replaced/unassigned evidence is filtered at publication, membership/session/filter loss prevents a response, final publication still owns the original locks, concurrent snapshots stay bounded to twenty, and statement failures roll back snapshots and return write-capable pooled connections. Candidate IDs remain internal, scoped and content-free; no stale private excerpts are cached between phases.

## Keyword query-plan optimization

Keyword matching now carries the matched chunk fields and parent title directly into scoring, eliminating the second chunk/parent lookup for every hit. The body and title branches retain independently indexable match paths and current-workspace/version/filter predicates. The title branch excludes body matches before `UNION ALL`, preserving the original deduplication without the union's sort. Weighted cover-density scoring, title-only ordinal-zero behavior, per-document diversity, tie ordering, candidate limits, retriever identity and cursor compatibility stay the same.

An exact PostgreSQL parity test compares every candidate field, score and ordered ID against the frozen pre-optimization query for all seventy stress cases and seven additional phrase/operator/Unicode/empty queries. Explicit fixtures cover body+title overlap, title-only evidence and matches after ordinal zero. The ordinary keyword evaluation suites remain independent quality/scope/provenance gates. A focused 20,000-total-chunk diagnostic with 5,000 source chunks in the queried workspace returned the same 300 ordered source candidates: original execution 121.462 ms versus 80.877 ms for carrying matched fields in the recorded `EXPLAIN ANALYZE` samples. These few warm samples are evidence of a query-plan improvement, not an end-to-end latency guarantee.

To collect sanitized plans alongside a capacity run, add `--plans`: `uv run --inexact --project services/api python -m fieldnotes.retrieval.capacity --users 4 --rounds 8 --plans --output .data/evals/keyword-optimized-capacity.json`. Plan collection runs after timed requests and uses only the disposable synthetic corpus and a fixed query. `keyword_plans.source|note` contains planning/execution times and node type/relation/rows/loops/shared-buffer counters. It excludes SQL expressions, output columns, query text, parameters, filters, condition values, source text, sessions and credentials. A privacy test checks that expression sentinels cannot appear in the serialized summary. Raw private plans are not collected by this command; it is not a production profiler.

The full follow-up on 2026-10-18 used the same 100,000-chunk corpus, four tabs and eight synchronized rounds; fixture construction took 152.84 seconds. The Apple M1/8 GiB host and local PostgreSQL 17.10 setup remained in use, with development services and project checks active. No model-quality evaluation ran during this timing probe. These remain small, successive synthetic diagnostics, not an isolated causal benchmark or production SLA.

| Operation | Samples per phase | Shared workspace p50 / p95 ms | Four workspaces p50 / p95 ms |
| --- | ---: | ---: | ---: |
| Keyword search | 12 | 66.69 / 528.64 | 187.67 / 460.57 |
| Hybrid search, test vectors | 12 | 198.28 / 643.15 | 249.74 / 625.79 |
| Evidence open | 24 | 31.09 / 126.76 | 19.85 / 54.36 |
| Source reader, 1,000 characters | 24 | 15.64 / 72.44 | 21.13 / 59.08 |
| Note save | 8 | 21.48 / 37.27 | 27.61 / 57.79 |
| Saved-note read | 8 | 18.29 / 62.89 | 26.25 / 100.14 |

Both phases met the proposed keyword/hybrid/save budgets in this sample, with four in-flight requests, 88 measured requests, 56 integrity audits, one rejected stale overwrite, eight scope denials and zero unexpected errors each. Shared-workspace keyword p95 changed from 888.00 to 528.64 ms; separate-workspace keyword p95 changed from 790.85 to 460.57 ms. Representative data, realistic inference/indexing/cold/production load and actual model cutover remain unvalidated.

The sanitized post-measurement plans show the optimized broad source scan visiting 100 parent chunk ranges and the note scan 102 (including the two small editor notes), with no 5,000-loop chunk-ID or parent-ID relookup. Their execution times were 139.244/132.642 ms on that larger run. The focused before/after source plans separately recorded 36,397 versus 1,397 shared-buffer hits and removal of both 5,000-loop relookup nodes. Planning and cache state vary between runs; these node observations explain the removed work without asserting a fixed timing multiplier.

## Public-document research diagnostic

[The public technical research sample](public/README.md) adds twelve source records, eleven distinct licensed upstream documents, 59 chunks and fifty fixed questions in two workspaces. It reuses the existing disposable-database evaluator and candidate/provenance audits. `make eval-retrieval-public`, `make eval-semantic-public` and `make eval-hybrid-public` compare all three modes without modifying the starter/stress fixtures or regression baselines. Questions and exact gold spans are agent-authored and frozen before measurement; independent review and representative-user coverage remain open. This is a diagnostic, and the CLI refuses to adopt its labels as a reviewed baseline. See [source provenance, execution and limitations](public/README.md).

## Evidence-preserving meaning selection

[ADR 0018](../decisions/0018-evidence-preserving-passage-selection.md) fixes loss of novel evidence from adjacent overlapping semantic/hybrid passages while preserving keyword behavior and the three-passages-per-document cap. Public reports now include per-case `candidate_gold_span_ids` for the independently audited keyword/vector pools, distinguishing missing candidates from selection loss. `--suite public --split tuning` or `--split holdout` measures a fixed subset over the whole indexed corpus and writes a separately named report; partial synthetic baseline runs are refused. Both fixture digests identify the complete fixed source/label files, while `evaluated_split` and case IDs identify the measured subset. [The public guide](public/README.md) records the controlled comparison and full evaluation. The existing duplicate-burden definition remains unchanged and counts legitimate shared adjacent context as overlap; it is not a measure of unsupported or identically repeated claims.

The v3 local-model stress rerun measures semantic Recall@10 0.925 / MRR@20 0.748 and hybrid 0.992 / 0.883, compared with the initial v2 table above (0.875 / 0.734 and 0.942 / 0.867 respectively). Scope/provenance audits pass in both modes; all ten negative cases still return candidates. Hybrid retains a partial Q04 disagreement miss. The [new observation](public/selection-v3-measurement.json) records both stress identities/results separately from public quality. Real-mode timing samples were collected concurrently and are not a controlled performance comparison. The earlier local-model/stress result files remain unchanged as historical observations.

## Hybrid fallback for empty keyword candidates

[ADR 0019](../decisions/0019-hybrid-empty-keyword-fallback.md) adds a bounded broader lexical branch only for usable hybrid queries whose strict branch is empty, with balanced interleaving before existing guards. Its raw candidates are independently scope/type/filter audited and public per-case gold coverage is recorded under `relaxed_keyword`, separate from strict keyword/vector coverage. [The v4 public comparison](public/README.md) reaches Recall@10 0.860, versus 0.837, while MRR@20 falls from 0.601 to 0.591; recovered and newly missed cases remain explicit. The synthetic hybrid stress run retains Recall@10 0.992 and improves MRR@20 to 0.922. Neither numerical recall nor nearest-neighbor candidates close independent review or answer-support gates.

The capacity probe now includes `hybrid_rescue`, a natural-language query independently verified to have no strict lexical candidates. It uses the same broad/source-scoped alternation, fake vector profile, exact evidence/tenant audits and disposable-database cleanup as other modes. This adds a sixth timing series alongside keyword, semantic, hybrid, indexing and source listing. It does not measure real inference or production load.

The v4 100,000-chunk run (10,000 per workspace, ten workspaces, six measured samples per series) passed scope and exact evidence audits. The new strict-empty hybrid scenario measured p95 379.72 ms; ordinary hybrid measured 361.50 ms and keyword 226.92 ms in the same small sample. These alternating broad/single-source, warm-cache in-process timings exclude inference and ran alongside other local checks; do not interpret them as a controlled speed comparison or deployment acceptance. The [recorded v4 observation](public/hybrid-v4-measurement.json) retains the synthetic configuration and timing summaries; temporary database/originals were removed.

## Real inference over HTTP with background indexing

After `make semantic-setup`, run `make bench-inference-load`. This opt-in command uses existing FastEmbed, Uvicorn and HTTPX dependencies, a generated disposable database and temporary private originals. It never resets development data. The licensed public corpus has twelve source records in two workspaces and 59 chunks, substantially smaller than the separate 100,000-chunk test-vector probe. Canonical source text is seeded; extraction/PDF parsing is outside this test. Only the pinned local model processes these fixtures.

The harness serves the actual authenticated API on an ephemeral loopback socket, using one Uvicorn process and independent HTTP clients. Three readers and one editor execute six synchronized rounds in `public-research`. Readers alternate hybrid/keyword searches for `dependency injection`, explicitly scoped to sources, and open exact immutable evidence. Every returned source must belong to the workspace. The editor saves a small Unicode note with revision preconditions and verifies each accepted revision by rereading it. A separate process invokes the production note indexing/embedding domain services while a larger synthetic note and editor revisions are pending. Both the API and worker retain their independent inference limits. Final counts query persisted vectors; job attempts alone are not counted as completed publication. Reader/editor operation intervals (including their integrity rereads) are compared with worker embedding-attempt intervals so overlap is observed rather than inferred from thread creation.

The report separates hybrid successes and labeled keyword fallbacks, including reasons, and tests stale-save rejection plus foreign workspace/source-filter denial. A missed latency budget or fallback is recorded without turning it into an integrity failure or hiding fast degraded responses in successful-hybrid timings. Unexpected status, scope, evidence or durable-save errors fail the run; peers abort and the HTTP server, child worker, temporary database and originals are cleaned. The previous report is only replaced after a successful audit. Raw metadata-only output stays ignored at `.data/evals/http-load-latest.json`.

For a bounded custom run: `uv run --inexact --project services/api python -m fieldnotes.retrieval.http_load --readers 3 --rounds 6 --output .data/evals/http-load-custom.json`. Bounds are 1–6 readers and 2–20 rounds. Ordinary PostgreSQL tests exercise real sockets and a separate worker with deterministic vectors, including an evidence-oracle failure after warm-up while the worker is active and pre-allocation bounds. CI never downloads a model.

The first search is cold only with respect to the newly started API. Corpus indexing has already warmed filesystem/model assets and PostgreSQL; subsequent serial searches use warm OS/database caches. The current adapter launches and reloads a bounded model subprocess on every inference, so this is not a resident-model warm comparison or cold-machine test. Closed-loop bursts exclude barrier waits and do not establish an arrival-rate capacity. Loopback HTTP excludes a browser, reverse proxy, TLS, network region and deployed hardware. Independent quality review, representative size/load and a second real-model profile cutover remain open M3 gates.

The [retained 2026-10-18 observation](public/http-load-measurement.json) used the Apple M1/8 GiB development machine, PostgreSQL 17.10 in Docker and Python 3.13.16, with development services active. The full check and quality evaluator were not running during this measurement. Initial embedding of 59 source chunks took 31.065 seconds. The first API search took 636.34 ms; two subsequent serial hybrid samples measured 523.05/545.68 ms. These are small cache observations under the definitions above.

| Concurrent operation | Samples | p50 / p95 ms |
| --- | ---: | ---: |
| Successful hybrid search | 6 | 916.66 / 966.62 |
| Hybrid request falling back to keyword | 3 | 63.94 / 74.17 |
| Requested keyword search | 9 | 61.40 / 99.51 |
| Durable note save | 6 | 33.46 / 43.19 |

The two nonblocking API inference slots admitted two of each three simultaneous queries; the third returned the existing explicit `embedding_unavailable` keyword fallback. A preceding run reproduced the same 3/9 fallback rate. The report therefore marks the combined hybrid target **unmet**, while keyword/save timing targets pass this diagnostic. Fast fallback requests are reported separately. This is a concrete reason to investigate bounded inference admission/scheduling before claiming concurrency acceptance, without simply raising the model concurrency cap.

The worker made two lexical publications and two embedding attempts, with eleven note vectors persisted and no exhausted rows. All 24 measured reader/editor operations overlapped at least one background embedding-attempt interval. Eight expected workspace/source-filter denials and one stale-save conflict passed, with zero unexpected HTTP/scope/evidence/durability errors. These counts demonstrate local overlap and progress; they do not establish sustainable indexing throughput, current-index catch-up after every edit, or real-inference performance over 100,000 chunks. M3 remains in progress.

## Bounded query admission follow-up

[ADR 0020](../decisions/0020-bounded-query-inference-admission.md) replaces immediate query saturation fallback with a 1.5-second bounded wait at the existing two-subprocess limit. A separate gate caps outstanding model query calls at six per API process; elapsed waiting consumes the original 15-second query deadline. Background document batches keep nonblocking admission and their 60-second deadline. Model assets/profile, tokenization, ranking and stored vectors remain unchanged. `make bench-inference-load` runs the same workload against this policy; ordinary adapter tests exercise actual admission with controlled subprocess results, in addition to deterministic-vector HTTP tests.

The [retained follow-up observation](public/http-admission-measurement.json) records the unchanged twelve-source/59-chunk corpus, three readers, editor and six rounds. The first one-second queue candidate reduced keyword fallback from 3/9 to 1/9 requested hybrid calls, with successful hybrid p95 1519.59 ms. The final 1.5-second candidate retained hybrid mode for **9/9**, with no keyword fallback:

| Concurrent operation | Samples | p50 / p95 ms |
| --- | ---: | ---: |
| Hybrid search | 9 | 994.03 / 1537.42 |
| Requested keyword search | 9 | 61.18 / 77.29 |
| Durable note save | 6 | 25.10 / 43.03 |

All eight expected workspace/source-filter denials, the stale-save conflict and immutable evidence/durable-revision audits passed. Eleven note vectors were persisted, no rows exhausted retries, and all 24 reader/editor operation intervals overlapped a background embedding attempt. The first API query took 618.33 ms and two subsequent serial samples measured 538.41/569.60 ms under the earlier cache definitions. Fixture embedding took 36.350 seconds. Focused deterministic adapter tests overlapped fixture preparation; browser workflows, the full check and quality evaluations were not running during the timed burst. Development services remained active on the same Apple M1/8 GiB machine. These successive small measurements are not a controlled speed comparison or a service guarantee.

The observed mode-retention issue is resolved in this workload, while the combined hybrid target remains **unmet** because p95 exceeds 1500 ms. The adapter still reloads a model subprocess for each request. Investigate that startup cost before expanding caps or claiming latency acceptance; model residency would need bounded lifetime, timeout/failure recovery, profile identity, private-memory handling and evaluation parity. Larger arrival-rate/corpus tests and selected deployment hardware/region remain open. The prior report is preserved rather than replaced or presented as the current policy.

## M3 direct-runtime, parity and real-profile checks

[ADR 0021](../decisions/0021-offline-onnx-and-real-profile-validation.md) keeps the existing bounded one-shot process/queue deadlines and executes the same pinned BGE graph with ONNX Runtime directly. It removes unrelated FastEmbed and application-settings imports from inference children. FastEmbed remains installed for model setup/reference checks, and direct optional dependencies are explicit in the lockfile. There is no model residency or text cache.

```sh
make validate-model-parity      # 112 real vectors: all public chunks/questions and edge cases
make semantic-stage-fp32        # explicit ~133 MB second asset download into a separate root
make validate-profile-migration # real quantized -> FP32 profile switch and rollback, disposable DB
uv run --inexact --project services/api python -m fieldnotes.retrieval.http_load --rounds 20 --readers 3 --output .data/evals/http-onnx-extended-load-latest.json
```

The second profile uses a pinned Xenova FP32 ONNX conversion of the same BGE family; it is an actual distinct weight artifact and profile, not a second model-family quality comparison. Setup is idempotent for a verified matching installation and refuses to replace an installed profile with another variant. Both roots remain private/ignored. The default quantized profile is unchanged. The migration probe uses actual embeddings and two configured authenticated API instances over disposable PostgreSQL/private synthetic originals, with no provider mocks. It validates partial-build exclusion, serving the original space while staging, switching only completed generations, preserved old-cursor evidence, rollback, foreign scope denial, and deletion across both profiles with late-completion rejection, for sources and notes. Ordinary CI exercises this same harness using deterministic transport plus a real-runtime contract test that needs no optional model download.

The [retained local validation observation](public/m3-local-validation.json) records maximum absolute difference **zero** across 112 direct/reference vectors and an unchanged fifty-question public hybrid rerun (Recall@10 0.860, MRR@20 0.591, no scope/provenance violations). The first direct-runtime six-round HTTP probe measured hybrid p95 1346.51 ms with 9/9 retained meaning calls. The final optimized twenty-round probe used the same 59 public source chunks with 30 hybrid searches, 30 requested keyword searches and twenty durable saves:

| Operation | p50 / p95 ms |
| --- | ---: |
| Hybrid search | 632.27 / 960.86 |
| Requested keyword search | 49.55 / 83.59 |
| Durable note save | 23.82 / 38.48 |

All thirty hybrid requests retained meaning. The worker made nine lexical publications and nine embedding attempts, with fifteen vectors persisted and no exhausted rows. Seventy-one of eighty reader/editor operation intervals overlapped a background embedding attempt; the intervals include integrity rereads. Eight scope denials and one stale-save conflict passed with zero unexpected errors. Initial corpus embedding took 31.037 seconds. The first API query took 449.29 ms; two subsequent serial samples measured 332.24/384.55 ms. This first API query follows corpus indexing, so filesystem/DB caches are already warm, while every inference still starts a fresh model process.

Development services stayed active on the Apple M1/8 GiB host. Focused deterministic checks overlapped fixture preparation; full checks and the quality evaluator were not running during the retained timing bursts. These successive local samples meet the declared workload budgets, not a controlled causal speedup, representative-scale benchmark or hosted guarantee. The separate 100,000-chunk capacity test continues to use synthetic vectors. The real migration is a local configuration exercise, not deployment validation or approval to promote the second profile.

The [independent review packet](public/review-packet.md) includes the fixed fifty questions, exact gold passages, workspace/source/type/label filters and fixture hashes. It flags questions needing special attention without editing labels. Independent findings and acceptance of the recall/ranking tradeoff are still required; the packet and author follow-up are not an independent review. All seven public negative questions still receive model candidates, which establishes neither support nor answer abstention. M3 remains open for independent quality acceptance and selected-deployment/representative validation.

## User-selected agent review and built local deployment acceptance

The user requested Codex review the labels and use this machine for deployment. [ADR 0022](../decisions/0022-agent-reviewed-local-m3-acceptance.md) defines the resulting local M3 scope; independent human assessment and public/private-beta release are not claimed. [The fifty-case review](public/agent-review.json) records every source/context/scope judgment, four contextual qualifiers and seven unsupported scoped questions, with no frozen-label changes or public-baseline adoption. The reviewer accepts the v4 recall/ranking tradeoff for local passage inspection while retaining the known misses and the requirement for separate M4 support/abstention evaluation.

`make local-deploy-setup` and `make local-deploy` run the built frontend with a Caddy same-origin gateway, local API/worker and a separate persistent database at `http://localhost:5183/library`. [Deployment operations](../docs/20-local-deployment.md) describe setup, isolated data, process shutdown and restart. `make local-deploy-check` uses Chromium against that actual running built application and creates/deletes only its synthetic acceptance note; it does not reset the deployment database.

`make bench-local-deployment` adds the same built Node/Caddy gateway to the existing disposable real-model load probe. Its compiled frontend and ephemeral API/database use consistent same-origin configuration, separate from the persistent deployment. Twenty rounds yield thirty hybrid searches, thirty requested keyword searches and twenty durable saves; all thirty hybrid requests retain meaning, p95 941.78/90.25/43.66 ms respectively, with scope/evidence/revision checks passing. Fifteen note vectors persist, no rows exhaust retries, and 72/80 reader/editor operation intervals overlap background embedding attempts. This validates the declared bounded workload on this machine; it does not combine 100,000 chunks with real inference or establish remote/hosted performance.

[The acceptance record](local-deployment-acceptance.json) includes runtime/artifact metadata, load distributions, the agent-review digest, browser findings and a managed-restart witness. The signed-in session, accepted Unicode revision and stale-save rejection survive restart. These findings close local M3 under the user-selected scope. Broader domain/user/human review, full-scale real-model load, machine-cold/remote behavior, identity/TLS/hosting and private-beta operations remain M5 release evidence.

## M4 answer evaluation

See [the 50-case answer protocol](answers/README.md) and [failed local quality report](answers/report.md). These retain synthetic real-model outputs and explicit source-context agent review, separate from retrieval and private-beta approval. `make eval-answers-check` verifies offline artifacts; `make eval-answers-gate` enforces quality and currently exits nonzero (the Python gate exits 1). The opt-in `make eval-answers-live` never runs as ordinary CI.
