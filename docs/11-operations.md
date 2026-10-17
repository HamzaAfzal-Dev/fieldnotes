# Deployment and operations

## Environments

Use local development, isolated test/CI, staging with synthetic content, and production/private beta. Each has distinct credentials, database, storage prefixes/buckets, provider budgets, session secrets, and callback origins. Do not copy private production source material into staging for debugging.

For hosted options, start with a web service, one durable worker, PostgreSQL with the selected vector extension, and private object storage. An optional restricted fetcher is isolated from private services. Choose a hosting region and confirm the provider/model processing implications before real private data is accepted.

Containers are a packaging option, not an authorization boundary by themselves. Run non-root processes with minimal filesystem permissions, parser resource limits, graceful shutdown, and deliberately scoped network access.

## Local development contract

After stack selection, provide a single documented command or short command sequence that starts DB/object-storage dependencies and application/worker processes. Provide a separate seed command that imports only the synthetic corpus. Keep external AI disabled by default; deterministic fakes should support the complete UI flow.

Document configuration purpose, whether it is secret, validation at startup, and a safe example. Reject missing required production settings. Typical groups: database URLs, object-store identity, session/auth settings, provider mode/model profiles, parser limits, concurrency/leases, quotas, origins, and log redaction.

Do not invent final environment variable names before choosing the framework. A web application and a worker may share domain configuration but should not share credentials with unnecessary privileges.

## Deployment pipeline

1. Build immutable, versioned artifacts from a reviewed commit with locked dependencies.
2. Validate migrations and compatibility against staging data shaped like production.
3. Run expand migrations using a dedicated migration identity.
4. Deploy compatible web/worker versions. Queue payload and pipeline version compatibility must be explicit.
5. Run readiness and synthetic smoke checks; verify no private data is included in traces.
6. Backfill in bounded jobs where needed. Monitor failure rates and index publication.
7. Remove old fields/indexes only after the rollback window and compatibility checks.

Do not execute destructive down migrations as an automatic rollback strategy. Application rollback is safe only when schema and stored payloads remain compatible. Record the image/version, migration version, prompt/retriever version, and active embedding profile with the release.

## Health and shutdown

A liveness endpoint reports whether the process is functioning; readiness checks only the dependencies required for its current role. Model-provider failure should not make the reader/editing web tier entirely unready. Worker readiness may check queue/database/storage access.

On shutdown, stop claiming work, finish within a grace period or release/expire leases safely, remove temporary parser resources, and stop heartbeats. Do not mark an in-progress job successful merely because the process is exiting.

## Observability without content leakage

Propagate a request/run/job trace ID. Log operation, stage, safe error code, retry count, duration, input size bucket, model/profile identity, and usage units. Do not log source bodies, note text, full questions, raw prompts, session tokens, or signed download URLs by default.

Proposed dashboards: request error/latency, ingestion completion/failure by format, oldest eligible job age, lease expiries, index generation publication failures, provider timeout/rate-limit rate, lexical-only degradation, AI reserved versus actual usage, orphan storage, export/deletion age, and backup freshness.

Proposed initial alerts: deletion cleanup older than 24 hours, queue age beyond the private-beta target for 15 minutes, repeated invalid citations, unusual authorization-denial spikes, provider budget near cap, failed backup, and failed restore verification. Tune thresholds to avoid alert fatigue. Every alert needs an owner and an action.

## Backup and recovery

Back up metadata and original artifacts. Embeddings and keyword indexes are derived and can be rebuilt, but their profile and generation manifests must be retained. An untested backup is not a recovery plan.

Proposed private-beta objectives: metadata recovery point within 24 hours and service recovery within 4 hours; tighten with point-in-time recovery if the chosen host supports and the product needs it. These are desired service targets, not demonstrated capabilities. Record the actual backup schedule and object versioning behavior.

Restore drill:

1. Restore into an isolated environment with external providers disabled.
2. Restore compatible object snapshots/manifests and check hashes/references.
3. Replay the content-free deletion ledger and revoke expired exports before any user access. Retain deletion-ledger entries longer than the oldest restorable backup plus the recovery/reconciliation window; otherwise an old backup can outlive the deletion evidence.
4. Verify account/workspace isolation, note revisions, evidence locators, and read/search behavior.
5. Rebuild derived indexes using known profile/pipeline versions where needed.
6. Record measured recovery time, data loss window, and unresolved gaps.

## Incident runbooks

