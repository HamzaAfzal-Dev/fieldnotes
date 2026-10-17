# Foundation build status — 2026-10-18

## Delivered slice

M0 bootstrap and completed M1 implementation/local acceptance: note save/conflict, organization, connections, deletion, and provider-neutral identity, plus completed M2 local capture-to-evidence workflows and an M3 local semantic/hybrid search delivery. This is a runnable local application, not an MVP completion claim.

| Area | Implemented behavior | Remaining gate |
| --- | --- | --- |
| Stack/tooling | SvelteKit 3 + TypeScript, FastAPI, shared worker project, PostgreSQL/pgvector, Bun/uv locks, formatting/lint/types, Make commands, CI definition | Run CI on a connected repository |
| Identity | Shared sessions, DB expiry/revocation, validated OIDC/PKCE, one-use server state, operator provisioning/revocation, bounded login admission | Live hosted vendor registration, provider MFA/recovery, final-origin integration, ingress and client-aware rate limiting |
| Workspace | Explicit membership checks inside scoped domain transactions, composite revision references, non-owner app role | Expand denial matrix as each resource family is implemented; no RLS claim |
| Notes | Create/list/read/update/delete, immutable authored revisions, SHA-256 body hashes, title snapshots, ETag/If-Match, create idempotency, durable deletion status | Portable export in later slices |
| Organization | Workspace-scoped collections/tags, normalized uniqueness, revision-protected rename/removal and note/source assignment, composite membership FKs, server-filtered library/source lists and keyword search | Hosted acceptance and export |
| Connections | Authored note/source directed relationships, optional explanations, incoming/outgoing lists, title-only candidates, scoped cursors, duplicate/retry guards and removal tombstones | Hosted acceptance; no generated suggestions or semantic support claims |
| Library/editor | Responsive library, loaded-title filter, sorting, paging, Markdown textarea/preview, 750 ms autosave, server-confirmed status, offline retry, conflict comparison/copy/reload, navigation guard | Full screen-reader review, dark theme, opted-in local recovery if desired |
| Providers | Deterministic test fakes plus opt-in local FastEmbed/BGE-small 384-dimensional embeddings; external AI off | Hosted provider choices and generation budgets in M4 |
| Storage | Bounded text/Markdown/PDF admission, create-only private originals, durable file/directory writes, integrity-checked original download, source cleanup and orphan grace/sweep | Hosted private object storage/region, account erasure and backup/restore retention |
| Spikes | Two-page synthetic text PDF extraction with code-point page ranges; actual pgvector distance query with workspace filter; browser two-tab conflict test | PDF paragraph/table/layout quality on a representative corpus and hosted execution validation |
| Worker | Shared note cleanup and leased source ingest/erasure, expiry/renewal/retry/cancel, current-revision/lease-fenced atomic reader publication, periodic orphan sweep, atomic source/note index reconciliation and expired search snapshot cleanup | Representative model migration/capacity acceptance |
| Sources/reader | Separate imported-source list/capture, isolated PDF extraction, honest diagnostics, immutable normalized text/page maps, generation-pinned code-point segments, safe escaped reader, original history/downloads, replacement/reprocessing and deletion status | Hosted acceptance and portable export |
| Search/evidence | PostgreSQL keyword search over active sources/current authored notes, scoped type/label/source filters, stable bounded cursor pages, exact immutable passage views, local semantic/hybrid modes, keyword fallback and old-version labels | Generated citations and representative quality evaluation |
| Delivery | Loopback local app and isolated PostgreSQL test database | Hosting, region, backup/restore, monitoring, retention and private-beta security gates |

## Check coverage

The PostgreSQL integration suite uses the non-owner application role for normal queries and a separate owner only for synthetic setup/cleanup. It exercises workspace read/list/create/write denial; untrusted forwarded identity; committed revision/history behavior; simultaneous conflicting saves; immutable revision DB permissions; composite foreign keys; missing/stale preconditions; idempotent create/replay mismatch; revoked/expired sessions and membership; replay after logout; origin rejection; request bounds; unknown writable-field rejection; and no-store responses. Synthetic PDF and vector spikes run without paid services.

