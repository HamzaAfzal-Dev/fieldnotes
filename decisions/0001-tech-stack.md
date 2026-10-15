# ADR 0001 — Technology stack

Status: **Accepted — Option B selected by the user on 2026-10-16**

## Context

Fieldnotes needs a private reader/editor, durable document processing, scoped hybrid retrieval, cited answers, and portable data. The user reviewed the five stack options and selected B, which follows the original Svelte and Python direction.

## Decision

Use this application stack:

| Responsibility             | Selected direction                                             |
| -------------------------- | -------------------------------------------------------------- |
| Frontend                   | SvelteKit with Svelte and TypeScript                           |
| Application API            | FastAPI and Python, with validated request/response boundaries |
| Durable processing         | Separate Python worker sharing the API's domain services       |
| Metadata and search        | PostgreSQL with full-text search and pgvector                  |
| Original files and exports | Private object storage                                         |
| Delivery model             | Hosted private web application                                 |

Use the Option B repository layout and same-origin API boundary described in the architecture and engineering documents. No application code is implemented by this decision.

## Bootstrap choices still open

Select supported exact versions and record lockfiles during M0. Bun and uv are proposed package-manager defaults. SQLAlchemy/Alembic are the proposed database/migration layer. Finalize the authentication integration and shared-session versus BFF-exchange pattern, job transport, storage implementation, host/region, and provider-processing mode before implementing their boundaries.

No paid provider, model, cloud vendor, or hosting subscription has been selected. Embedding/model profiles are versioned independently from the framework decision.

## Alternatives considered

A: SvelteKit/TypeScript throughout. C: Next.js/TypeScript. D: Django with progressive enhancement. E: Tauri/Svelte with local persistence. The [detailed comparison](../docs/02-tech-stack-options.md) remains as decision context; these are not active implementation targets.

## Consequences

The application has two language toolchains and an explicit frontend/API contract. The API and worker can share Python extraction, retrieval, validation, and evaluation logic. Authentication propagation, deployment, tracing, and versioned contracts need deliberate integration. Keep the backend modular and avoid unnecessary service splitting.

## Validation and revisit trigger

During M0, prove representative PDF extraction/locators, a scoped retrieval query, a note save/conflict workflow, and clean-checkout startup. These are pending implementation checks, not completed results. Revisit the framework decision only for a measured unmet requirement or an explicit change in product delivery goals.
