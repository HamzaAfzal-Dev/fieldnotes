# Tech stack options and selection guide

## How to choose

Choose the system you can build, debug, and operate consistently. Fieldnotes needs reliable ingestion, immutable evidence, and private retrieval more urgently than it needs a large ecosystem of agent tools.

**Option B is selected by the user as of 2026-10-16.** This comparison is retained as decision context. Options A–D implement the hosted reference design. E is a different local-first product variant. The comparison below is engineering judgment for this project, not a benchmark or a claim of framework superiority.

| Option | Application                                       | Worker                    | Storage/search                                                   | Best reason to choose it                                                | Main cost                                                                       |
| ------ | ------------------------------------------------- | ------------------------- | ---------------------------------------------------------------- | ----------------------------------------------------------------------- | ------------------------------------------------------------------------------- |
| A      | SvelteKit + TypeScript                            | TypeScript process        | PostgreSQL + pgvector; private object storage                    | One primary language and familiarity with the existing Svelte work      | Advanced document processing may eventually call a Python worker                |
| B      | SvelteKit frontend/BFF + FastAPI                  | Python process            | PostgreSQL + pgvector; private object storage                    | Python ingestion, retrieval experiments, and evaluation are central     | Two language toolchains and an explicit API contract                            |
| C      | Next.js + TypeScript                              | TypeScript process        | PostgreSQL + pgvector; private object storage                    | Prefer React and its editor/component ecosystem                         | Careful server/client boundaries and caching discipline                         |
| D      | Django + server-rendered templates, optional HTMX | Python process            | PostgreSQL + pgvector; private object storage                    | Prefer integrated authentication/admin and a Python-centric application | Rich editor interactions require progressive client enhancements                |
| E      | Tauri + Svelte + Rust boundary                    | Local Rust/process worker | SQLite FTS5 + a selected local vector implementation; filesystem | Offline personal desktop use and local data custody are primary         | Packaging, updates, local models, and future sync are separate engineering work |

## A — SvelteKit and TypeScript

**Proposed components:** SvelteKit with a supported Node deployment target, TypeScript, PostgreSQL, pgvector, private S3-compatible object storage, and a separate Node worker from the same repository. Use Bun as a package manager if desired; choose and test the production runtime explicitly rather than assuming package-manager compatibility proves runtime compatibility.

For typed SQL/migrations, evaluate Drizzle or a smaller SQL query layer against composite foreign keys, transactions, vector operators, and migrations. Keep complex retrieval SQL explicit. An ORM must not obscure tenant scope or query plans.

Use a maintained session/authentication integration chosen during M0. For durable jobs, begin with the leased PostgreSQL job design in the architecture document or evaluate a maintained PostgreSQL-backed queue. If using a queue library, adopt its lifecycle and transactional-enqueue pattern rather than implementing a second conflicting state machine.

**Shape:** browser → SvelteKit server → application services → PostgreSQL/object storage; worker reads committed job records and invokes parsers/providers. Shared TypeScript packages can hold validation schemas and error codes. Never share server secrets or DB modules with client bundles.

**Advantages:** smallest web stack here; straightforward shared types; direct fit with the portfolio's Svelte familiarity; provider APIs can be called over HTTP without a Python API layer.

**Tradeoffs:** evaluate PDF extraction quality and tokenizer support early. Add a narrowly scoped Python parser process only when test documents demonstrate a need. Do not introduce a network service simply to make an embedding API call.

SvelteKit provides a standalone Node server adapter; verify the selected major version's configuration instead of copying old examples. [Official Node adapter documentation](https://svelte.dev/docs/kit/adapter-node).

## B — SvelteKit and FastAPI

**Proposed components:** SvelteKit for interaction and same-origin browser requests; FastAPI for the application API; Pydantic for boundary validation; SQLAlchemy/Alembic or an explicit Python SQL layer; PostgreSQL/pgvector; private object storage; a separately deployed Python worker. Use `uv` or another selected Python environment manager consistently and commit a lockfile.

Deploy browser requests behind a single origin. Either route `/api` to FastAPI at the trusted proxy and use one shared session authority, or let SvelteKit act as a BFF that exchanges a short-lived, signed service credential. FastAPI must verify issuer, audience, expiry, and the original user/workspace membership. A user-controllable `X-User-Id` header is never identity. See the architecture document for the two supported authentication boundaries.

Use the same domain service layer in the API and worker. Keep provider integrations behind Python interfaces. A lightweight custom leased job table is enough initially; a maintained task queue is a valid alternative when delayed jobs, scheduling, or concurrency requirements justify its infrastructure.

**Advantages:** convenient boundary for experimenting with parsing and retrieval; Python evaluation code can reuse domain logic; frontend remains Svelte.

**Tradeoffs:** separate contracts, environments, deployment units, and debugging traces. Do not duplicate authorization in a way that produces two inconsistent sources of membership truth.

FastAPI's in-process background tasks are not the durable ingestion system specified here. Its docs distinguish small post-response work from heavier workloads that may benefit from a queue. [Official background-task guidance](https://fastapi.tiangolo.com/tutorial/background-tasks/).

