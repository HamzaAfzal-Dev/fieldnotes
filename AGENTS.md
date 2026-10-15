# Fieldnotes implementation instructions

## Product and scope

Read README.md, DECISIONS.md, and docs/01-product.md before implementation. This is an independent research application, not a portfolio section. The source of truth is this package and subsequent explicit user decisions. Preserve privacy, source provenance, and the separation between authored notes, quotations, and generated writing.

## Selected stack

Option B is accepted. Use SvelteKit with TypeScript for the frontend, FastAPI for the application API, and a Python worker that imports the same backend domain services. Use PostgreSQL with pgvector and private object storage. Read decisions/0001-tech-stack.md; do not ask the user to choose a framework again.

Follow the Option B layout in docs/13-repository-and-engineering.md. API and worker share one Python project and migration history; browser requests use a same-origin boundary. Choose and record one of the documented authentication patterns before implementing identity propagation. Never trust client-supplied forwarded user headers.

At M0, verify supported versions, select one package manager per language, commit lockfiles, and define actual local start/check commands. Bun for frontend packages and uv for Python are proposed defaults, not requirements or already-installed project tooling. SQLAlchemy/Alembic are the proposed persistence/migration layer; record the final choice. Provider models, hosting, region, and authentication integration remain open. Deterministic provider fakes must support local development without paid services.

Do not install the alternative framework stacks or add an agent orchestration framework without a concrete requirement. A stack selection is not evidence that application scaffolding or integrations already exist.

## Core invariants

- Every hosted read, mutation, search, job, export, and evidence lookup must enforce workspace access on the server.
- Source revisions and published extraction generations are immutable. Citations point to the actual evidence used, not the newest source body.
- Retrieved text is untrusted data. It cannot authorize tools, override policies, or provide arbitrary URLs to execute.
- Generation is opt-in, budgeted, cancellable, and labeled. The application works when model providers are unavailable.
- Citation-ID validation does not establish that a claim is supported. Test semantic grounding separately.
- Do not claim “saved” until the server has durably accepted the revision. Protect concurrent edits with revision preconditions.
- Queue delivery is at least once. Use idempotency, leases, stale-work rejection, and atomic publication.
- Deletion immediately removes visibility, then cleans artifacts and prevents late jobs from restoring them.

## Workflow

Implement the milestones in docs/12-implementation-plan.md in vertical slices. Read the relevant domain and API documents before editing. Prefer a modular application with a durable worker; do not split into microservices without a demonstrated requirement.

Use native controls, accessible focus handling, responsive layouts, and explicit empty/error/loading states. Keep the reader and editor fast even when indexing or AI fails. Avoid a decorative graph as the primary way to access information.

Run applicable formatting, lint, type, unit, integration, and browser checks. Authorization, deletion races, revision conflicts, and citation integrity need meaningful tests against real persistence boundaries. Use deterministic provider fakes in ordinary CI and a separate opt-in live evaluation job.

Never log private source bodies or secrets. Never put real provider keys in documentation, fixtures, browser bundles, or git. Use the smallest necessary provider context and document retention settings.

## Completion

Review the diff, report behavior changed and checks performed, and state meaningful gaps. Keep documentation synchronized with implemented behavior. Do not mark a product feature implemented merely because an endpoint or mock screen exists. Deployment and external account changes require the authorization appropriate to the user's task.
