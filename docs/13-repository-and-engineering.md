# Repository structure and engineering conventions

## Repository ownership

Copy this folder's contents into the new repository root. Preserve README.md, AGENTS.md, DECISIONS.md, docs/, decisions/, and examples/. Add application directories using the selected Option B layout below. There are no required imports or paths back to PortfolioV3.

Do not copy the portfolio's package.json, Three.js dependencies, UI frameworks, or local skill folders by accident. Fieldnotes has its own scope. This package's portable AGENTS.md is sufficient to explain the core implementation invariants to a future coding agent.

## A or C — TypeScript web and worker

Proposed shape, adaptable to the chosen framework:

```text
apps/
  web/                 SvelteKit or Next.js routes and UI
  worker/              Durable job process entry point
packages/
  domain/              Services, IDs, rules, typed errors
  database/            Migrations, tenant-aware queries, transactions
  ingestion/           Extractors, canonicalization, chunking
  retrieval/           Lexical/vector/hybrid search and evaluation hooks
  providers/           Blob/model adapters and deterministic fakes
  contracts/           Boundary validation and DTOs
infra/                 Local service configuration and deployment artifacts
tests/
  integration/
  e2e/
  fixtures/
evals/                 Corpus manifests, labels, versioned evaluation reports
```

For a small application, equivalent folders inside one app are acceptable. A monorepo package per module is optional and should not add build configuration before it solves a real boundary problem. Server packages must not be imported into client bundles.

## B — Svelte and Python — selected

```text
apps/web/              SvelteKit UI and optional BFF
services/api/
  fieldnotes/
    domain/            Shared Python domain services
    api/               FastAPI routes and request validation
    persistence/       SQL layer and transactions
    ingestion/
    retrieval/
    providers/
    worker/            Process entry point; imports shared services
  migrations/
  tests/
contracts/             API description and generated client artifacts if chosen
infra/
tests/e2e/
evals/
```

Use one Python project/environment when API and worker share code. Generate or validate a typed frontend client against the accepted API schema if it reduces drift. Do not independently maintain two competing enums for job lifecycle or error codes. A generated client does not replace runtime validation of untrusted inputs.

## D — Django

Use domain-focused Django applications such as accounts, library, notes, ingestion, research, and lifecycle. Keep business authorization and publication rules in explicit services/query helpers callable by views and workers. Avoid putting critical invariants only in an admin form or a browser-specific view. Use database constraints for persisted invariants and integration tests for transaction semantics.

## E — Desktop

Keep the Svelte interface separate from native command handlers. Put persistence, ingestion jobs, and filesystem policy behind a narrow Rust/native boundary. Use explicit command schemas and capability scopes. Treat application updates, backup/export, local encryption, and schema migration as release-critical features. Do not expose an arbitrary “read file” or “run command” bridge to source content.

## Coding conventions

- Strict typing at boundaries; avoid unchecked `any`, blanket exception handling, and silent fallbacks.
- Use small domain operations and typed errors rather than a single controller that uploads, parses, embeds, and generates.
- Validate inputs once at the boundary and enforce persisted relationships in the database. Authorization remains explicit at service/query boundaries.
- Keep external calls outside open database transactions. Use bounded timeouts and cancellation handling.
- Parameterize SQL. Keep complex retrieval queries readable, tested, and explainable with query plans.
- Use code-point locator helpers and known normalization versions consistently across backend/browser.
- Separate server-confirmed state from local optimistic drafts. Restore controls/focus after failures.
- Comments explain why an invariant or workaround exists, not obvious syntax.

## Dependencies and versions

Choose supported stable framework/runtime/database versions at bootstrap. Record exact resolved versions in lockfiles and capture compatibility with parser, vector extension, ORM, editor, and deployment adapter. Read current official migration guides when upgrading majors. Do not write “latest” into a production deployment command as the only version policy.

Every significant dependency needs a concrete purpose, maintenance/license review, and a replacement/exit path appropriate to its importance. An editor or parser spike should use the corpus and UX acceptance criteria, not screenshots alone. Avoid copying a large RAG framework if direct retrieval/provider interfaces meet MVP requirements.

## Configuration and environments

Have a typed/validated startup configuration. Separate public frontend configuration from server secrets. Use production-safe defaults, explicit origin/proxy trust settings, and isolated test resources. Document all nondefault configuration and its effect on privacy or cost.

A provider implementation should expose capability/configuration metadata, not hard-code model names throughout the domain. Fake adapters must be deterministic, visibly nonproduction, and fail startup if accidentally selected for a real production AI mode where they could mislead users.

## Git and review

Keep PRs scoped to a user-visible slice and its tests. Review migrations, authorization, data lifecycle, provider payloads, and UI failure states together. Include the concrete trigger, final behavior, tests performed, and remaining gaps in the PR description.

Do not commit private fixtures, exported archives, keys, uploads, parser temp files, local databases, or developer recovery drafts. A later `.gitignore` should cover these without hiding source migrations or synthetic fixtures.

## CI commands to define during bootstrap

Provide commands for format check, lint, type check, unit tests, integration tests, browser tests, migration validation, deterministic retrieval evaluation, and production build. They may be consolidated in one task runner, but must be documented and usable from a clean checkout.

Keep paid live-provider evaluation separate from default CI. CI artifact retention must not expose private logs or screenshots. Test fixtures and screenshot data are synthetic.

## Export package contract

MVP exports a ZIP archive with a versioned manifest, Markdown notes, source metadata and permitted original files, canonical text when needed for annotations, annotations, links, and evidence references. Paths are relative and portable; filenames are sanitized and collision-safe; each file has a hash in the manifest. Do not include provider credentials, session tokens, embeddings by default, or internal storage keys.

An export is useful for leaving the product even before an automatic reimport feature exists. Arbitrary archive import later needs zip-slip/zip-bomb, ownership, schema-version, and ID-remapping validation. Do not advertise an unimplemented import path.
