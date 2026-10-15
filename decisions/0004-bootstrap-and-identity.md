# ADR 0004 — Bootstrap and identity boundary

Status: Accepted for local foundation, 2026-10-16. Hosted launch is deferred. Identity scaffold/state details are superseded by [ADR 0008](0008-provider-neutral-identity.md); note cleanup worker behavior is superseded by [ADR 0007](0007-note-deletion.md).

## Context

Option B needs a runnable first slice without a cloud account. The browser must not propagate an unverified user ID. The repository initially contained only specifications.

## Decision

- Use Bun 1.4.2 for frontend dependency resolution and uv 0.13.1 for the single API/worker Python project. Keep `bun.lock` and `services/api/uv.lock` tracked. Runtime baseline: Node 24 LTS (tested locally on Node 26.12.0), Python 3.13 (resolved 3.13.16). Python tooling is installed locally with uv; Docker Desktop runs PostgreSQL.
- Pin SvelteKit 3.1.0, Svelte 5.57.2, Vite 8.3.4, adapter-node 6.0.0 and plugin-svelte 7.3.1. Use Kit 3's Vite configuration and `$app/tsconfig`; no legacy framework scaffold. TypeScript 6 is locked. Compatibility checked against the [official migration guide](https://svelte.dev/docs/kit/migrating-to-sveltekit-3) and actual package peer/engine metadata.
- Select SQLAlchemy 2.0/Alembic for persistence/migrations, psycopg 3, PostgreSQL 17 with pgvector 0.8.2. The [PostgreSQL support policy](https://www.postgresql.org/support/versioning/) covers this major. Exact Python versions are in the lockfile; FastAPI resolved to 0.143.2, SQLAlchemy 2.0.54, Alembic 1.20.0, Authlib 1.9.1.
- Select the **shared session authority** pattern. FastAPI owns authentication and validates an opaque session ID against PostgreSQL on each request. Starlette's maintained SessionMiddleware signs an HttpOnly, SameSite=Lax cookie; the cookie contains only the session ID (and temporary OIDC state during login), not provider credentials. Authlib implements OIDC state/nonce/token validation. Authlib and FastAPI support this integration in their [official session/client documentation](https://docs.authlib.org/en/latest/client/starlette.html). No password implementation or custom token protocol.
- Hosted identity is **invite/provision-only**: OIDC `iss`/`sub` must already map to a user. A vendor and provisioning interface remain deferred. The OIDC routes exist but a live provider is not configured or validated in this slice. Production configuration rejects default secrets, non-HTTPS origins, or missing OIDC settings.
- Local synthetic sign-in is an explicit POST and only exists in `local` mode, with an exact configured loopback origin and direct loopback connection. It opens one fixed synthetic account; it accepts no user ID. API and Vite bind to loopback. Forwarded user/IP headers do not establish identity. Never expose local mode over a tunnel or public host.
- Browser traffic uses `/api` under the frontend origin. Vite proxies locally. A hosted reverse proxy must route `/api` to loopback/private FastAPI and everything else to the Node application. SSR is disabled for this initial private app; SvelteKit does not independently resolve identity.
- All mutations require an exact Origin. Sessions expire after 8 hours and rotate at sign-in; logout deletes the authoritative record. Current active workspace membership is checked inside each domain transaction, with row locking against concurrent revocation.
- Use separate migration owner and non-owner application credentials. Application queries explicitly scope workspace IDs. RLS is deferred; no claim is made that the application DB role alone isolates tenants. The role cannot update or delete accepted note revisions. Composite foreign keys constrain the current pointer to the same workspace and parent note.
- Accept the PostgreSQL job-table direction from ADR 0003 for M2. Worker entry point currently checks database connectivity only; leases/dispatch/publication are not implemented.
- Use a private filesystem blob adapter for local development, keyed by UUIDs, mode 0700 directories/0600 files, create-only writes. It is not exposed by an HTTP route. Hosted private object storage vendor/region, backups, and retention are explicitly deferred before real data. No hosted deployment has occurred.
- Generation and embeddings are off. Deterministic fake adapters have no paid calls and cannot be mistaken for semantic retrieval in the UI. PDF and filtered-vector spikes run on synthetic data only; they are not an upload pipeline.

## Versions, purpose and licenses

MIT: Svelte/SvelteKit/Vite, Bun, SQLAlchemy, Alembic, FastAPI, Pydantic, DOMPurify, marked, Phosphor, Zod, Prettier, pytest, mypy. Playwright is Apache-2.0. uv is MIT/Apache-2.0; Python uses PSF; PostgreSQL/pgvector use PostgreSQL license. pypdf, ReportLab, uvicorn and itsdangerous use BSD-3-Clause. Authlib is BSD-3-Clause; psycopg is LGPL-3.0 (binary dependencies have their own licenses). axe-core uses MPL-2.0, with the Playwright integration MPL-2.0. Review redistribution notices again before packaging a hosted release.

Each dependency serves a direct boundary: OIDC/session validation, schema validation, SQL/migrations, safe Markdown, icons, tests, or build tooling. The note editor is a native textarea; Markdown is the exit format. SQL migrations and PostgreSQL data remain portable. No agent framework, rich editor, graph library, or paid provider is installed.

## Consequences and revisit

This is a local foundation, not a production privacy claim. Complete hosted provisioning/recovery, live OIDC tests, rate limiting, ingress limits, region, storage, deletion/export, backup/restore, and release security gates before accepting private data. A local filesystem is not the final hosted storage implementation.

Note create idempotency keys are retained for the life of the note/workspace in this slice. A retry returns the same resource (its current revision); different content with the same key is rejected. Lists use signed workspace-bound ID cursors, 50 per page, with local sorting/filtering of loaded notes. This title filter is not FN-06 search. Each accepted editor save creates a new revision, including title snapshots. No history coalescing occurs.
