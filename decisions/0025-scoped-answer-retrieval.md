# ADR 0025 — Bounded source and workspace answer retrieval

Status: Accepted for experimental local M4 use.

## Decision

Keep exact-passage admission and add two explicit scopes: selected imported sources (1–20 IDs), or the workspace's saved sources and authored notes. The scope selector defaults to manual passages. A scoped question is also the retrieval query, limited to 1,000 characters and the existing search query rules; manual questions retain the 4,000-character limit. Do not silently truncate or rewrite the question.

Reuse the hybrid search implementation, including authorization before optional local query embedding, current-generation ranking, document diversity, immutable profile matching and labeled keyword fallback. Ranking uses a read-only transaction without mutation locks. After ranking, reauthenticate the session, lock membership/workspace, validate every requested source again and resolve current evidence. A missing, foreign, deleted or changed candidate aborts admission rather than widening the scope. Search failures are errors, not empty evidence.

Inspect at most fifty ranked candidates and greedily retain up to eight whole immutable passages in ranking order within the existing character and model-context bounds. Skip passages that do not fit; never trim their evidence text. Record requested scope, effective mode, degradation reason, embedding profile, retriever version, candidate count and a limit notice. This is bounded retrieval, not full-document reading, exhaustive coverage or proof of absence. It can miss relevant and conflicting material. Support evaluation remains open.

Freeze actual evidence references and retrieval metadata when the server accepts the run; the worker does not rerank. Future source replacements, edits and index/profile switches cannot move these citations. Exact idempotency retries resolve the stored run before invoking retrieval, including terminal/stale runs; a different scope conflicts. Generation still requires provider-bound explicit consent and atomic workspace reservation. No-match results are durable `insufficient_evidence` runs, count toward the daily request limit, reserve/use zero generation units, and never enter the model worker. If candidates exist but none fit the model, reject with an actionable context error.

Migration 0015 adds nullable retrieval metadata; earlier manual runs retain null. Existing evidence deletion and membership invalidation clear it atomically through a before-update trigger. Deleting any explicitly scoped source also invalidates the run, even if that source supplied no selected passage. Workspace runs follow contributing-evidence deletion rules. Questions, output and evidence references are erased on invalidation; late publication remains fenced. Scope IDs and questions are not put in URLs, logs or browser storage.

## Alternatives and consequences

Client-side search followed by manual handle submission would not provide an authoritative source/workspace scope contract. A separate retriever would duplicate M3 ranking and access controls. Whole-document prompting would exceed the small model's context and obscure what evidence was actually used. Reusing the existing service needs no new library or paid service.

Revisit the fixed query/context/candidate limits after evaluating recall, disagreement coverage and claim support on the fixed M4 evaluation cases. Bounded repair, semantic support evaluation and final M4 acceptance remain separate tasks. This decision does not establish FN-09 acceptance or authorize private-beta deployment.
