# Local deployment on this machine

This is the selected M3 deployment target: built SvelteKit/Node frontend, Caddy same-origin gateway, FastAPI, a durable Python worker and PostgreSQL/pgvector on the current machine. Use **http://localhost:5183/library**. The development application at `http://127.0.0.1:5180` remains separate.

## Start and check

Prerequisites are the existing Docker/Bun/uv/Node toolchain, installed local embedding model and Caddy. Caddy 2.11.7 was installed with Homebrew on this Mac; Linux users can use the [official installation instructions](https://caddyserver.com/docs/install). This repository does not enable a system-wide Caddy service. All listeners bind to loopback.

```sh
# If needed: brew install caddy
make semantic-setup        # optional runtime + pinned model; verifies a matching existing installation
make local-deploy-setup    # infra, built frontend, separate DB migrations and idempotent synthetic seed
make local-deploy         # foreground supervisor; keep this terminal running
```

In another terminal:

```sh
make local-deploy-check    # Chromium against the actual built deployment; no fixture DB reset
make bench-local-deployment # opt-in compiled gateway + real inference load on a disposable DB
```

Select **Open local workspace** in the application. After `make generation-models-setup`, the Answers screen at `/answers` offers Qwen3.5 4B and retained Qwen3 8B, defaults to 4B, and uses a one-hour stalled-run guard with matching leases. Keep `make generation-models-serve` running separately. The historical single-model setup uses `make generation-serve`. Without an installed generation profile, the deterministic test provider remains selected. See [ADR 0032](../decisions/0032-selectable-local-answer-models.md). Both modes are labeled and require explicit per-run consent. See [local generation](21-local-generation.md) and [ADR 0024](../decisions/0024-local-qwen-generation.md). The seeded examples are synthetic. This deployment uses local identity and HTTP loopback; it does not weaken the production HTTPS/OIDC settings or enable a public/private-beta release. Keep content within the repository's synthetic/licensed-public validation scope until the remaining release gates are addressed.

## Processes and data

| Component | Listener / location |
| --- | --- |
| Caddy gateway | `localhost:5183`, bound to `127.0.0.1` |
| Built Node frontend | `127.0.0.1:4183` |
| FastAPI | `127.0.0.1:8003` |
| Python worker | No HTTP listener; shares this deployment's API configuration |
| PostgreSQL | Existing loopback cluster, separate database `fieldnotes_local` |
| Credentials / private originals | Ignored `.data/local-deployment` |
| Model assets | Existing ignored `.data/embedding-model`, read by the same local adapter |

The runner sets every backend setting explicitly, preserves Origin/session enforcement through the gateway and gives the frontend/proxy no backend configuration. The database uses the existing non-owner local application role; migrations use the separate local migration identity. The generated session key is private, persists across restarts and is never printed. Credentials are mode 0600 under a mode 0700 directory. Runtime `running.json` records component PIDs, source revision, profile and built-frontend fingerprint without private text or credentials. Child request/error output is not captured into content-bearing logs.

The setup command creates a missing database and runs forward migrations; it never drops or resets a database. Repeated seed calls preserve saved notes through idempotency. A failed migration/seed exits rather than falling back to another database. The fixed local credentials in the cluster remain local fixture credentials; production secret provisioning is a later release task.

## Stop and restart

Press Ctrl+C in the `make local-deploy` terminal, then run `make local-deploy` again. It stops its owned process groups, removes its running marker and leaves data/model assets intact. Readiness checks do not require successful generation or indexing. Busy model subprocesses are bounded and cannot outlive an explicitly terminated process group; unfinished durable jobs remain eligible under existing lease/retry rules. A held process lock or occupied listener prevents a duplicate runner.

After code changes, stop the runner, run `make local-deploy-setup`, then start it again. The setup rebuilds the frontend and applies compatible forward migrations. No schema downgrade is used as rollback. The synthetic acceptance check verified that an accepted Unicode revision and its session survive a managed process restart and that a stale save still receives `412`.

A sleeping or stopped computer is not an available service. Login-time startup, public DNS/TLS, hosted identity, private-beta security/operations, backups and restore drills remain M5 work. The target currently has no cloud region or external account to configure. [M3 acceptance](19-m3-acceptance.md) records the exact local scope and [ADR 0022](../decisions/0022-agent-reviewed-local-m3-acceptance.md) records the user's review/deployment choices.

## Repeated answer checks and prompt upgrades

The built-deployment suite uses the persistent local workspace and preserves its daily answer usage. Before generation it checks the required request slots and conservative full-context token capacity and skips with an explicit quota reason if insufficient. The answer workflow now needs two real calls (a supported draft and an absent-cost abstention); recovery needs two admission slots even when the original is cancelled. A quota skip is not a successful live generation/recovery witness. Keep earlier successful observations distinct and do not reset usage or raise budgets merely to rerun checks.

For the [v2 prompt update](../decisions/0028-question-specific-answer-prompt.md), stop the owned app/model processes, run `make generation-setup` to verify and refresh the recognized v1 asset manifest without download, and restart the generation service plus API/worker. Old consent and queued old-profile work cannot authorize the changed prompt. Completed historical outputs retain their original evidence. No database migration or model rebuild is needed.
