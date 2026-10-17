# ADR 0019 — Hybrid fallback for an empty keyword branch

Status: Accepted — local implementation, 2026-10-18

## Context

After adjacent-evidence selection, the public technical-document sample has hybrid Recall@10 0.837. Seven misses lack gold in the bounded vector candidates. Natural-language questions often have no strict lexical candidates because the simple full-text query intersects all input words. A broader lexical branch can recover useful evidence without replacing the model or changing immutable chunks.

On the fixed twenty tuning cases, broad lexical retrieval with ordinary RRF improves ordering but leaves Recall@10 at 0.80: branch agreement still pushes newly recovered lexical-only evidence below the per-document cap. Alternating the bounded lexical/vector rankings recovers an additional tuning passage, reaching 0.85. The policy is fixed before the full/holdout run; labels remain agent-authored and independently unreviewed.

## Decision

Only when a requested hybrid search has usable vector candidates and **no strict lexical candidates across both sources and notes**, try an additional lexical query. Reuse PostgreSQL's `ts_debug('pg_catalog.english', ...)` to identify stopwords, while retaining each surviving original lowercased token rather than its stem. This remains compatible with the stored `simple` vectors. See [PostgreSQL's dictionary contract](https://www.postgresql.org/docs/17/textsearch-dictionaries.html) and [text-search debugging](https://www.postgresql.org/docs/17/textsearch-debugging.html).

Require 2–16 distinct non-stopword tokens. Refuse quoted phrases, case-insensitive `OR`, negative terms and out-of-bound token sets. Join surviving tokens as individually quoted alternatives and pass the generated query as a bound SQL parameter through the existing lexical candidate function. No input is interpolated into SQL, no source text is rewritten, and the generated query is neither logged nor persisted.

If the broader query returns candidates, alternate lexical then vector hits in ranked order, deduplicating by target kind/evidence ID. Consider at most fifty hits from each branch. The usual final scope/current-version publication checks, contained-range suppression and three-passages-per-document cap still apply. If no broader candidates exist, keep the original fusion. Strict-match hybrid queries keep RRF60; semantic-only, Words mode and model-outage/unready-index fallback retain their existing behavior.

Advance non-keyword identity to `hybrid-rrf60-rescue-interleave-exact-cosine-v4`. Existing v3 non-keyword cursors require a fresh search. Keyword cursors, embedding/model profiles, stored vectors and exact historical evidence remain compatible. No migration, model download, new dependency or hosted processing is required. The implementation reuses installed PostgreSQL.

## Validation, tradeoffs and limits

Broader lexical candidates can be irrelevant; interleaving can move a previously high vector hit down. This supplies evidence candidates for inspection, not verified answers. Keep negative support/abstention evaluation separate and disclose per-case quality changes. The full public/stress comparison and tuning alternatives are recorded in [the public guide](../evals/public/README.md).

The evaluator independently audits the broader raw candidate branch before trusting final results and reports its exact gold coverage separately from strict keyword/vector coverage. Candidate generation stays inside the authorized read-only ranking transaction with its existing SQL deadline; mutation/session/membership checks still occur before result publication. PostgreSQL tests cover absent-vector evidence recovery for sources/notes, unchanged modes/fallback, parser bounds/operators/Unicode, filters and workspace isolation, pagination, and deletion/revision/revocation during the additional branch.

The capacity harness adds a `hybrid_rescue` scenario over its existing synthetic corpus, independently checks that the natural-language query has no strict matches, alternates broad/source-scoped requests and audits exact evidence. Timing remains a fake-vector, warm-cache, in-process diagnostic; full inference, background indexing, cold starts and deployment remain separate gates. Independent public-label review is still required before adopting a representative quality baseline.
