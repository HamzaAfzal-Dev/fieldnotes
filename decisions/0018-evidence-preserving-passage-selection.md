# ADR 0018 — Preserve new evidence in adjacent meaning-search passages

Status: Accepted — local implementation, 2026-10-18

## Context

The licensed public-document diagnostic exposes relevant documents whose returned passages omit the labeled evidence. On the twenty tuning questions, v2 hybrid Recall@10 is 0.55. Five of nine misses have exact gold evidence in the bounded vector candidates, but selection discards it. The canonical chunker deliberately overlaps adjacent chunks by 600 characters; v2 drops any candidate sharing even one character with a higher-ranked passage.

This loses substantive evidence without changing the model, input, scope or candidate ranking. Increasing the display cutoff cannot recover discarded passages. The remaining four tuning misses have no gold vector candidate and need separate investigation.

## Decision

For effective semantic/hybrid search, retain a partially overlapping candidate when it adds evidence outside a higher-ranked passage. Suppress a candidate only when an already selected passage of the same target kind and document fully contains its range. Keep ranking order, RRF, exact vector distance, candidate limits and the three-passages-per-document cap. Keyword mode, including model-outage fallback, retains its existing selection behavior and frozen regression gates.

Advance the non-keyword retriever version to `hybrid-rrf60-diverse-exact-cosine-v3`; fresh meaning searches use the new policy. Non-keyword request fingerprints reject v2 cursors, while keyword cursors remain valid. An old evidence handle still resolves its immutable passage through the ordinary authorization/lifecycle checks. No re-embedding, migration, provider processing or index rebuild is required.

The evaluator records public-only exact gold coverage from the audited lexical/vector candidate pools. These diagnostics identify evidence lost after candidate generation without writing query/source text. `--suite public --split tuning` keeps the whole corpus indexed and measures only the fixed tuning cases. Partial-suite execution is refused for the synthetic regression gates. Full public runs still include both splits and independent label review remains pending.

## Consequences and validation

Meaning results can show adjacent passages with shared context. The existing `duplicate_burden` metric counts every overlapping hit, including legitimate adjacent context; retain that metric unchanged for compatibility and disclose the tradeoff. Results still return exact immutable source/note ranges and preserve three-per-document diversity. Do not trim or merge quoted evidence without a separate provenance design.

The controlled tuning comparison raises hybrid Recall@10 from 0.55 to 0.80 and MRR@20 from 0.429 to 0.531. This isolates a selection loss, not a general model-quality guarantee. Full-corpus/holdout measurements and remaining misses are recorded in [the public evaluation guide](../evals/public/README.md). The tuning data informed the change; the visible holdout is not a blind benchmark. Keep representative quality acceptance open until the target and independent review pass.

PostgreSQL API/evidence tests cover source/note, semantic/hybrid and either adjacent passage ranked first, exact proof text and pagination. A separate cursor test verifies non-keyword version rejection and keyword continuity. Existing concurrency, authorization, deletion/profile and candidate-parity checks remain required. Browser search workflows verify integration. Revisit selection or candidate/model granularity only with measured evidence; do not relax scope or edit gold labels to improve metrics.
