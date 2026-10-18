# ADR 0016 — Local semantic and hybrid search

Status: accepted for local synthetic development, 2026-10-18.

## Decision

Deliver embedding storage/jobs, real local inference, scoped retrieval, search controls and evaluation together. Retain SvelteKit/FastAPI, PostgreSQL and the existing worker. Use pgvector-python 0.4.2 (MIT) for SQLAlchemy vector integration and optional FastEmbed 0.7.4 (Apache-2.0) with ONNX Runtime 1.31.0 (MIT). No orchestration framework, hosted model, account or paid service is added.

The initial English model is BAAI/bge-small-en-v1.5, 384-dimensional cosine embeddings, using the MIT-licensed Qdrant quantized ONNX distribution at revision `aa8f8b060edb00e03bfdd08813a2949946c8ba55`. Setup downloads a fixed list of model/tokenizer files from that revision. The immutable profile identity hashes the descriptor, including file SHA-256 values, library/runtime versions, query instruction and preprocessing. A missing, changed or incompatible installation fails closed to keyword search. Model files stay in ignored `.data/embedding-model`; no source body is sent to the model host.

The adapter tokenizes complete canonical chunks without truncation, splits into 384-token windows, embeds every window, averages and L2-normalizes. Queries use the model's retrieval instruction. Exact evidence continues to reference the unmodified canonical text. This pooling policy is an evaluated initial choice, not a guarantee of long-document quality. FastEmbed/runtime upgrades create a different profile and require rebuilding vectors.

## Publication and isolation

Separate source/note embedding tables have composite chunk/workspace FKs and immutable completed vectors. Each chunk/profile row doubles as a durable content-free job: attempts, next-attempt time and a lease token/expiry. Workers claim at most 16 rows with `SKIP LOCKED`, then run inference outside transactions. Publication rechecks author membership, active revision/generation, deletion, checksum, lease token and expiry. A crash releases work after 90 seconds; failed calls retry up to three attempts. `make embeddings-retry` explicitly resets exhausted work for the configured profile. Deleting chunks cascades through all profiles; late results cannot recreate rows.

A revision contributes vector candidates only when every current chunk has a vector for the requested profile. Incomplete generations remain keyword-searchable. A configuration/profile change builds separate rows; each generation becomes eligible atomically through the complete-coverage predicate. Profiles never mix in a query. For staged upgrades, keep the API on the old model root while a worker builds a second model root, then restart the API with the new root after evaluation. This slice has no hosted profile-management screen or automatic global profile promotion/rollback service.

## Retrieval and degradation

Keyword remains the API/UI default. Semantic mode uses exact filtered cosine distance; hybrid fuses the top 50 lexical and vector candidates with reciprocal rank fusion (`k=60`). Workspace, lifecycle, current version, type, source and all selected collection/tag predicates apply inside both queries. Results retain overlap deduplication, three passages per document, immutable evidence handles and bounded snapshot pagination. Snapshot metadata preserves effective mode, profile and fallback reason; subsequent pages recheck live evidence and organization without repeating inference.

Query inference runs in a subprocess with a 15-second deadline; document batches have a 60-second deadline, within the lease. At most two inference subprocesses run per API/worker process. Inference uses only installed, hash-verified files, offline Hugging Face settings and explicit local model paths. Missing dependencies/assets, saturation or failure yield labeled keyword results. Pending/exhausted chunk counts remain visible. No private input, provider stderr or exception payload is logged. This is process/deadline isolation, not a security sandbox for arbitrary model files; only the fixed downloaded model is supported.

## Validation and limits

Ordinary CI uses deterministic fake vectors, restricted to the test environment and labeled in responses. Real model evaluation is opt-in (`make semantic-setup`, then `make eval-hybrid` / `make eval-semantic`). It uses disposable databases and the same frozen fifty questions, API, raw candidate scope audit and exact evidence checks as the lexical baseline. See [the evaluation guide](../evals/README.md) for results and limits. Vector nearest neighbors include irrelevant candidates on unanswerable questions; they are not evidence of support or an answer-abstention mechanism.

