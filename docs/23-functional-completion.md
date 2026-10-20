# Functional application delivery

Current access update: the built deployment requires password sign-in, invitation-based accounts and a personal Groq key in Settings. The original synthetic local-login/shared-key instructions below apply only to historical/development fixtures; see [current setup and isolation](24-password-access.md).

The user accepted the deployed Groq profile as an experimental development baseline and requested completion of the remaining functional requirements without further model benchmarking. Export, workspace/account erasure and accurate settings/usage are now implemented together. This is a working local application, not a private-beta/security/answer-quality acceptance claim.

| Requirement | Functional behavior |
| --- | --- |
| FN-01 · Private workspace | Local sign-in and provider-neutral OIDC, server membership/ownership checks, revoked sessions and erased-account denial |
| FN-02 · Capture | Durable bounded text/Markdown/PDF imports, progress, cancellation and retry |
| FN-03 · Reader | Immutable reader generations, original downloads and revision history |
| FN-04 · Notes | Markdown CRUD, server-confirmed saves and revision conflict protection |
| FN-05 · Organization | Collections, tags, assignments and filters |
| FN-06 · Keyword search | Authorized search and exact evidence navigation |
| FN-07 · Meaning search | Local semantic/hybrid ranking, indexing status and labeled keyword fallback |
| FN-08 · Annotation | Pinned source quotations, separate commentary and note attachments |
| FN-09 · Answers | Experimental Groq, optional local models, source/workspace scope, consent, usage, citations, saved runs, cancellation and repair/recovery |
| FN-10 · Connections | Authored note/source connections and backlinks |
| FN-11 · Export | Durable private ZIP archives, full source/note histories, manifest hashes, authorized download, expiry and revocation |
| FN-12 · Deletion | Individual deletion plus whole workspace erasure and account closure, immediate access removal and durable cleanup |
| FN-13 · Usage/privacy | Actual configured provider, storage/request/token limits and usage, processing disclosures and a workspace generation pause |

FN-09 remains experimental: failed quality measurements are retained and no failed candidate has been promoted. The acceptance criteria for broad unsupported questions and source comparisons have not been certified. The other workflows are implemented and tested locally within their documented limits. Hosted identity, real private-data policy, independent/broader evaluation and production operations remain release gates.

## Settings and usage

Open `/settings`. Data comes from the authenticated server, rather than static claims that external AI is off. It displays original storage (including retained revisions and pending cleanup), note/source counts, upload/concurrent-import limits, local embedding configuration, actual answer backend/model, and UTC daily requests plus consumed/reserved tokens or test bytes. Missing provider configuration has an explicit unavailable state. Keys, secret paths, database credentials and private note/source bodies are not returned by this endpoint.

The owner can pause answer generation. The transaction cancels queued/running answer runs using existing accounting/publication fences and rejects new runs, including explicit recoveries. Turning it back on does not start work automatically; each new run still requires consent. Already transmitted work may incur provider usage or retention. Reading, editing, existing answer inspection and local meaning search remain available. Provider/backend selection remains operator-controlled; Gemini is evaluation-only.

## Portable exports

The owner explicitly requests an export with a client-generated idempotency key. Repeating an uncertain request returns the same job; no duplicate archive is charged against the three-active-archives limit. The shared worker builds the archive privately using a consistent PostgreSQL snapshot and bounded local file reads. Ownership is held through durable file publication. A crash rolls back to queued; retry replaces that job's assigned private object instead of publishing a second result.

The ZIP contains:

- `manifest.json`, schema `fieldnotes.export.v1`, with the workspace ID, capture time and path/byte count/SHA-256 for every payload file. The authenticated job response supplies the entire ZIP's SHA-256.
- `workspace.json`, schema `fieldnotes.workspace.v1`, with live notes and their immutable authored revision history; live sources, every retained original revision and published reader generation; exact passage metadata, active annotations, labels/assignments and authored connections; and the requesting actor's completed/insufficient-evidence AI answers, explicitly labeled generated and not support-certified.
- `notes/*.md`, exact revision bodies, mapped by title/note/revision in `workspace.json`.
- `originals/*`, exact integrity-checked original bytes with fixed safe filenames, mapped to original filename/media type/source/revision in `workspace.json`.
- `README.txt`, format and privacy guidance.

Immutable revision/generation IDs and quotation offsets stay intact. Authored notes, quotations/commentary and generated outputs remain separate. No credentials, sessions, idempotency payloads, queues, lexical vectors or embeddings are exported. Vectors can be regenerated. Archive import and one-click database restore are not part of FN-11; portable files are open and independently inspectable.