Browser tests run against dedicated local servers and the test database, covering create/save/reload, Markdown sanitization, title filtering, two-tab conflict preservation/comparison, offline retry, mobile reflow, navigation and sign out. Screenshots and traces are not uploaded by CI. All test content is synthetic.

## Implementation notes

The initial migration is a frozen schema snapshot. Follow-on migrations must not import evolving application metadata. Alembic owns version history; no startup create-all behavior runs. The local test database setup is idempotent and never resets the development database. Before each browser run, a narrowly scoped helper clears only the fixed synthetic browser-workspace content and sessions in `fieldnotes_test`, then reseeds it. This keeps repeated local runs independent of old test notes and pagination limits.

Note create retries serialize per actor/workspace. Membership rows also serialize the initial small application's note operations, keeping revocation and note commits ordered; revisit lock granularity if measured contention warrants it. Revision uniqueness and pointer foreign keys still protect persistence boundaries.

Browser validation complements server checks; it does not authorize writes. Markdown is escaped/sanitized for preview, raw HTML and arbitrary embedded resources are removed, and quotations/generated writing are not invented. Library title filtering operates only on loaded notes and is labeled accordingly; keyword search now has its own server-backed screen; FN-06 product acceptance is still broader than this local slice.

No FN-01 through FN-13 requirement is marked complete solely from this slice. Full hosted account security, representative PDF extraction quality, generated citations/answers, representative semantic/hybrid quality, export archives, account deletion and restore gates remain outstanding. Initial text-source integrity and deletion are now tested, without claiming those complete product requirements. Citation/deletion-race tests are required when those domains exist, rather than represented by mocks now.

## Verification recorded for this slice

- `make check`: formatting, Ruff, Svelte/TypeScript, mypy, 175 PostgreSQL/provider/spike/configuration/evaluation tests plus the fifty-case starter and seventy-case stress retrieval gates, portable documentation/fixtures, Alembic schema drift check, and production build pass.
- M2 local acceptance (`make e2e`): 39 Chromium workflows pass, including automated axe scans of the library and editor, 320 px reflow, mobile drawer focus trap/restore, offline recovery, and two-tab revision conflicts, organization lifecycle/filtering, stale organization drafts, offline assignment retry, and accessible organization forms. Automated accessibility scans are not a full screen-reader or WCAG conformance assessment.
- `make worker-check`: database connectivity passes. Note cleanup and leased source ingest/erasure execute through the shared worker and are covered by integration/browser tests.
- Built Node server smoke test: HTTP 200, expected nonce-based CSP, and no browser runtime errors. A production reverse proxy and hosted identity remain unverified.
- Resolved database runtime: PostgreSQL 17.10 with pgvector 0.8.2. Local checks ran on Node 26.12.0 and Python 3.13.16. CI is configured for Node 24, but has not run on a remote repository.
- Authlib/Starlette emit deprecation notices about their httpx compatibility path; functionality passes. Review the httpx2 migration before hosted identity validation.

## Organization slice

Collections and tags are now usable from management through note assignment and server-filtered library views. Names are Unicode-normalized for workspace uniqueness. Label removal atomically detaches assignments and changes affected notes’ metadata revisions; it never deletes note bodies/history. Content and metadata saves use separate preconditions. Tests exercise two-tenant denial on each organization endpoint, direct composite-FK rejection, assignment rollback, simultaneous stale assignments, and removal during assignment with no restored association.

See [ADR 0005](../decisions/0005-note-organization.md) for exact bounds, filter semantics, and concurrency choices. Source organization extends FN-05 below. M1 local acceptance is complete under the user’s provider-neutral choice; live hosted identity/deployment validation remains a launch gate.

## Note connection slice

Manual note connections now cover create, follow, incoming backlinks, and removal from either endpoint. The UI labels origin and direction, and uses plain text for authored explanations. Relation choices come from the authorized server catalog. A connection does not mutate either note’s content or metadata revision. Its link targets the current note identity; it is not an immutable evidence citation or proof of semantic support. Source links are extended by ADR 0013 below.

`0003` adds only connection/creation-ledger tables and indexes. Composite references and checks enforce same-workspace endpoints, no self-links, supported relations and authored origin. Default tests include every connection route’s tenant-denial boundary, raw FK/check rejection, duplicate concurrent creates, scoped cursor paging and a remove-versus-create-retry race. Removal hides the connection and clears its explanation in one transaction; a saved creation key cannot restore it. The browser offers a separate explicit new-action path after a removed retry.