Representative-corpus quality/latency, long-document pooling, distractors beyond the top-k window, staged profile migration acceptance and hosted capacity remain M3 gates. Revisit the model, pooling or ANN indexing only with measured quality/latency evidence. The small adapter can be replaced while preserving profile identity, job publication and evidence contracts.

References: [pgvector-python](https://github.com/pgvector/pgvector-python), [FastEmbed](https://github.com/qdrant/fastembed), [model distribution](https://huggingface.co/Qdrant/bge-small-en-v1.5-onnx-Q), [upstream model card](https://huggingface.co/BAAI/bge-small-en-v1.5).

## Follow-on larger-library validation

The v2 retriever enforces three vector candidates per document before the top-fifty branch bound, with one lookahead candidate for accurate `truncated` metadata. Hybrid checks both branch bounds; non-keyword cursor fingerprints include the retriever version. No embedding profile or schema changes are required. Tests now cover staged selection of incompatible deterministic profiles, partial-build fallback, rollback, retained cursors and all-profile deletion for source/note evidence. These are contract tests, not a second real-model deployment claim.

The starter corpus/baseline remain unchanged. A separate deterministic 95-document/70-case stress suite and keyword baseline run in ordinary checks; optional local semantic/hybrid modes report deeper evidence and larger-pool results. The [evaluation guide](../evals/README.md) records metrics and misses. Representative-corpus and hosted capacity acceptance remain open; synthetic threshold success does not close them.

## Follow-on index operations

The search screen now exposes configured-profile readiness and bounded failed-work recovery through authenticated workspace status/retry endpoints. Source summaries report complete active-generation coverage instead of a reserved false flag. Recovery requires the displayed profile, locks/rechecks the workspace and eligible evidence author, skips active leases, clears stale tokens and resets at most 64 exhausted rows; worker publication still supplies the final lifecycle fence. Status uses configuration metadata without invoking inference. No schema, model profile or ranking changes are needed. See [API contracts](../docs/08-api-contracts.md).

`make bench-retrieval` is an opt-in disposable-database probe at 10,000 chunks/workspace and 100,000 total. It uses the production chunker, guarded publication, non-owner application role and search/evidence/status APIs, with deterministic test vectors. It measures database/API transport and scope/provenance behavior, not model inference or semantic quality. A small version runs in ordinary tests. [Evaluation notes](../evals/README.md) record the measured workload and remaining representative/concurrent/hosted gates.

## Follow-on v3 evidence selection

[ADR 0018](0018-evidence-preserving-passage-selection.md) supersedes strict overlap suppression for effective semantic/hybrid results: adjacent canonical passages may share context while adding evidence; only fully contained ranges are suppressed. Ranking/candidate limits and the three-per-document cap remain. The non-keyword retriever advances to v3 without re-embedding; keyword behavior and keyword cursors retain compatibility.

## Follow-on v4 empty-keyword hybrid fallback

[ADR 0019](0019-hybrid-empty-keyword-fallback.md) adds bounded broader lexical candidates and balanced interleaving only for usable hybrid searches whose strict keyword branch is empty. Other routes keep their existing scoring/fallback. Non-keyword identity advances to v4, while embedding profiles, model assets, keyword ranking and stored indexes remain unchanged.

## Follow-on bounded inference admission

[ADR 0020](0020-bounded-query-inference-admission.md) supersedes immediate saturation fallback for local-model queries with a bounded 1.5-second slot wait and a six-outstanding-query cap per process. Queue time is subtracted from the existing 15-second deadline. At most two inference subprocesses execute; document batches keep nonblocking admission and their 60-second deadline. Existing keyword fallback and live authorization/publication checks remain in force.

## Follow-on direct ONNX execution and real asset migration

[ADR 0021](0021-offline-onnx-and-real-profile-validation.md) replaces the inference child's broad FastEmbed imports with the already installed ONNX Runtime/Tokenizers/NumPy execution path. All 112 reference vectors are identical, so existing profiles and stored vectors remain compatible. FastEmbed remains an opt-in reference and setup check. The new explicit FP32 installation target uses a separate immutable root; real local source/note profile switching, rollback, old cursors and all-profile erasure now pass. This does not select a second model family or claim a hosted rollout.
