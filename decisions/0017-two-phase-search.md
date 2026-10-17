# ADR 0017 — Separate search ranking from guarded publication

Status: **Accepted — implemented locally**

## Context

The four-tab synthetic capacity probe exposed shared-workspace lock contention. Search held the exclusive membership/workspace locks while calculating lexical/vector candidates and assembling snapshots. In the recorded 100,000-chunk run, shared-workspace keyword/hybrid/save p95 was 1436/1534/764 ms; separate-workspace saves were 26 ms. The locks order access revocation, source deletion, organization changes and bounded snapshot writes correctly, so simply removing them from publication would weaken existing guarantees. See [M3 acceptance](../docs/19-m3-acceptance.md).

## Decision

Split a fresh search into two database transactions:

1. Rank authorized, scoped candidates in a read-only `REPEATABLE READ` transaction with the existing two-second statement deadline. Check active workspace membership without a row lock before querying. Lexical and vector branches see one database snapshot. No membership/workspace row locks, content-bearing result, or durable search snapshot is produced in this phase. Keep only the bounded candidate IDs/types and effective retrieval metadata in process after it closes.
2. Recheck the authoritative session, then acquire the existing membership/workspace locks in their existing order. Revalidate requested filters, publish the ordinary bounded content-free snapshot, and assemble excerpts by rereading live current evidence and organization. Deleted, replaced, revised or unassigned candidates disappear from the returned page; new matches created after ranking require another search. Current coverage counts are sampled in this final transaction. Snapshot limits, expiration, cursor binding and page checks remain serialized under these locks.

Subsequent pages use the existing snapshot and the guarded publication/read transaction; they do not rank or infer again. The internal ranking record binds workspace, actor and the unchanged query/filter/mode/limit fingerprint. It is never accepted from the browser or persisted as private text. Inference remains outside database transactions with its existing pre-inference scope authorization. An expired/revoked session discovered after inference/ranking cannot publish results. The ordinary request-time session recheck is not a new transaction lock on the session row.

No global authorization helper or mutation lock mode changes. No database migration, model/profile change, retriever-ranking change or client-contract change is needed. Existing valid cursor fingerprints remain compatible. Fresh ranking and final publication both retain the two-second SQL statement deadline. Ranking failures roll back the read-only transaction; timeout keeps the established 503 `search_temporarily_unavailable` response, and pooled connections return to ordinary write-capable isolation afterward.

## Alternatives and consequences

Using shared membership locks throughout ranking would still delay mutations and would require a separate snapshot-write serialization rule. Dropping all locking would permit stale access/deletion responses and concurrent snapshot-bound races. Two phases retain a coherent candidate view and the established publication fence while shortening the critical section. They add a database round trip and can discard candidates whose lifecycle/scope changes between phases. This deliberately favors current authorized evidence over filling a page with stale results.

The final evidence/coverage work still holds locks. Long-running read snapshots can retain old MVCC versions until they finish, so ranking keeps the existing statement deadline and bounded candidate pools. This change does not establish representative quality, full-inference/background-indexing load, production HTTP capacity or hosted acceptance.

## Validation and revisit trigger

Real PostgreSQL tests pause ranking and prove saves, deletion/cleanup, replacement publication, revocation and organization changes can finish before it resumes; final responses recheck each change. Additional tests verify one candidate snapshot across branches, final membership/workspace lock ownership, the concurrent twenty-snapshot bound, session expiry and read-only timeout/pool recovery. Run `make bench-retrieval-load` for the same measured workload and record both remaining misses and improvements in [the evaluation guide](../evals/README.md). Revisit the final critical section or query plans if those measurements still miss the proposed budgets.

PostgreSQL semantics: [transaction isolation](https://www.postgresql.org/docs/17/transaction-iso.html), [explicit locking](https://www.postgresql.org/docs/17/explicit-locking.html).
