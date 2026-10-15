# Foundation build status — 2026-10-16

## Delivered slice

M0 bootstrap plus the M1 note save/conflict and collections/tags/connection workflows. This is a runnable local application, not an MVP completion claim.

| Area | Implemented behavior | Remaining gate |
| --- | --- | --- |
| Stack/tooling | SvelteKit 3 + TypeScript, FastAPI, shared worker project, PostgreSQL/pgvector, Bun/uv locks, formatting/lint/types, Make commands, CI definition | Run CI on a connected repository; this directory initially has no Git metadata |
| Identity | Shared-session boundary, signed HttpOnly SameSite cookie, DB expiry/revocation, Authlib OIDC routes, provision-only subject mapping | Real provider, provisioning/recovery, live integration, deployment ingress and rate limiting |
| Workspace | Explicit membership checks inside scoped domain transactions, composite revision references, non-owner app role | Expand denial matrix as each resource family is implemented; no RLS claim |
| Notes | Create/list/read/update, immutable authored revisions, SHA-256 body hashes, title snapshots, ETag/If-Match, create idempotency | Delete lifecycle, full M1 acceptance |
| Organization | Workspace-scoped collections/tags, normalized uniqueness, revision-protected rename/removal and note assignment, composite membership FKs, server-filtered library with filter-bound cursors | Source organization when sources exist in M2 |
| Connections | Authored directed note-to-note links, optional explanations, incoming/outgoing lists, title-only candidates, scoped cursors, duplicate/retry guards and removal tombstones | Source connections after source capture exists; no generated suggestions or semantic support claims |
| Library/editor | Responsive library, loaded-title filter, sorting, paging, Markdown textarea/preview, 750 ms autosave, server-confirmed status, offline retry, conflict comparison/copy/reload, navigation guard | Full screen-reader review, dark theme, opted-in local recovery if desired |
| Providers | Deterministic test fakes; external AI off | Real provider choices, budgets and live evaluation in M3/M4 |
| Storage | Private UUID-keyed filesystem adapter, create-only writes; not connected to upload routes | Hosted object storage and region before private data; M2 upload admission/cleanup |
| Spikes | Two-page synthetic text PDF extraction with code-point page ranges; actual pgvector distance query with workspace filter; browser two-tab conflict test | PDF paragraph/table/layout quality on representative corpus and sandbox limits; no production parser claim |
| Worker | Entry point shares project and checks DB | Durable table, leases, retries, cancellation, publication, deletion races in M2 |
| Delivery | Loopback local app and isolated PostgreSQL test database | Hosting, region, backup/restore, monitoring, retention and private-beta security gates |

## Check coverage

The PostgreSQL integration suite uses the non-owner application role for normal queries and a separate owner only for synthetic setup/cleanup. It exercises workspace read/list/create/write denial; untrusted forwarded identity; committed revision/history behavior; simultaneous conflicting saves; immutable revision DB permissions; composite foreign keys; missing/stale preconditions; idempotent create/replay mismatch; revoked/expired sessions and membership; replay after logout; origin rejection; request bounds; unknown writable-field rejection; and no-store responses. Synthetic PDF and vector spikes run without paid services.

Browser tests run against dedicated local servers and the test database, covering create/save/reload, Markdown sanitization, title filtering, two-tab conflict preservation/comparison, offline retry, mobile reflow, navigation and sign out. Screenshots and traces are not uploaded by CI. All test content is synthetic.

## Implementation notes

The initial migration is a frozen schema snapshot. Follow-on migrations must not import evolving application metadata. Alembic owns version history; no startup create-all behavior runs. The local test database setup is idempotent and never resets the development database. Before each browser run, a narrowly scoped helper clears only the fixed synthetic browser-workspace content and sessions in `fieldnotes_test`, then reseeds it. This keeps repeated local runs independent of old test notes and pagination limits.