**Indexing backlog:** inspect oldest jobs and stage durations; distinguish provider quota, parser stall, DB contention, and worker capacity. Pause bad-format inputs rather than scaling unboundedly. Confirm retries remain idempotent before restarting jobs.

**Provider outage:** disable new paid calls or open a circuit breaker after measured thresholds; preserve keyword search and reading; retry eligible jobs within policy. Do not continually fan out fallback providers without privacy consent and budget.

**Suspected data leak:** disable affected routes/credentials, preserve content-free audit evidence, identify impacted workspace scope, revoke tokens/downloads, and follow a prepared communication and incident process appropriate to the actual deployment. Restore service only after reproducing and testing the authorization fix.

**Bad migration:** stop incompatible workers, preserve writes/backups, roll back only compatible artifacts, and apply a reviewed forward fix where necessary. Do not discard newly saved user notes to make the schema fit an old binary.

**Deletion stuck:** keep visibility blocked, retry artifact cleanup with idempotent operations, inspect references and provider retention limits, and surface an honest cleanup status. Never clear the tombstone as a retry mechanism.

## Capacity and cost model

Avoid guessed provider prices. Keep a dated cost worksheet with the selected vendor's actual rates:

- Ingestion embedding cost = total newly embedded input tokens × rate per token.
- Reindex cost = affected corpus tokens × new profile rate, plus worker/storage cost.
- Answer cost = retrieved input + question/history input + output, each at the actual applicable rate.
- Monthly baseline = web + worker + database + storage + backups + observability + network transfer.
- Storage = originals + retained revisions/canonical text + vectors/index overhead + exports + backups.

A float32 vector has `dimensions × 4` bytes of raw values; this excludes DB/index/row overhead and other representations. Measure actual DB size and query memory rather than estimating a full deployment from the raw vector count alone.

Start with concurrency limits and budgets before optimization. Upgrade capacity when measured p95/recall or queue age misses the target under representative load. A larger database is not a remedy for an authorization filter missing from a query.

## Local meaning-index recovery

Search → Meaning index status loads current-profile coverage independently of queries. Refresh after the shared worker runs. When automatic attempts are exhausted, Retry failed indexing queues at most 64 eligible passages and reports the accepted count. Repeat deliberately for larger backlogs; an accepted request is not completed inference. A model change or uncertain response requires a status refresh before another browser retry. Active leases, completed vectors, deleted/historical evidence and revoked authors are excluded. Source list/reader meaning labels describe active-reader coverage; replacement publication requires new vectors. A configured model/readiness count does not perform an inference health check. See [API contracts](08-api-contracts.md) for profile and lease fences. The existing `make embeddings-retry` remains a local operator command; the UI uses the narrower authenticated workspace operation.

`make bench-retrieval` runs a disposable 100,000-chunk synthetic database/API probe without touching development content or invoking a model. It is opt-in because seeding is larger than ordinary tests. See [the workload and limits](../evals/README.md); actual deployments still require representative, concurrent and cold/warm measurements with inference included.

For contention diagnostics, `make bench-retrieval-load` adds concurrent reader/editor bursts over the same disposable capacity corpus and writes `.data/evals/load-capacity-latest.json`. Compare the shared-workspace and separate-workspace phase distributions to identify tenant-local versus wider contention. Reports distinguish expected 404/412 denials from unexpected errors and include durable revision/evidence checks. A successful audit does not imply the proposed latency budget passed: inspect `observed_targets` and operation p95 values. Inference, background indexing, production HTTP scheduling and sustained arrival rates need separate measurements. Use the bounded small command in [the evaluation guide](../evals/README.md) while iterating.

Fresh search ranking now uses a separate read-only repeatable-read transaction; final access/evidence/snapshot work retains the ordinary publication locks. A ranking timeout cannot leave a published snapshot; final-evidence timeout rolls publication back. Pooled connections return to write-capable isolation. This reduces save contention without changing the global mutation lock modes. The mixed-load rerun met proposed save/hybrid budgets but still missed keyword p95; investigate query cost with the same workload and representative data before changing ranking/indexes. See [ADR 0017](../decisions/0017-two-phase-search.md).

For keyword plan inspection on synthetic data, append `--plans` to the capacity module command in [the evaluation guide](../evals/README.md). Plans are collected after the measured requests from the actual candidate SQL; output whitelists node type, relation, row/loop counts, timing and buffer counters. SQL/query text, parameters, output expressions and filter/condition values are excluded. The command always builds its existing isolated synthetic database and does not attach a profiler to development/hosted content.