Archives expire after 24 hours. Downloads use an authenticated same-origin proxy, enforce current owner/membership and a sign-in within the last 15 minutes, and verify ZIP length/hash before returning an attachment with `private, no-store`. No public/signed bearer URL is issued. Users can revoke access immediately. Source/note deletion, annotation changes/removal, removed labels/connections and membership revocation invalidate affected workspace archives conservatively. Background cleanup removes revoked/expired/failed objects even without an active member. A deletion ordered after a download's authorization cannot retract bytes already delivered.

Limits: three unexpired queued/ready exports per workspace, 256 MiB total uncompressed payload and ZIP bound, 100,000 records per exported table, bounded streaming reads and a 90-second archive-build guard. Oversized or missing/corrupt original files fail with a content-free error; incomplete archives are never offered as successful exports. Export building temporarily serializes workspace lifecycle mutations. These limits and local memory/disk behavior need representative-scale release validation.

## Workspace erasure and account closure

Only the owner can erase a workspace, with a recent sign-in and an exact typed workspace name. The visibility transaction delegates each note/source to the existing deletion services, clears label names/search snapshots/workspace name, cancels jobs, invalidates exports and revokes every membership. All content routes then deny access. The shared worker removes revision bodies, reader generations, chunks/vectors and original/archive artifacts. The receipt says complete only after these cleanup tasks and private-object removal finish. Repeated requests return the same content-free receipt.

Account closure additionally requires typing `DELETE MY ACCOUNT`. It erases all owned workspaces, revokes other workspace memberships, clears the display name, terminates other application sessions and prevents future sign-in/provisioning/restoration. Data owned by other workspaces is not destroyed. The current already-authenticated session remains until logout/expiry solely to access still-authorized resources and content-free erasure receipts at `/settings`; it grants no erased workspace access. Signing out after closure ends receipt access; operators can still observe cleanup in the database.

Minimal user identity references (issuer/subject/user ID), content-free resource/request IDs, hashes/accounting and erasure tombstones remain to deny replay and preserve referential integrity. These are not a claim of zero retained personal identifiers or physical disk erasure. Removed sources/notes cannot be restored by late saves, old worker leases or membership restoration. This does not close an external identity-provider account, delete server/operator provider keys, remove downloaded copies, retract provider-held requests or edit historical backups. Real backup retention and tombstone replay during restore remain release work. The local development build explicitly discloses that no verified backup/retention policy is configured.

## API and operation

All mutations require the existing exact-Origin and server session boundary. Foreign IDs return 404. Owner-only actions additionally enforce workspace ownership. `GET /account/erasure` requires a current session and reveals only that actor's content-free receipts. Destructive requests are durable; frontend progress can be reloaded and lost responses can be retried safely.

| Route under `/api/v1` | Behavior |
| --- | --- |
| `GET /workspaces/{id}/settings` | Authorized current configuration/usage |
| `PATCH /workspaces/{id}/settings` | Owner `{ai_enabled:boolean}`; commit pause/resume preference |
| `POST /workspaces/{id}/exports` | 202 with `{consent:true}` and `Idempotency-Key` |
| `GET /workspaces/{id}/exports` | Requesting actor's twenty recent jobs |
| `GET /workspaces/{id}/exports/{job}` | Current authorized status/expiry/hash |
| `DELETE /workspaces/{id}/exports/{job}` | Immediate revocation; deferred private-object cleanup |
| `GET /workspaces/{id}/exports/{job}/download` | Reauthorize and return ready ZIP; 410 unavailable, 401 recent sign-in required |
| `POST /workspaces/{id}/erase` | 202 with `{confirmation:"exact workspace name"}` |
| `POST /account/erase` | 202 with `{confirmation:"DELETE MY ACCOUNT"}` |
| `GET /account/erasure` | Account/workspace pending/complete receipts |

Migration `0017` is additive, preserves existing content and makes old sessions conservatively require recent sign-in. Apply `make migrate` for development, or `make local-deploy-setup` for the separate built local database, then restart API/worker. The existing worker now also processes exports and whole-workspace/account completion; ordinary `make dev` starts it. The built app remains at `http://localhost:5183/settings` with Groq when started through `make local-deploy-groq`.

Verification includes actual non-owner-role PostgreSQL and private storage, source replacement plus old quotation/revision integrity in ZIPs, access/expiry/quota checks, deletion during build, crash after fsync/retry, workspace/account cleanup and replay denial, generation pause, browser downloads/revocation/reload, lost-response idempotency, destructive confirmations, mobile reflow and automated accessibility. No live model benchmark or private content transfer is required for this delivery.
