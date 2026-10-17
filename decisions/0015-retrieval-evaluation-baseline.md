# ADR 0015 — A measured lexical baseline before embedding selection

Status: **Accepted and implemented for the first M3 slice, 2026-10-18**

## Context and decision

M2 is locally accepted. M3 must compare lexical, vector and hybrid retrieval on shared evidence labels before claiming semantic quality or choosing an embedding model. The SHA-derived fake in the bootstrap spike tests transport only. It cannot supply meaning-related retrieval or a quality benchmark.

Implement a reproducible keyword evaluation before the embedding lifecycle slice. Keep the application API, ranking, UI and provider configuration unchanged. Expand the original fourteen gold questions into fifty synthetic cases over the existing five invented sources plus two invented authored notes. Preserve exact canonical gold spans, typed source/note versions, workspace scope, organization and frozen category-stratified tuning/holdout assignments. This is a starter regression corpus, not a representative dataset; visible holdout questions must not be used to tune future rankers.

Use the production chunker/index publisher, PostgreSQL full-text candidate branches, authenticated search API and exact evidence API. Canonical fixtures are seeded with stable identities through real persistence boundaries; parser/upload quality is covered by M2 tests and is outside this measurement. The application role performs indexing/search; a separate owner creates fixtures and migrates the disposable database. Each run creates only a generated `fieldnotes_eval_*` database on a loopback cluster, uses private temporary originals, and drops its own database on normal or exceptional completion. Existing development/test databases are never reset. Forced process termination may require cleanup of the generated sandbox.

`make eval-retrieval` runs the command; `make check` includes it, so existing ordinary CI evaluates retrieval without paid providers. Loopback and application-role guards reject remote clusters or evaluation under the owner role. Database configuration stays in environment variables and is never included in reports or error messages.

## Scoring and regression policy

Gold-span Recall@5/10/20 requires a whole labeled code-point span inside one returned passage; source-level hits and partial spans do not count. MRR@20 records the first passage covering any gold span. Both macro-average answerable questions; negative questions have null recall/MRR. Report duplicate burden, negative questions with candidates, split and category summaries separately.

Audit both production candidate branches before diversity/deduplication and all final results against workspace/type/source/collection/tag scope. Re-resolve every returned evidence handle and verify current typed version, full text, exact ranges, hash and excerpt. Any leakage or provenance inconsistency fails immediately. Retrieved malicious instructions remain data. This mechanical evaluation does not test semantic claim support, model truth or answer abstention.

The committed baseline contains stable handles/ranges and versioned digests, never query/source bodies, sessions, random database IDs or timings. The ignored local report adds a small in-process query latency diagnostic. Each answerable case must preserve its baseline recall cutoffs and reciprocal rank; averages cannot hide individual regressions. Different retriever versions can compare on unchanged corpus/evaluator/chunker identity. Cross-mode/profile comparison is deferred until semantic retrieval exists. Rebaseline only after reviewing the actual fixture/evaluator change and per-case outcomes.

## Measured outcome and remaining work

The initial keyword run over fifty cases has 42 answerable and 8 negative cases, gold-span Recall@10 0.690 and MRR@20 0.679, with zero scope/provenance violations and zero duplicate burden. Exact/identifier questions fare better than paraphrases. The proposed representative-corpus Recall@10 goal of 0.85 is not met by this synthetic baseline and is not an acceptance claim.

Tests cover scorer arithmetic, partial-span rejection, negative-case denominators, duplicate burden, fixture/path/hash/scope validation, per-case regression and identity checks, real role-scoped API/evidence queries, candidate leakage injection, tampered stored evidence with a self-consistent hash, sandbox guards and cleanup. These checks run against PostgreSQL without an external model.

Next: immutable embedding profiles and provider interfaces, deterministic fake batch/resume and fenced vector publication, then same-scope vector/hybrid ranking and comparisons. Real embedding provider/model/dimensions, retention, budget and live evaluations remain unselected. M3 remains in progress; generation, export/account erasure, backup restoration and hosted release remain later milestones.