The editor is keyed by note ID so following a connection loads the correct note, organization, and links. Unsaved connection drafts share the existing navigation guard, and failed/lost-response saves preserve the draft independently of authored text. Browser tests cover create/reload/backlinks/removal, lost-response idempotency and body-draft preservation, explicit re-add after a removed retry, 320 px reflow/axe checks, and retaining a later-page target selection when note choices refresh. See [ADR 0006](../decisions/0006-note-connections.md) for direction, retention and future deletion integration constraints.


## Note deletion slice

The editor now confirms permanent deletion, pauses autosave while confirming, preserves drafts after offline/lost responses, and refuses stale deletion against a newer revision. Acceptance clears local editor text and opens a reloadable progress page. The server atomically hides a note, removes assignments and incident relationship text, and records cleanup. Every note read/list/organization/connection boundary excludes tombstones. Original create keys retain replay protection. The worker removes revision history and completes the request in one transaction while ordinary live-history UPDATE/DELETE privileges remain revoked.

Six PostgreSQL tests cover visibility, retry/replay, authorization/revocation, revision preconditions, late saves/assignments/connections, transaction rollback, concurrent workers, and raw database guards. Four Chromium tests cover modal keyboard focus/cancellation, 320 px layout and axe, pending/reload/complete status, offline failure, lost responses and stale-revision comparison. `make dev` starts the cleanup worker; separate API/web processes also need `make worker`. Source original/reader cleanup was added in the M2 slice below. Export/derived-answer cleanup, physical disk erasure, backup/WAL retention, and restore-ledger replay remain unimplemented. See [ADR 0007](../decisions/0007-note-deletion.md).


## M1 identity completion

OIDC now exercises discovery, token exchange and RSA/JWKS claim validation through the actual Authlib client. An exact-Origin sign-in POST starts a ten-minute one-use PostgreSQL transaction; the signed browser cookie contains only a marker. Callback checks browser binding before consuming state, rejects malformed/expired/replayed identities and unknown/revoked accounts, and rotates sessions. Operator commands atomically provision owners and revoke/restore membership with session invalidation. The UI gives fixed, accessible sign-in denial/unavailability messages and avoids rendering an editor for an account without an active workspace.

Thirty-one additional backend cases cover token/signature/issuer/audience/nonce/time validation, expired and cross-browser state, cancellation, cross-process state use, concurrent admission and provisioning, cookie security/rotation/logout, revocation and safe configuration failures. Three additional browser workflows complete sign-in through the synthetic issuer, persist a private note, deny another workspace, reject unprovisioned identities, and exercise CLI revocation/restoration with a fresh login. The original 17 note/organization/connection/deletion workflows still pass. The user explicitly kept the hosted vendor open; no real provider account, MFA/recovery policy, hosted ingress or deployment was changed or verified. See [M1 acceptance](17-m1-acceptance.md) and [ADR 0008](../decisions/0008-provider-neutral-identity.md).

## First M2 slice: UTF-8 sources and reader

`/sources` now captures `.txt`/`.md` files through bounded server admission, a private immutable original and a transactional durable job. Accepted uploads can be retried safely after a lost response. The source reader reports queued/processing/retry/failure/cancel states, supports explicit cancellation/retry, renders escaped canonical text, pages by generation-pinned Unicode code points and downloads the byte-identical original as an attachment. Originals are distinct from authored notes; no Markdown execution, AI or external fetch occurs. Search readiness is now extended by the third M2 slice below.

The shared worker uses fresh 30-second leases, rechecks active membership/current revision at publication, renews ownership and publishes the immutable generation/pointer/job completion atomically. Three-attempt automatic ingestion retry is separate from indefinitely retried accepted erasure. Source deletion removes visibility immediately and fences late work; file deletion precedes narrowly privileged database cleanup. A 24-hour orphan grace and workspace lock shared with admission prevent attached originals being swept. Migration `0006` freezes these tables, grants, constraints and guards.

