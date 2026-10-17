# M3 retrieval acceptance and remaining gates

M3 is **in progress**. Local semantic/hybrid retrieval and recovery work; the available diagnostics do not establish all quality and performance exit criteria. No hosted identity provider, region or deployment is selected by this acceptance record.

| Gate | Current evidence | Status |
| --- | --- | --- |
| Usable scoped keyword/semantic/hybrid search | Real local FastEmbed model, exact pgvector queries, current-generation completeness, shared filters and immutable evidence reader | Implemented locally |
| Outage/index recovery | Explicit keyword fallback, content-free configured-profile status, bounded leased retries, source readiness and stale publication fences | Implemented; PostgreSQL/browser checks pass |
| Frozen quality regression | Fifty-question starter suite plus 95-document/seventy-question stress suite; v4 hybrid stress Recall@10 0.992, MRR@20 0.922, zero scope/provenance failures | Synthetic checks pass; representative quality remains open |
| Public-document quality | Twelve licensed source records / 59 chunks / fifty fixed questions; keyword, semantic and hybrid comparison uses the existing scope/provenance audits | Hybrid Recall@10 0.860 meets the proposed 0.85 number; MRR falls from 0.601 to 0.591 and labels/tradeoffs await independent review |
| Sequential capacity | 10,000 chunks/workspace and 100,000 total; latest test-vector hybrid p95 362 ms and strict-empty hybrid 380 ms (six samples, co-running local checks) | Diagnostic passes scope/integrity; excludes inference and concurrency |
| Concurrent reader/editor integrity | Four tabs, one shared workspace then four separate workspaces; real authenticated search/evidence/reader/save/read requests | Two phases pass integrity, revision conflicts and scope denials |
| Concurrent latency | After the keyword plan optimization: shared-workspace keyword p95 529 ms, hybrid 643 ms, save 37 ms; separate-workspace p95 461/626/58 ms | All three proposed budgets met in this bounded synthetic sample; representative load remains open |
| Profile migration | Incompatible deterministic profile staging, partial-build exclusion, switch/rollback, pinned cursors and all-profile erasure for sources/notes | Contract checks pass; second real-model/deployment cutover remains open |
| Representative deployment load | Actual model inference, background indexing, production HTTP, cold/warm starts and selected hardware/region | Not validated |

[The evaluation guide](../evals/README.md) contains corpus dimensions, commands, metrics, failures and limits. Regression metrics assess retrieval of labeled evidence; nearest neighbors do not establish claim support or answer abstention. Generated answers remain M4 work.

## Next implementation and validation work

1. Independently review the fifty agent-authored questions/gold spans in the [licensed public technical-document sample](../evals/public/README.md), assess intended-user coverage and review the v4 recall/ranking tradeoff before adopting a representative quality baseline. The numerical Recall@10 target is now met (0.860), but Q16/Q40 lose prior coverage and holdout MRR falls. Keep those failures visible and review alternative valid evidence and question support. All three modes and tuning-only diagnostics are available. Keep quality acceptance separate from the passing frozen synthetic/CI suites and exact legacy-query parity test.
2. Run realistic concurrent/full-inference/background-indexing/cold-start and production-HTTP measurements. The bounded four-tab synthetic probe now meets its proposed keyword/hybrid/save timing budgets with scope, evidence and revision integrity checks passing. The search critical-section and keyword-query changes are implemented and measured; larger workload choices should follow representative evidence.
3. Exercise a second actual model/profile cutover and rollback in the eventual deployment environment. Hosted provider/region/retention choices remain pre-hosting decisions.

The ordinary `make check` suite includes a small version of the mixed-load probe plus an injected evidence-integrity failure and pre-allocation load bounds. `make bench-retrieval-load` is the opt-in full corpus command. No new paid services, browser storage, external processing or deployment changes are required for these synthetic checks. Temporary databases and originals are cleaned even when a probe fails. Raw timing reports remain local/ignored; the committed observation includes selected synthetic configuration/timing/count summaries only.
