# M3 retrieval acceptance and remaining gates

M3 is **in progress**. Local semantic/hybrid retrieval and recovery work; the available synthetic evidence does not establish all quality and performance exit criteria. No hosted identity provider, region or deployment is selected by this acceptance record.

| Gate | Current evidence | Status |
| --- | --- | --- |
| Usable scoped keyword/semantic/hybrid search | Real local FastEmbed model, exact pgvector queries, current-generation completeness, shared filters and immutable evidence reader | Implemented locally |
| Outage/index recovery | Explicit keyword fallback, content-free configured-profile status, bounded leased retries, source readiness and stale publication fences | Implemented; PostgreSQL/browser checks pass |
| Frozen quality regression | Fifty-question starter suite plus 95-document/seventy-question stress suite; hybrid stress Recall@10 0.942, MRR@20 0.867, zero scope/provenance failures | Synthetic checks pass; representative quality remains open |
| Sequential capacity | 10,000 chunks/workspace and 100,000 total; test-vector hybrid p95 574 ms in the recorded sequential run | Diagnostic passes scope/integrity; excludes inference and concurrency |
| Concurrent reader/editor integrity | Four tabs, one shared workspace then four separate workspaces; real authenticated search/evidence/reader/save/read requests | Two phases pass integrity, revision conflicts and scope denials |
| Concurrent latency | Shared-workspace keyword p95 1436 ms, hybrid 1534 ms, save 764 ms in the recorded burst sample | Proposed 750/1500/500 ms targets missed; requires follow-up |
| Profile migration | Incompatible deterministic profile staging, partial-build exclusion, switch/rollback, pinned cursors and all-profile erasure for sources/notes | Contract checks pass; second real-model/deployment cutover remains open |
| Representative deployment load | Actual model inference, background indexing, production HTTP, cold/warm starts and selected hardware/region | Not validated |

[The evaluation guide](../evals/README.md) contains corpus dimensions, commands, metrics, failures and limits. Regression metrics assess retrieval of labeled evidence; nearest neighbors do not establish claim support or answer abstention. Generated answers remain M4 work.

## Next implementation and validation work

1. Reduce the measured same-workspace search/save contention while preserving ordered access revocation, deletion visibility, coherent current-evidence selection and bounded snapshots. Reproduce the original lock behavior with deterministic real PostgreSQL concurrency tests, then rerun the same mixed-load command and record failures as well as improvements.
2. Evaluate a permissioned representative corpus and questions, then run realistic concurrent/full-inference/background-indexing/cold-start measurements. Keep this separate from the small synthetic/fake-vector CI gate.
3. Exercise a second actual model/profile cutover and rollback in the eventual deployment environment. Hosted provider/region/retention choices remain pre-hosting decisions.

The ordinary `make check` suite includes a small version of the mixed-load probe plus an injected evidence-integrity failure and pre-allocation load bounds. `make bench-retrieval-load` is the opt-in full corpus command. No new paid services, browser storage, external processing or deployment changes are required for these synthetic checks. Temporary databases and originals are cleaned even when a probe fails. Timing artifacts remain local/ignored and contain configuration/timing/count metadata only.