Twenty-one new backend tests cover admission/content/size/quota, each route's authorization, cross-generation denial, lease expiry/reclaim/renewal, simultaneous claims, cancellation/retry, rollback, integrity failures, immutable permissions/FKs, membership revocation, deletion during processing and orphan recovery. Four new browser workflows cover capture/reader/original download, lost-response idempotency, cancellation/retry, segment pagination, escaped script text, unsupported-file recovery, unsent selection protection, 320 px reflow, axe scans, deletion focus/restore and durable cleanup. Screenshots use synthetic material and remain ignored local artifacts.

Restricted PDF extraction and useful corrupt/encrypted/scanned states are now implemented below. The sixth slice below extends the initial one-original/one-ingest-job shape to retained revisions and separate extraction runs. API and worker must share the same private blob root. No hosted storage vendor or retention policy has been selected. See [ADR 0009](../decisions/0009-text-capture-and-reader.md).

## Second M2 slice: restricted PDF extraction and page reading

PDF admission now checks the file header and records the original/job without parsing in the API. The shared worker streams one original into a separate read-only, non-root container with no network, application mounts or secrets. Memory/CPU/process/temp/output/deadline limits are enforced and tested against real containers. Runtime/image absence fails safely with durable retry state. Heartbeats stop cancelled/revoked/deleted work, and the normal publication fence stays authoritative. Separate create/start handling and a database-scoped lease reaper cover never-started orphan containers after worker failure.

The reader navigates immutable one-based original pages with exact post-normalization code-point ranges, warns about layout/reading-order/table limitations, and identifies empty or unmapped text. Encrypted, scanned/effectively empty, corrupt and oversized documents have actionable durable failures without partial publication. Existing attachment download and source cleanup cover PDF originals and page metadata. There is no inline active PDF view or OCR.

Thirteen additional backend tests cover the container boundary, real resource/time limits, synthetic multicolumn/table/code/ligature/footer content, Unicode offsets, failures, running deletion and orphan recovery. Two browser workflows add page controls, blank-page notices, pinned generations, escaped scripts, mobile axe/reflow, PDF erasure and persistent encrypted/scanned/corrupt states. The original 86 backend and 24 browser workflows remain in the suite. See [ADR 0010](../decisions/0010-restricted-pdf-reader.md) for exact budgets, compatibility and limits.

Replacement/reprocessing is implemented in the sixth slice below. Synthetic extraction checks do not establish representative scientific-layout quality. Hosted storage, execution host, region and retention remain open before private data.

## Third M2 slice: lexical search and immutable passages

T08 is implemented locally. The shared worker reconciles current readable source generations and authored note revisions into deterministic versioned exact chunks, PostgreSQL vectors/GIN indexes and atomic readiness manifests. Autosave and reader publication stay independent; failed index work remains pending. Every worker publication rechecks author access, selected revision and deletion. The application role cannot mutate published chunks; cleanup cascades erase them with their generations/revisions.

`/search` provides keyword matching, explicit type and note collection/tag filters, exact escaped previews, loading/empty/error states, pending-index counts and stable scoped pages. Search uses current evidence only; `/evidence/source|note/{id}` shows immutable text, hash/ranges, original PDF page and revision/generation provenance, labels earlier versions, and links to a pinned source reader or the current authored note editor. A provenance hash does not prove semantic claim support. Draft queries stay in memory and clear on reload/sign out. Snapshots expire after ten minutes and retain only bounded IDs/types/fingerprints, never snippets or query text; worker cleanup may lag when stopped.

Thirteen new backend tests cover exact Unicode/page provenance, phrase/title/body/operator matching, empty notes, filters, cross-workspace denial, revocation, concurrent indexers, rollback/failure independence, delete versus publication, derived erasure, current-version rechecks and cursor scope/stability/expiry/caps. Three browser workflows cover exact escaped evidence, old revision labels, source generation links, filters/pagination, offline recovery, sign-out clearing, axe and 320 px reflow. A fresh temporary database migrated from zero through `0008` and passed schema drift checks, then was removed. See [ADR 0011](../decisions/0011-lexical-search-and-evidence.md) for query language, chunking and bounded-result limitations.

Source annotations are added below. Replacement/reprocessing is implemented in the sixth slice below. Local semantic/hybrid retrieval is implemented below; representative quality remains M3.