Note create retries serialize per actor/workspace. Membership rows also serialize the initial small application's note operations, keeping revocation and note commits ordered; revisit lock granularity if measured contention warrants it. Revision uniqueness and pointer foreign keys still protect persistence boundaries.

Browser validation complements server checks; it does not authorize writes. Markdown is escaped/sanitized for preview, raw HTML and arbitrary embedded resources are removed, and quotations/generated writing are not invented. Library title filtering operates only on loaded notes and is labeled accordingly; FN-06 search remains unimplemented.

No FN-01 through FN-13 requirement is marked complete solely from this slice. Full hosted account security, note CRUD/lifecycle, source ingestion, annotations, evidence integrity, generation, search, export, deletion and restore gates remain outstanding. Citation/deletion-race tests are required when those domains exist, rather than represented by mocks now.

## Verification recorded for this slice

- `make check`: formatting, Ruff, Svelte/TypeScript, mypy, 28 PostgreSQL/provider/spike tests, portable documentation/fixtures, Alembic schema drift check, and production build pass.
- `make e2e`: 13 Chromium workflows pass, including automated axe scans of the library and editor, 320 px reflow, mobile drawer focus trap/restore, offline recovery, and two-tab revision conflicts, organization lifecycle/filtering, stale organization drafts, offline assignment retry, and accessible organization forms. Automated accessibility scans are not a full screen-reader or WCAG conformance assessment.
- `make worker-check`: database connectivity passes; no job execution is claimed.
- Built Node server smoke test: HTTP 200, expected nonce-based CSP, and no browser runtime errors. A production reverse proxy and hosted identity remain unverified.
- Resolved database runtime: PostgreSQL 17.10 with pgvector 0.8.2. Local checks ran on Node 26.12.0 and Python 3.13.16. CI is configured for Node 24, but has not run on a remote repository.
- Authlib/Starlette emit deprecation notices about their httpx compatibility path; functionality passes. Review the httpx2 migration before hosted identity validation.

## Organization slice

Collections and tags are now usable from management through note assignment and server-filtered library views. Names are Unicode-normalized for workspace uniqueness. Label removal atomically detaches assignments and changes affected notes’ metadata revisions; it never deletes note bodies/history. Content and metadata saves use separate preconditions. Tests exercise two-tenant denial on each organization endpoint, direct composite-FK rejection, assignment rollback, simultaneous stale assignments, and removal during assignment with no restored association.

See [ADR 0005](../decisions/0005-note-organization.md) for exact bounds, filter semantics, and concurrency choices. FN-05 remains partial until source organization exists. Note deletion and hosted identity remain M1 gaps; M1 is not marked complete.

## Note connection slice

Manual note connections now cover create, follow, incoming backlinks, and removal from either endpoint. The UI labels origin and direction, and uses plain text for authored explanations. Relation choices come from the authorized server catalog. A connection does not mutate either note’s content or metadata revision. Its link targets the current note identity; it is not an immutable evidence citation or proof of semantic support. Source links remain pending M2.

`0003` adds only connection/creation-ledger tables and indexes. Composite references and checks enforce same-workspace endpoints, no self-links, supported relations and authored origin. Default tests include every connection route’s tenant-denial boundary, raw FK/check rejection, duplicate concurrent creates, scoped cursor paging and a remove-versus-create-retry race. Removal hides the connection and clears its explanation in one transaction; a saved creation key cannot restore it. The browser offers a separate explicit new-action path after a removed retry.

The editor is keyed by note ID so following a connection loads the correct note, organization, and links. Unsaved connection drafts share the existing navigation guard, and failed/lost-response saves preserve the draft independently of authored text. Browser tests cover create/reload/backlinks/removal, lost-response idempotency and body-draft preservation, explicit re-add after a removed retry, 320 px reflow/axe checks, and retaining a later-page target selection when note choices refresh. See [ADR 0006](../decisions/0006-note-connections.md) for direction, retention and future deletion integration constraints.