**Recommendation:** choose B if the learning goal includes Python-based retrieval and document processing. It is the closest match to the original Fieldnotes concept, but A is simpler when provider APIs and ordinary text extraction are sufficient.

## C — Next.js and TypeScript

Use Next.js, TypeScript, PostgreSQL/pgvector, private object storage, and a durable TypeScript worker. A React editor can be selected by a small spike measuring Markdown round-tripping, selection anchoring, keyboard behavior, and bundle impact.

Keep database access and authorization in server-only application services. Server rendering and action invocation do not replace permission checks. Explicitly scope or disable shared caches for private content and test that logging out or changing workspace cannot reveal cached results.

**Advantages:** appropriate when React is the preferred frontend; many editor integrations can be evaluated.

**Tradeoffs:** unnecessary migration cost if the only reason is popularity. Do not place long PDF parsing or embedding work inside a request handler or assume a serverless response can leave reliable background work running.

[Official Next.js data-security guidance](https://nextjs.org/docs/app/guides/data-security) explains server-side data handling and authorization boundaries; pin a supported release at bootstrap.

## D — Django and progressive enhancement

Use Django, PostgreSQL/pgvector, private object storage, a Python worker, and server-rendered templates. Add HTMX or small TypeScript components only for specific interactions such as editor save status, evidence drawers, and job polling. Django REST Framework is optional if a separate API client becomes a requirement.

**Advantages:** integrated authentication, migrations, forms, and administrative tooling; strong fit for a Python-first builder who wants fewer application layers.

**Tradeoffs:** a sophisticated block editor or offline client can eventually require more client state than a template-first UI. Test the desired editor before committing. Restrict admin access and do not expose private source bodies through an unprotected admin deployment.

Run the selected Django version's deployment checks; settings for debug, secrets, HTTPS, hosts, and cookies need production configuration. [Official deployment checklist](https://docs.djangoproject.com/en/5.2/howto/deployment/checklist/).

## E — Local-first desktop

Use a Tauri shell, Svelte UI, local SQLite with FTS5 for keyword search, and a versioned local vector store chosen in a spike. Keep a manifest tying vectors to the same immutable source/chunk IDs. A local vector extension is an option, not an assumed dependency. Select and test its distribution support, license, index behavior, and rebuild strategy.

Store originals in an application-owned directory. Restrict native commands to explicit capabilities and filesystem scopes. Importing a document must not grant that document access to arbitrary local files. [Tauri capabilities](https://v2.tauri.app/security/capabilities/) define access boundaries; [SQLite FTS5](https://www.sqlite.org/fts5.html) provides full-text indexing.

**Provider modes:** entirely local inference, optional external inference with explicit consent, or search-only. Local inference has real memory, performance, model-license, and packaging costs. Local storage is not automatically encrypted and does not make external-provider requests private.

**Required changes from hosted docs:** replace workspace membership enforcement with application-profile/OS file boundaries; remove server-only session assumptions; use local jobs and IPC instead of HTTP where appropriate; design encryption/key recovery and signed updates; retain provenance, citation, export, and deletion invariants. Offline use does not imply synchronization. Conflict resolution, sync protocol, and key management belong to a separate later project.

Choose E only if desktop/offline is a primary requirement. It is not the default recommendation for getting a web beta working quickly.

## Shared infrastructure choices for hosted options

- Start with PostgreSQL for metadata, keyword search, vectors, and job state. A separate vector database requires measured evidence: latency/recall at the target corpus, operational constraints, or features PostgreSQL cannot reasonably supply.
- Store uploaded binaries privately in object storage; never on an ephemeral web filesystem. Use short-lived authorized downloads.
- For small workspaces, exact vector search is a useful correctness baseline. Add approximate indexes after measurement. Filtered approximate search can affect recall; benchmark with real workspace filters. [pgvector documentation](https://github.com/pgvector/pgvector).
- Start with containerized web/worker services plus managed PostgreSQL/object storage, or a single secured host if you can operate backups. Serverless web hosting is possible, but durable worker execution and storage still need explicit services.
- Managed authentication/storage platforms are optional. Compare data region, export, backup, extension availability, billing, vendor access, and portability. “Managed” does not remove tenant authorization or recovery tests.

## Selection worksheet

Rank these priorities from 1–5: shipping speed, Svelte familiarity, Python learning, React preference, offline use, privacy from providers, operations simplicity, and future collaboration. Apply your own weights; do not treat guessed numerical framework scores as evidence.

Before committing, perform one bounded spike: import a representative PDF, preserve its paragraph/page references, index and retrieve it with a workspace filter, and run a sample editor save/conflict flow. Use a fake provider for most of the spike. Record results, selected versions, library licenses, deployment target, and remaining concerns in ADR 0001.

**Decision shorthand:** A = simpler Svelte web app; B = Svelte + Python research stack; C = React web app; D = Python monolith; E = offline desktop.