## Fourth M2 slice: source annotations and note evidence

Exact quotations can now be selected or entered from a readable source or imported-source evidence view, disambiguated by occurrence, saved with commentary and optionally attached to a note. Server-derived context, original PDF page, quote hash and immutable generation/ranges preserve provenance independently of search indexing. Native reader links highlight the exact pinned quote. Commentary and note attachment have their own revision preconditions; note body/history stays untouched. A separate evidence section in the note editor shows quotation and commentary with their origins labeled.

Idempotency and explicit retry/discard protect lost-response creates; commentary conflicts preserve local drafts. Source deletion clears quote/context/commentary in the visibility transaction and leaves only unavailable markers in note evidence. Note deletion detaches references while preserving source annotations. Removed content cannot return through old creation keys. Ten new PostgreSQL tests cover these contracts, Unicode/page/range identity, raw FK/anchor guards, scoped pagination/candidate privacy, rollback, authorization/revocation and deletion/edit races. Three browser workflows cover keyboard/selection entry, Unicode occurrence selection, note integration, highlighted pinned reading, lost-response recovery, stale commentary, deletion redaction, axe and 320 px reflow. Fresh migration and drift checks cover `0009`. See [ADR 0012](../decisions/0012-source-annotations-and-note-evidence.md).

T09’s local annotation and note-reference behavior is implemented. The sixth slice below completes local replacement/reprocessing acceptance. Semantic retrieval and generated claims/citations remain later milestones.

## Fifth M2 slice: source organization and connections

Source readers now share revision-protected collection/tag assignment with notes. The source directory and keyword search apply server-side label intersections, with filter-bound cursors and live membership checks on search pages. Removing labels changes affected metadata revisions without changing body/original/generation/annotation evidence. Source deletion clears assignments in its visibility transaction.

A separate Source connections panel adds authored source→source, source→note and note→source relationships while retaining M1 note-only connection compatibility. Explicit typed FKs/checks, duplicate guards, scoped title-only candidates, idempotency and removal tombstones preserve access/retry semantics. Deleting either endpoint hides links and clears relationship explanations immediately. Links follow current identities and carry no semantic-support or citation claim.

Nine additional PostgreSQL tests cover scope/Origin/revocation, metadata conflicts, assignment rollback, label removal and deletion races, source and search filters, cursor rechecks, typed FK/check/tombstone boundaries, concurrent duplicate creation, title-only candidates and scoped source/link pagination. Three browser workflows cover source assignment/list/search, stale selections, source/note backlinks/navigation, source→source lost-response retry, escaped text, axe and 320 px reflow. Fresh migration/drift checks cover `0010`. See [ADR 0013](../decisions/0013-source-organization-and-connections.md).

The sixth slice below adds source replacement/reprocessing with immutable old evidence and correctly pinned original downloads.

## Sixth M2 slice: source replacement and reprocessing

Source identity, labels, authored links and note-attached quotations survive original replacement and repeat extraction. New jobs have distinct identities and stale worker/cancel fences. Current source revision and active reader are separate: old reader/search remains usable until complete replacement reader/index publication; failure preserves prior capabilities. Reader/history links download the original pinned to each revision, including earlier PDF pages after a text replacement. Deletion removes all retained originals, generations and indexes through resumable cleanup.

Twelve added PostgreSQL tests and four browser workflows exercise evidence/original continuity, atomic search switch, repeat extraction/replay, stale publication, conflict/draft recovery, revision/PDF provenance, pagination, quota/rollback, all-original cleanup and authorization/deletion races. M2 implementation and local acceptance are complete for the bounded synthetic scope; see [M2 acceptance](18-m2-acceptance.md) and [ADR 0014](../decisions/0014-source-replacement-and-reprocessing.md). M3 begins with versioned embedding profiles and retrieval evaluation; no external provider is selected.

## First M3 slice: measured keyword retrieval baseline

`make eval-retrieval` creates and migrates only a generated disposable local database, seeds five synthetic source documents and two authored notes, and runs fifty frozen questions through the production chunker, candidate branches and authenticated search/evidence APIs under the non-owner role. It audits candidate and final scope, checks exact canonical provenance, and gates per-case recall/MRR against the committed baseline. Ordinary `make check`/CI now runs the evaluation without model credentials. Reports contain stable fixture handles/ranges and identity digests; timing diagnostics are ignored local artifacts.

