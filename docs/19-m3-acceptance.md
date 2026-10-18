# M3 local retrieval acceptance

M3 implementation and **local acceptance are complete for the user-selected scope**: agent-reviewed technical evidence retrieval and a built application deployed on this machine. The user requested Codex perform the review and use the current machine for deployment; [ADR 0022](../decisions/0022-agent-reviewed-local-m3-acceptance.md) records that decision. No independent human review, public-hosted deployment, generated-answer correctness or private-beta release is claimed.

## Accepted local scope and evidence

| Gate | Evidence | Local result |
| --- | --- | --- |
| Scoped keyword/semantic/hybrid search | Real local model, exact pgvector queries, complete current generations, shared filters and immutable evidence reader | Pass |
| Outage/index recovery | Labeled keyword fallback, configured-profile status, bounded leased retries and stale publication fences | PostgreSQL/browser checks pass |
| Frozen regression | Fifty-question starter and 95-document/seventy-question stress suites; v4 hybrid stress Recall@10 0.992 / MRR@20 0.922 | Regression and scope/provenance checks pass |
| Reviewed public quality | Codex source/context review of all fifty frozen questions; 43 supported retrieval anchors, seven unsupported scoped questions; no label changes | Recall@10 0.860 exceeds 0.85; MRR 0.591 and visible losses accepted for local retrieval |
| Vector execution parity | 112 public passage/query/edge-case vectors compared with pinned FastEmbed reference | Maximum absolute difference zero; existing profile preserved |
| Database capacity diagnostic | 10,000 synthetic chunks/workspace, 100,000 total; fake-vector hybrid p95 362 ms, empty-keyword hybrid 380 ms | Scope/integrity and declared transport budgets pass; excludes real embedding inference at this size |
| Local real-inference concurrency | Twenty rounds, three readers plus editor, separate indexing process, twelve public sources / 59 chunks | 30/30 hybrid calls retain meaning; direct API p95 961 ms |
| Built deployment boundary | Actual built Node frontend, Caddy same-origin gateway, loopback API and worker; equivalent isolated load fixture | 30/30 hybrid calls retain meaning; hybrid p95 942 ms, keyword 90 ms, saves 44 ms; integrity and local budgets pass |
| Real asset-profile migration | Distinct quantized/FP32 BGE assets; source/note partial-build exclusion, switch/rollback, old cursors, scope denial, all-profile erasure and late-result rejection | Pass locally; same model family, no new-family quality claim |
| Browser and restart durability | Browser sign-in/save/reload/real meaning indexing/exact evidence, foreign Origin/workspace/forwarded-user rejection; managed restart | Pass; session, accepted Unicode revision and stale-save protection survive restart |

The [agent review](../evals/public/agent-review.json) binds every judgment to the fixed corpus/case digests and permitted source scope. It explicitly records the reviewer as Codex and `independent_human_review=false`. Short anchors Q14/Q18/Q32/Q43 need surrounding qualifiers/context; they are retrieval anchors rather than standalone claim-support proofs. All frozen source/case bytes and synthetic baselines remain unchanged. The public suite is not adopted as an independently reviewed CI baseline.

The v4 quality tradeoff is accepted for local evidence inspection: Q23/Q24/Q36 recover while Q16/Q40 lose prior coverage; six misses remain Q16/Q25/Q35/Q39/Q40/Q42. MRR falls from approximately 0.601 to 0.591 while Recall@10 improves from 36/43 to 37/43. All seven negative questions still receive vector candidates. M4 must separately implement and evaluate support, evidence sufficiency and abstention before presenting generated answers.

## Selected deployment

The application is available at **http://localhost:5183/library**, using the built SvelteKit adapter-node frontend, Caddy, FastAPI, durable worker and a separate persistent `fieldnotes_local` PostgreSQL database. Listeners are loopback-only. Private credentials/originals are in ignored `.data/local-deployment`; local identity remains explicit and production HTTPS/OIDC requirements remain enforced. The development application/database are separate and were not reset. See [local deployment operations](20-local-deployment.md).

The [local engineering record](../evals/public/m3-local-validation.json) preserves prior reference/profile/quality measurements. The [deployment acceptance record](../evals/local-deployment-acceptance.json) records the built-gateway workload, browser and restart findings. Timing reports declare the current Apple M1/8 GiB environment and cache/load limits. No cloud region or external provider account is selected; this machine is the agreed local target.

## Evidence still required before broader release

M5 must validate intended-user/domain/language coverage and independent human assessment as appropriate for real private data, combined representative-scale real-model load, machine-cold behavior, remote TLS/network/identity, hosted rollout/rollback if hosting is selected, backups/restore and operational/security acceptance. The separate 100,000-chunk synthetic capacity probe and 59-chunk real-model probe are complementary diagnostics; they do not establish full-scale real-model capacity. Foreground deployment on this machine does not establish uptime while the machine sleeps or stops.

These are explicit broader-release limits, not silently passed checks. M4's next local slice can now implement durable, opt-in answer runs over selected evidence with deterministic provider transport, then real generation/support evaluation under its own budget/cancellation/privacy gates.