Measured keyword gold-span Recall@10 is 0.690 and MRR@20 is 0.679 over 42 answerable questions, with 8 negative questions, zero scope/provenance failures and zero duplicate burden. Stronger exact/identifier scores do not hide paraphrase misses. Seventeen added tests cover scorer/gate arithmetic, fixture validation, isolated database access/cleanup, candidate leakage and self-consistent-hash text corruption. Application UI and retrieval ranking are unchanged; the 39-workflow browser evidence above is from M2 acceptance. See [ADR 0015](../decisions/0015-retrieval-evaluation-baseline.md) and [the evaluation guide](../evals/README.md).

M3 remains in progress. The local embedding model, profiles, batches and vector/hybrid ranking are implemented below; representative-corpus quality, staged profile migration and hosted capacity remain. No hosted model/region/retention configuration is selected.

## M3 local semantic/hybrid search

[ADR 0016](../decisions/0016-local-hybrid-search.md) delivers optional pinned FastEmbed/BGE-small inference, pgvector-python storage, profile-isolated resumable batches, complete-generation vector eligibility, exact scope-aware cosine retrieval, RRF hybrid ranking, search-mode controls, honest keyword fallback and pending/failed-index messages. Completed vectors and evidence remain immutable; all-profile cleanup cascades on deletion. `make semantic-setup` and `make dev-semantic` run this locally without a paid provider; ordinary startup/CI requires no model.

Real-model measurements on the fifty frozen synthetic questions gave hybrid MRR@20 0.937 versus keyword 0.679, with zero scope/provenance failures. The tiny seven-document corpus saturates recall and both vector modes return candidates on every negative case; this is not semantic support, abstention, representative quality or production performance acceptance. See [the results](../evals/README.md). The legacy source-summary semantic-ready flag remains reserved/false; authoritative profile readiness and unfinished work are reported by search.

Validation for this delivery: `make check` passed with 171 tests, the unchanged fifty-case keyword regression gate, formatting/lint/types, Alembic drift check and production build. All 39 existing Chromium workflows passed in the full run; the added meaning-mode/fallback workflow passed on a targeted rerun after correcting its select locator. Live local-model search was also checked at desktop and 320 px widths with no horizontal overflow. Eleven new PostgreSQL/provider tests and separate real semantic/hybrid evaluation runs cover the new behavior. This does not replace full screen-reader or hosted acceptance.

## M3 larger-library retrieval and profile contracts

Vector candidates now apply the three-per-document limit before the global pool limit, so one long document cannot consume every candidate slot. Semantic/hybrid search reports branch truncation accurately and retains that notice across pages. Ranking version changes invalidate older non-keyword cursors without changing keyword behavior or requiring re-embedding.

The larger deterministic synthetic suite preserves the original fifty questions and adds distractors/deep evidence: 95 documents, 116 chunks and seventy questions across two workspaces. Keyword Recall@10 is 0.583; local hybrid Recall@10 is 0.942 with zero scope/provenance violations. Incomplete coverage and all ten negative questions returning model candidates remain recorded; no answer support or representative quality claim follows. The keyword stress regression is now part of `make check`; local real-model runs remain opt-in.

Staged profile tests cover both source and note evidence: keep the old complete profile serving during the second build, refuse partial semantic generations, switch to the completed space, preserve old cursor identity, roll back without rebuilding, and erase vectors from all profiles on deletion. Deliberately incompatible deterministic spaces prove this contract; a second real-model/hosted migration and production capacity remain unvalidated. See [the evaluation guide](../evals/README.md).

Validation for this follow-on delivery: `make check` passed with 175 tests, both keyword regression gates, formatting/lint/types, schema drift and production build. The four focused search Chromium workflows passed, including desktop/mobile accessibility, evidence provenance, pagination, offline handling and semantic fallback. The final profile/evaluation tests also passed in a 32-test focused run. Real semantic/hybrid stress evaluations passed scope/provenance checks; all disposable evaluation databases were removed. The local API was restarted and verified to serve the v2 retriever. No deployment or hosted account changes were made.
