# API and application contracts

## Scope

These are framework-neutral, proposed HTTP contracts for A/B/C. D may use form actions for parts of the UI while preserving domain behavior; E uses equivalent bounded IPC commands. Select an implementation approach in ADR 0001. This is a design contract, not a claim that these endpoints exist.

Use `/api/v1` as the base. Resolve authentication through the chosen maintained session solution; its login/logout/recovery endpoints are not reimplemented here. Browser API requests are same-origin with secure session cookies. Protect state-changing cookie-authenticated requests with the selected framework's CSRF/origin mechanism. Reject an untrusted cross-origin request even if CORS is configured incorrectly elsewhere.

Every route containing `{workspace_id}` authorizes active membership and every referenced entity. Unknown and inaccessible entity IDs return the same outward `404` shape when distinguishing them would leak existence.

## Common rules

- JSON is UTF-8; use opaque string IDs and UTC ISO-8601 timestamps.
- Validate content type, shape, bounds, enum values, and relationships. Reject unknown writable fields to prevent mass assignment.
- Cursor list endpoints return `items`, `next_cursor` nullable, and `has_more`. Default 20, cap 50. Bind opaque cursors to workspace/filter/sort; reject tampering or stale incompatible scope.
- Use `ETag`/`If-Match` for note and annotation mutation. Missing required precondition returns `428`; mismatch returns `412`. The error response preserves enough revision metadata to recover without overwriting local text.
- Accept `Idempotency-Key` for create/import/answer/export operations. Scope by actor, workspace, operation, and canonical payload hash. Same key/different payload returns `409`; same payload returns the original resource/run. Proposed dedup retention is 24 hours; record the actual policy.
- Rate limits return `429` with `Retry-After` when known. Requests that exceed file limits return `413`. Do not use generic `500` for a valid request that fails a documented product limit.
- Set private/no-store caching where appropriate. Never expose internal blob paths, SQL, private stack traces, provider keys, or other-workspace counts.

## Endpoint inventory

Let `W = /api/v1/workspaces/{workspace_id}`.

| Method/path                               | Success    | Main semantics                                                                                                     |
| ----------------------------------------- | ---------- | ------------------------------------------------------------------------------------------------------------------ |
| `GET /api/v1/me`                          | 200        | Current user and accessible workspace summaries                                                                    |
| `GET W/sources`                           | 200        | Cursor list; collection/tag/type/status filters                                                                    |
| `POST W/imports`                          | 202        | Bounded multipart file or structured text input; source/job committed together                                     |
| `GET W/sources/{id}`                      | 200        | Metadata, lifecycle, current revision, active generation, search capabilities                                      |
| `GET W/sources/{id}/text?generation_id=…` | 200        | Authorized canonical extracted text and locator metadata; bounded pages/ranges                                     |
| `GET W/sources/{id}/download`             | 200 or 303 | Authorized original download, attachment policy; short-lived storage URL if redirecting                            |
| `PATCH W/sources/{id}`                    | 200        | Edit title/metadata with metadata-revision If-Match; no original-content replacement                               |
| `POST W/sources/{id}/revisions`           | 202        | Bounded new file/text revision with current-content revision precondition; keep old active index until publication |
| `POST W/sources/{id}/reprocess`           | 202        | Rebuild selected current revision with explicit pipeline/profile                                                   |
| `POST W/sources/{id}/retry`               | 202        | Resume retryable failed work; no duplicate equivalent live job                                                     |
| `DELETE W/sources/{id}`                   | 202        | Tombstone immediately and enqueue cleanup; return deletion ID                                                      |
| `GET W/jobs/{id}`                         | 200        | Safe stage/status/retry metadata only                                                                              |
| `POST W/jobs/{id}/cancel`                 | 202        | Idempotent cancellation request; cannot undo a completed commit                                                    |
| `GET/POST W/notes`                        | 200/201    | List/create notes                                                                                                  |
| `GET/PUT W/notes/{id}`                    | 200        | Read/save; PUT requires matching revision                                                                          |
| `DELETE W/notes/{id}`                     | 202        | Same lifecycle guarantees as source deletion                                                                       |
| `POST W/annotations`                      | 201        | Validate exact quotation/range/generation ownership                                                                |
| `PUT/DELETE W/annotations/{id}`           | 200/204    | Revision-preconditioned edit/delete                                                                                |
| `GET/POST W/collections`                  | 200/201    | Flat collection operations initially                                                                               |
| `PATCH/DELETE W/collections/{id}`         | 200/204    | Rename/delete organization only                                                                                    |
| `GET/POST W/tags`                         | 200/201    | Scoped tags; normalize/uniqueness enforced                                                                         |
| `PATCH/DELETE W/tags/{id}`                | 200/204    | Rename/remove tag and memberships only                                                                             |
| `PUT W/sources/{id}/organization`         | 200        | Replace validated tag/collection membership; precondition on metadata revision                                     |
| `PUT W/notes/{id}/organization`           | 200        | Equivalent scoped organization update                                                                              |
| `POST W/search`                           | 200        | Query/filter request body, evidence result page                                                                    |
| `POST W/answers`                          | 202        | Resolve scope, reserve usage, create durable answer run                                                            |
| `GET W/answers/{id}`                      | 200        | Safe status or validated answer/citations                                                                          |
| `POST W/answers/{id}/cancel`              | 202        | Cancel generation and prevent later publication                                                                    |
| `GET/POST W/links`                        | 200/201    | List/create explicit typed source/note connections                                                                 |
| `DELETE W/links/{id}`                     | 204        | Remove an explicit connection                                                                                      |
| `GET W/usage`                             | 200        | Budget, active reservations, usage summaries                                                                       |
| `POST W/exports`                          | 202        | Build a versioned portable export                                                                                  |
| `GET W/exports/{id}`                      | 200        | Status, expiry, authorized download route                                                                          |
| `GET W/exports/{id}/download`             | 200 or 303 | Reauthorize at download; prevent revoked exports                                                                   |
| `GET W/deletions/{id}`                    | 200        | Cleanup status and retention explanation                                                                           |

URL import is an optional later body variant and must not be accepted until its security gate is implemented. Note revision history and public sharing endpoints are not required for MVP, even though internal immutable revisions exist.

## Import example

For structured text input:

```http
POST /api/v1/workspaces/ws_demo/imports
Content-Type: application/json
Idempotency-Key: import-demo-001
```

```json
{
  "kind": "markdown",
  "title": "Queue design notes",
  "text": "# Queue design\n\nSynthetic content."
}
```

```json
{
  "source_id": "src_demo",
  "job_id": "job_demo",
  "processing_state": "queued",
  "status_url": "/api/v1/workspaces/ws_demo/jobs/job_demo"
}
```

Source metadata reads expose `metadata_revision` and `current_revision_id` separately. Metadata edits and organization membership replacement use the metadata ETag; uploading a replacement content revision uses the content-revision precondition. A stale replacement returns `412` and does not change the active source.

The `202` response also supplies `Location` for the job. File uploads use multipart with a title and file field, the same response, and server-enforced streaming byte limits.

## Note save and conflicts

```http
PUT /api/v1/workspaces/ws_demo/notes/note_demo
If-Match: "rev_3"
Content-Type: application/json
```

```json
{
  "title": "Retries and idempotency",
  "markdown_body": "My interpretation, with linked evidence."
}
```

A successful response returns the saved body, new immutable `revision_id`, `revision_number`, `updated_at`, and `ETag: "rev_4"`. A `412` response returns the latest revision identity and a recovery link; it does not retry by overwriting. Client drafts remain local until the user resolves the conflict.

## Search example (implemented local modes; details below)

```json
{
  "query": "duplicate delivery after a worker crash",
  "mode": "hybrid",
  "filters": {
    "source_ids": [],
    "collection_ids": [],
    "tag_ids": [],
    "types": ["source", "note"]
  },
  "limit": 20,
  "cursor": null
}
```

Each result includes `evidence_id`, typed target, title, generation/revision identity, excerpt, exact locator, and a reader link. Response metadata includes `effective_mode`, `degraded_reason` nullable, `retriever_version`, and `query_snapshot_id`. Reauthorize results on each page; a snapshot cannot retain access after revocation or deletion. A cursor is valid only for that query snapshot; do not paginate by an unstable score alone.

A no-results response is successful and distinct from a retrieval failure. `degraded_reason=embedding_unavailable` is not the same as an empty semantic result set.

## Answer example

```json
{
  "question": "How should duplicate jobs be handled?",
  "scope": { "source_ids": ["src_demo"], "note_ids": [] }
}
```

The server returns `202` with `answer_run_id`, `status=queued`, and a status URL. Poll with increasing intervals, initially around 1–5 seconds, respecting server hints. Terminal statuses are `complete`, `insufficient_evidence`, `cancelled`, and `failed`; `stale` describes a stored answer whose evidence is no longer current/available under lifecycle rules.

A complete answer contains validated claim/evidence structures, available source locators, limitations, provider/model identity where appropriate, and processing timestamp. It never returns a citation to a source the requester cannot access now. If any contributing evidence was deleted, invalidate the stored answer, clear its prose/claims/excerpts from live storage, and return content-free unavailable markers. An authorized explicit recomputation is a new run; do not leak removed content through retained synthesis.

## Error shape

```json
{
  "type": "about:blank",
  "title": "Revision conflict",
  "status": 412,
  "code": "REVISION_CONFLICT",
  "detail": "This note changed in another session. Your draft has not been overwritten.",
  "request_id": "req_demo",
  "current_revision_id": "rev_4"
}
```

Use `application/problem+json` with a consistent machine `code`. Field errors include validated paths and safe instructions. Do not echo private request bodies into diagnostics. Translate user-facing messages without changing stable machine codes.

## Concurrency and cancellation

Deletion is monotonic and idempotent for an already-authorized known resource. Cleanup can take time, but visibility ends in the initial transaction. A pending cancel is not proof an upstream call stopped; publication checks enforce the cancellation even if billing still occurs.

For completed operations, a cancellation request returns the actual terminal state rather than pretending work was undone. Repeated requests with the same idempotency key must not double-charge application usage or create multiple exports.

## Optional event transport

Polling is the MVP default. If adding SSE later, define durable run IDs, event sequence IDs, reconnect semantics, heartbeat, authenticated reauthorization, terminal events, and provisional-token handling. Do not put session tokens in EventSource query strings. Lost events must not make a job permanently appear running; polling remains a reconciliation path.

## Implemented note organization slice

The current API implements `GET/POST W/collections`, `GET/PATCH/DELETE W/collections/{id}`, the equivalent tag routes, and `GET/PUT W/notes/{id}/organization`. POST/PATCH names use `{ "name": "Reading" }` for either kind; responses contain `id`, `name`, and `revision_id`. Rename and removal require the label's quoted ETag in `If-Match` (428 missing, 412 stale). Lists use signed workspace/kind-bound cursors and pages of 50. Unknown and inaccessible IDs both return 404. Normalized duplicate names return 409 `name_exists`; names are at most 80 characters, with 200 labels of each kind per workspace.

Note reads/lists include `metadata_revision`, `collection_ids`, and `tag_ids`. `GET W/notes/{id}/organization` returns those three fields and its metadata ETag. PUT requires that ETag and replaces both ID arrays together (at most 50 IDs per kind, no duplicates). Every ID must exist in the authorized workspace; an invalid ID rolls back the whole assignment. Body/title PUT continues to require the note content-revision ETag. Organization does not create content revisions. A title change through the existing note PUT also advances metadata_revision; a body-only save does not. Removing a label advances affected notes' metadata revisions and removes only memberships, leaving all note content/history intact.

`GET W/notes?collection_id=…&tag_id=…` filters in PostgreSQL before pagination. Supplying both filters means intersection. Its signed cursor is bound to workspace and both filter values; changing filters with an old cursor returns 400 `invalid_cursor`. The browser loads paginated label choices, exposes clear-filter controls, and carries collection/tag IDs back from the editor. The title filter and sorting still apply only to loaded notes; this is not full-text search. Earlier two-field note cursors are invalidated by this schema change.

These additive routes keep the foundation's implemented error envelope (`{ "error": { "code": "…" } }`); a general move to the proposed problem+json shape remains separate work. Source organization is extended by ADR 0013 below.

## Implemented note connection slice

`POST W/links` accepts `from_note_id`, `to_note_id`, `relation_type` and optional plain-text `explanation` (2,000 Unicode characters maximum). A nonempty `Idempotency-Key` is required; unknown writable fields, including `origin`, are rejected. Both endpoints must be different authorized notes in this workspace. The response includes `id`, endpoint IDs and current titles, `relation_type`, `explanation`, `origin=authored`, and `created_at`. Relation choices and their outgoing/incoming labels come from authenticated `GET W/links/relations`; the frontend does not maintain a competing enum.

`GET W/links?note_id=…` returns both directions. `GET W/links/candidates?note_id=…` returns only IDs and titles of other notes in the authorized workspace. Both use pages of 50, signed cursors bound to purpose/workspace/note, and ID ordering. Candidate bodies are never returned. The browser filters loaded candidate titles locally and exposes load-more/refresh controls. This is not full-text search. Unknown and inaccessible note/link IDs return the same 404 shape.

`DELETE W/links/{id}` returns 204 for an existing authorized link, including an already removed one. It immediately removes visibility from both endpoints and clears the explanation. Content-free reference/lifecycle fields and creation-key payload hashes remain for replay prevention until a later note/workspace cleanup policy removes them. Note bodies and metadata revisions are unchanged. An unknown/inaccessible link returns 404.

All relations are directed, including `related` and `contrasts`; reverse assertions are distinct. A duplicate active ordered pair/relation with the same explanation returns the existing resource. A different explanation returns 409 `connection_exists`; there is no implicit edit. Reusing a creation key with a different payload returns 409 `idempotency_conflict`. Replaying a key for a removed connection returns 410 `connection_removed`; a new explicit create key can add a new connection. Keys are actor/workspace scoped and retained with the connection lifecycle, not expired after the proposed 24-hour dedup window.

These legacy link routes support notes only. Source links are extended below; AI suggestions and generation citations remain unimplemented. Note-content deletion is described below.


## Implemented note deletion slice

`DELETE W/notes/{id}` requires the quoted current content revision in `If-Match` (428 missing, 412 stale). An accepted request returns 202 with `{ "id": "request-id", "note_id": "note-id", "status": "pending", "requested_at": "ISO timestamp", "completed_at": null }`. The visibility tombstone and durable request commit together. The library, filtered lists, note/organization endpoints, connection candidates and backlinks immediately exclude deleted notes. Assignments and incident connections are removed; labels and other notes stay intact.

`GET W/deletions/{id}` returns that shape, with `status=complete` and a completion timestamp after the worker transaction removes all stored revisions. It checks current workspace membership. The response contains no private text. Unknown or inaccessible note/request IDs return 404. Status can remain pending if the worker is stopped or cleanup fails; the browser can leave and revisit the status URL.

Repeating DELETE with the original cutoff revision returns the same deletion ID and its current status. A lost response therefore does not require a new deletion key. Retrying original note creation with its old key returns 404 for its tombstoned note. PUT content/organization, connection writes, and reads against a deleted note also return 404; they cannot restore it. Already-open browser drafts are not remotely erased. See [ADR 0007](../decisions/0007-note-deletion.md) for the database guard, worker authority, retained metadata, and limits around future source artifacts and backups.


## Implemented provider-neutral identity

`GET /api/v1/auth/config` reports local-login/OIDC availability. `POST /api/v1/auth/login` requires exact Origin and returns `{ "authorization_url": "server-generated provider URL" }` (200), which the browser opens with GET. The configured confidential client uses S256 PKCE and a fixed callback. `GET /api/v1/auth/callback` validates browser-bound one-use state and the RS256 ID token, requires a provisioned issuer/subject with active membership, and redirects to `/library`. Callback errors redirect only to whitelisted `auth_error` codes (`failed`, `unavailable`, `not_provisioned`); no provider details, tokens or arbitrary next URLs are reflected. GET login is not supported. Login initiation failures return the ordinary error envelope with 503 `identity_unavailable` or 429 `login_rate_limited`; callback failures use the fixed redirects above. Provider credentials and authentication transaction data stay server-side.

`GET /api/v1/me` returns the authenticated identity and currently active workspace IDs/names. `POST /api/v1/auth/logout` requires exact Origin and revokes the DB session. Local synthetic POST login is unavailable outside local mode. Operator account provisioning/revocation/restoration is a CLI, not an HTTP API. See [identity operations](17-m1-acceptance.md) for exact configuration, retention and compatibility limits. Account recovery is delegated to the selected provider; live vendor integration remains a pre-hosting gate.

## Implemented UTF-8 source capture and reader slice

These routes use the existing `{ "error": { "code": "…" } }` envelope, shared sessions, exact-Origin writes, current workspace membership and no-store responses. `W` remains `/api/v1/workspaces/{workspace_id}`. Unknown and inaccessible source/generation/job IDs return 404.

| Route | Implemented contract |
| --- | --- |
| `GET W/imports/capabilities` | Authorized `formats=[".txt", ".md"]`, `max_upload_bytes`, and an honest limitation description |
| `POST W/imports` | Multipart `file` and optional `title`; no other fields, maximum one of each. Required `Idempotency-Key` (100-character maximum). Returns 202 source summary only after original durability and database acceptance |
| `GET W/sources` | Active source summaries, signed workspace-bound cursor, pages of 50, ID order, `items`/`next_cursor`/`has_more` |
| `GET W/sources/{id}` | Source summary and quoted current-original-revision ETag |
| `GET W/sources/{id}/text` | Optional `generation_id` (defaults to active), `start_char >= 0`, `limit=16000` maximum; canonical text segment pinned to an immutable generation |
| `GET W/sources/{id}/download` | Integrity-checked original bytes, attachment filename, octet-stream, sandbox CSP; never a public object URL |
| `GET W/jobs/{id}` | Scoped job ID/source/kind/status/attempt count/retry time/safe error and timestamps; no leases, object keys or private content |
| `POST W/jobs/{id}/cancel` | Cancels ingestion, invalidates its lease and returns 202 source summary; cleanup cannot be cancelled (409) |
| `POST W/sources/{id}/retry` | Requeues a failed/cancelled ingest after capacity checks, returns 202 source summary; active retry is idempotent; integrity failures require delete/reupload |
| `DELETE W/sources/{id}` | Requires current revision `If-Match` (428 missing, 412 stale), returns 202 durable deletion status |

Source summaries include `id`, `title`, `kind=text|markdown`, `current_revision_id`, nullable `active_generation_id`, `filename`, `byte_count`, `original_sha256`, `captured_at`, `processing_state`, `state_label`, `job_id`, `job_status`, `processing`, `can_retry`, nullable safe `error_code`/`error_message`, and `lexical_ready`/`semantic_ready` flags. State labels and action availability come from the server. Reader availability begins at `readable_pending_index`; `ready` follows atomic keyword indexing. `lexical_ready` checks the active generation manifest; `semantic_ready` checks complete active-reader coverage for the configured profile (see the M3 status contract below). The browser polls only while processing remains active and offers explicit retry after a connection failure.

Reader responses include `generation_id`, `revision_id`, `canonical_sha256`, `normalization_version`, `text`, `start_char`, `end_char`, `total_chars`, and `has_more`. Ranges are half-open Unicode code-point offsets into the exact NFC/LF-normalized generation, not JavaScript UTF-16 offsets or byte offsets. A start beyond the text returns 416. Subsequent segments must supply the returned generation ID. This reader response does not create an annotation or quotation citation.

Default admission limits are 2,000,000 original bytes, 2,000,000 canonical code points, three pending ingests and 100,000,000 stored original bytes per workspace. Byte admission includes actual chunked bytes; a separate 65,536-byte multipart envelope allowance does not increase the file limit. Empty text returns 422 `empty_text`; invalid UTF-8 returns 415 `invalid_utf8`; unsupported suffix/media/binary signature returns 415 `unsupported_type`; oversize input returns 413; pending capacity returns 429 `import_queue_full`; original-byte quota returns 409 `source_storage_limit`. A duplicate key with different title/filename/content hash returns 409 `idempotency_conflict`. An identical accepted retry returns the same resource without consuming another queue slot; a retry after deletion returns 404. An explicit new key creates a separate source, even for identical bytes.

Source deletion status extends `GET W/deletions/{id}` with `{ "id": "cleanup-job-id", "source_id": "source-id", "target_type": "source", "status": "pending|complete", "requested_at": "ISO timestamp", "completed_at": null }`. The original and canonical text disappear through leased cleanup; completion includes its timestamp. Repeating DELETE with the same cutoff revision returns the same status resource. The source list, reader, original download and ingest job read are immediately unavailable after accepted deletion. Note-deletion responses retain their existing note shape. See [ADR 0009](../decisions/0009-text-capture-and-reader.md) for storage, lease, erasure and replay-record limits.

PDF capture is extended below. URL inputs and export archives remain unimplemented; replacement/reprocessing is extended below. Annotations are extended below.

## Implemented restricted PDF extension

`GET W/imports/capabilities` now includes `.pdf` with a 200-page description. `POST W/imports` accepts a PDF suffix and leading `%PDF-` header with PDF/octet-stream/empty MIME (parameters and case normalized); the API does not parse it. Default file-size and queue/storage limits are unchanged. A header mismatch returns 415 `unsupported_type`; accepted encrypted/corrupt/scan/page-limit cases instead return 202 and a durable worker failure. Source summaries add `kind=pdf`. Original downloads retain attachment/octet-stream/sandbox behavior.

`GET W/sources/{id}/text` adds `page_number=1..200`. PDF reads default to original page 1; `start_char` is clamped to that page's beginning, must not exceed its end, and `limit<=16000` stays within the selected page. Invalid/unavailable pages return 416. Reads still pin the exact `generation_id`; cross-source/workspace generation IDs remain 404. Text/Markdown sources retain document-wide segmentation and return 416 if a PDF page is requested.

Every reader response adds `pages` (an array of `{page, start_char, end_char, empty}`), nullable `page_number`, `page_start_char`, and `warnings` (safe server-written messages). Text generations have empty metadata and null page number. PDF page numbers are one-based source positions, not printed labels; offsets are half-open canonical Unicode code points after NFC/LF/control normalization. Empty pages have equal start/end; two LF separators join pages in the stored canonical text. Page metadata and warnings are immutable with that generation and disappear through source cleanup.

Fixed job/source errors include `encrypted_pdf`, `ocr_required`, `corrupt_pdf`, `pdf_page_limit`, `pdf_text_limit`, `pdf_resource_limit`, `extraction_timeout`, `parser_unavailable` and `parser_output_invalid`. Encryption, insufficient text, corrupt content, hard page/text limits and invalid output require a new accessible copy. Runtime unavailability receives finite automatic retries; runtime/resource/time limits allow explicit retry after investigation. Safe error messages/actions come from the server. No parser exception, PDF fragment, container identifier or raw diagnostic is returned. Search-readiness behavior is extended by ADR 0011 below. See [ADR 0010](../decisions/0010-restricted-pdf-reader.md) for isolation controls and quality limitations.

## Implemented M2 lexical search and evidence slice

`POST W/search` requires Origin and accepts `{ "query": "\"durable lease\"", "mode": "keyword", "filters": { "types": ["source", "note"], "collection_ids": [], "tag_ids": [], "source_ids": [] }, "limit": 20, "cursor": null }`. Query length is 1–1,000, limit 1–50. Modes are `keyword` (default), `semantic`, and `hybrid`; other values return 422. Local semantic modes require the optional installed/configured model and otherwise return labeled keyword results. Blank/control-character queries and unknown fields are rejected. Collection/tag limits are ten each, source scope twenty; duplicates and foreign/missing scope IDs are rejected. Multiple labels intersect for both sources and notes. Explicit source scope excludes notes.

Responses return `items`, `has_more`, nullable `next_cursor`, `query_snapshot_id`, `effective_mode=keyword|semantic|hybrid`, nullable `degraded_reason`, nullable `embedding_profile_id`, `semantic_is_fake`, `pending_embeddings`, `failed_embeddings`, `retriever_version`, `truncated`, `pending_sources` and `pending_notes`. Pending counts cover readable live active generations/current revisions without the chosen lexical index, not still-extracting sources. Results contain `evidence_id`, `target_type=source|note`, `target_id`, `title`, `origin=imported|authored`, nullable `generation_id`, `revision_id`, `chunker_version`, `text_sha256`, `start_char`, `end_char`, nullable original `page_number`/heading hint, `is_current`, `reader_url`, `evidence_url`, `excerpt`, exact `excerpt_start_char`/`excerpt_end_char`, and `excerpt_has_more`. No score or generated summary is implied.

Matching uses PostgreSQL simple lexical tokens, quoted phrases, OR and negative terms; ordinary words intersect. It has no stemming, substring guarantee or semantic expansion. Results use weighted title/body rank, up to three candidates per document with overlap suppression, and at most 200 passages per snapshot. Exact previews are at most 600 code points. Cursor binding includes workspace, actor, normalized query, filters, page limit requested mode and retriever/chunker versions. Every page reauthorizes and skips deleted/replaced/revised evidence or removed note assignments. Invalid/tampered/mismatched cursors return 400; ten-minute expiry or cap eviction returns 410 `search_expired`. A database query timeout returns 503 `search_temporarily_unavailable`, distinct from successful empty results.

`GET W/evidence/{kind}/{evidence_id}` accepts `source|note` and returns the result provenance fields plus full exact `text` (at most 4,000 code points), without preview fields. Unknown/deleted/inaccessible evidence returns the same 404. A previously indexed immutable revision remains readable while its parent is live; `is_current=false` labels older versions. Search only returns active versions. Source reader links pin generation/start/page; note links open the current editor with the difference explained. Hash/range identity does not validate semantic support for a claim.

Snapshots store bounded IDs/types/fingerprints only, never query bodies or snippets. The worker prunes expiry records at startup and roughly every five minutes; expired access is denied even if maintenance is stopped. The browser keeps search drafts in memory only, reruns on return, clears on reload/sign out and never puts queries in the URL. See [ADR 0011](../decisions/0011-lexical-search-and-evidence.md). Generated citations/answers remain unimplemented; source organization/connections and replacement/reprocessing are extended below.

## Implemented M2 source annotations and note evidence

`POST W/annotations` requires Origin and `Idempotency-Key` and returns 201 plus the annotation ETag. Input fields are `source_id`, `generation_id`, `start_char`, `end_char`, `exact_quote`, `commentary` (default empty), and `note_id` (default null). IDs are at most 100 characters, offsets strict integers within the two-million-code-point extraction bound, quote 1–4,000 code points, commentary at most 5,000. Unknown writable fields are rejected. The server verifies exact generation/source/workspace/range/quote and derives prefix/suffix/page; a PDF quote must stay inside one original page. Invalid quotes/page crossings return 422, foreign/missing endpoints 404, source quota (1,000 active annotations) 409. No lexical index is required.

`GET W/annotations/{id}` returns a live annotation with ETag. `PUT W/annotations/{id}` replaces commentary and optional note attachment with `If-Match`; its anchor is not writable. Defaults mean omitted `note_id` detaches the note. Missing/stale preconditions return 428/412 with the ordinary content-free error envelope. Fetch the saved version explicitly before retrying a conflict. `DELETE W/annotations/{id}` requires `If-Match`, returns 204, clears quotation/context/commentary and attachment immediately, and safely repeats with that same revision. Removed reads return 404; a matching late create retry returns 410 `annotation_removed`, never resurrection. A changed payload under a used creation key returns 409 `idempotency_conflict`.

Live annotation fields are `id`, `state=active`, `source_id`, `source_title`, `generation_id`, `start_char`, `end_char`, nullable original `page_number`, `exact_quote`, `prefix`, `suffix`, `commentary`, nullable `note_id`/`note_title`, `revision_id`, `created_at`, `updated_at`, `reader_url`, `is_current`, and `quote_sha256`. An old generation stays readable while its source is live; `is_current=false` labels it. The source reader URL pins generation/start/end/page and highlights the range; it never substitutes the latest text. Provenance/hash identity does not validate semantic claim support. Commentary is plain text even if it contains Markdown.

`GET W/annotations?source_id=…` lists live source annotations across its generations. `GET W/annotations?note_id=…` lists references attached to a live note. Exactly one scope is required. Both return the common page envelope with at most 50 items and signed workspace/scope-bound ID cursors; malformed/mismatched cursors return 400. Refresh is needed to discover new IDs before an existing cursor. `GET W/annotations/note-candidates` returns only `{id,title}` for live authorized notes, also with 50-item pages. Every route reauthorizes membership.

Source deletion immediately clears quote/context/commentary/ranges/generation in its visibility transaction and leaves only `{id,state:source_deleted}` in attached-note lists. It never exposes the removed quote/title through the marker. GET/edit/delete of that annotation return 404. Note deletion detaches evidence attachments, preserves the source annotation and advances its revision. Authored note body/history is unaffected by attaching, editing or removing evidence. See [ADR 0012](../decisions/0012-source-annotations-and-note-evidence.md).

## Implemented M2 source organization and source links

`GET/PUT W/sources/{id}/organization` share the note assignment shape (`collection_ids`, `tag_ids`, `metadata_revision`) and metadata ETag contract. PUT requires `If-Match` and replaces up to fifty unique IDs of each kind. Foreign/missing IDs return 404, missing preconditions 428, stale revisions 412. Label removal detaches source and note assignments and changes affected metadata revisions; content revisions/generations/annotations remain untouched. `GET W/sources` accepts optional `collection_id` and `tag_id` intersection filters before its fifty-item pages. Its cursor now binds workspace and both filters; old two-field cursors return 400. Keyword search applies the same live membership constraints to both content types and rechecks them on every page. Retriever version `simple-fts-title-body-source-labels-v2` invalidates earlier search cursor fingerprints.

`GET W/source-links?kind=source|note&id=…` returns incoming/outgoing connections involving at least one source. `GET W/source-links/candidates?kind=…&id=…&target_kind=source|note` returns live `{id,title}` choices; note→note candidates belong to the existing links API. Both use fifty-item pages with signed purpose/workspace/typed-origin/target-bound cursors. Foreign/missing origins return 404 and incompatible/tampered cursors 400. `GET W/source-links/relations` returns the existing authored relation catalog with generic item labels.

`POST W/source-links` requires Origin and `Idempotency-Key`, accepting `{from_kind,from_id,to_kind,to_id,relation_type,explanation}`. Kinds are `source|note`, IDs 1–100 characters, explanation defaults empty and is bounded to 2,000; relation is `supports|contrasts|extends|related`. At least one source is required and self-links are rejected (422). Unknown writable fields and invalid enum values are rejected. Identical retries return the accepted current connection (201); payload mismatch or conflicting explanation returns 409; a matching retry of a removed connection returns 410. `DELETE W/source-links/{id}` removes and clears explanation (204), safely repeating. New creation after removal requires a fresh explicit action/key.

Connection responses contain `id`, `from_kind`, `from_id`, `to_kind`, `to_id`, `from_title`, `to_title`, `relation_type`, `explanation`, `origin=authored`, and `created_at`. These are current-identity relationships, not immutable evidence citations or support validation. Removing a link changes neither endpoint content nor its revisions. Deleting either endpoint hides incident links and clears explanations atomically, and source deletion removes memberships. Existing note-only `/links` routes/IDs are unchanged. See [ADR 0013](../decisions/0013-source-organization-and-connections.md). Replacement/reprocessing is extended below.

## Implemented source replacement and history

`POST W/sources/{id}/revisions` accepts the existing bounded multipart `file` admission, `Idempotency-Key` and exact source revision `If-Match`, returning the current source summary (202). Source title is preserved; a supplied optional legacy `title` field does not rename it. A missing/stale revision returns 428/412; unsupported/oversize input returns 415/413. The latest pending job is superseded and its lease invalidated. Original-byte quota includes all retained revisions. The replaced pending job's slot can be reused.

`POST W/sources/{id}/reprocess` requires the same headers, accepts no upload and queues a new extraction of the current original (202). An active current ingest returns 409 `source_processing`; full capacity returns 429 `import_queue_full`. It leaves source content/metadata revisions unchanged. Explicit `/retry` still retries the current failed/cancelled job. `/jobs/{old_job_id}/cancel` returns 409 `source_superseded` if a newer ingest owns the source.

The change ledger binds source/action/precondition and replacement filename/media/content digest. Identical accepted retries return the live source's latest summary before capacity/precondition checks, without changing current work; mismatches return 409 `idempotency_conflict`, deletion 404. A new deliberate action needs a new key. Source GET retains the existing content ETag; summaries add a scoped current-job pointer; `state_label` prefixes active updates with `Updating`. Existing published reader/lexical capability remains usable during pending or failed updates.

`GET W/sources/{id}/text` now also returns the pinned generation's `filename`, `media_type` and `original_sha256`. `GET W/sources/{id}/download?revision_id=…` returns that exact retained original as an integrity-checked attachment; omitting the parameter returns the latest accepted revision. Empty/malformed IDs fail validation; foreign-source/workspace, unknown or deleted originals return 404 with no fallback.

`GET W/sources/{id}/generations?cursor=…` returns `{items:[{id,revision_id,filename,published_at,pipeline_version}],has_more,next_cursor}` with newest-first pages of fifty. Signed cursors bind purpose/workspace/source and last timestamp/ID. Only published reader versions are listed; failed/superseded originals without a generation are not listed. History never includes original keys or canonical bodies. All reads authorize the live source on the server. Source deletion invalidates every version/evidence/download immediately, and cleanup removes all originals. See [ADR 0014](../decisions/0014-source-replacement-and-reprocessing.md).

## Implemented M3 local meaning search

Semantic/hybrid requests share the existing query/filter/cursor contract. Scope is authorized before bounded local query inference and reauthorized for retrieval. Keyword behavior remains unchanged. Semantic mode uses exact filtered cosine retrieval over complete current generations for the configured immutable profile; hybrid uses RRF (`k=60`, top 50 per branch). No semantic score threshold or answer support is implied. Search results keep their exact evidence contract.

Successful fallback has `effective_mode=keyword` and `degraded_reason=semantic_disabled|embedding_unavailable|semantic_index_not_ready`. Test-only fake execution uses `deterministic_fake` and `semantic_is_fake=true`. Snapshot metadata preserves the mode/profile/reason across pages without repeated inference. `pending_embeddings` counts current live chunks without a completed configured-profile vector, including exhausted jobs; `failed_embeddings` counts those whose three attempts are consumed and whose lease is absent or expired. These counts cover the authorized workspace, while candidates follow the requested filters. If no provider is configured, both counts are zero. Search metadata describes coverage for that search profile; the separate indexing snapshot and source summaries expose the currently configured profile as specified below.

Local-model query admission is bounded to six outstanding calls per application process, with at most two inference subprocesses executing. Queries may wait up to 1.5 seconds for a slot; elapsed queue time consumes the existing 15-second inference deadline. Excess admission, queue expiry and inference failure retain `embedding_unavailable` keyword fallback. Waiting holds no database transaction or workspace lock; access and evidence are rechecked afterward. See [ADR 0020](../decisions/0020-bounded-query-inference-admission.md).

The keyword default has no embedding profile/reason and zero semantic counts. Model failure cannot block note save, reading or lexical indexing. See [ADR 0016](../decisions/0016-local-hybrid-search.md) for deadlines, retry and staged profile configuration.

### Candidate limits and profile continuity

`truncated=true` now also means that a semantic/hybrid branch had more than fifty eligible candidates. Vector selection first limits a document to three candidates, then obtains one extra candidate to detect the bound. Hybrid checks both the lexical and vector branch bounds. The UI asks the user to narrow the query/filters instead of suggesting that the result count is exhaustive. This is separate from `has_more`, which only describes remaining entries in the bounded snapshot. Truncation is bound to the snapshot; `has_more` advances with pagination. Live deletion/revision/organization checks can remove entries on every page.

The v2 semantic retriever identity participates in non-keyword cursor fingerprints; earlier semantic/hybrid cursors return 400 `invalid_cursor` after the upgrade. Keyword fingerprints/ranking are unchanged. Changing the configured embedding profile does not silently rewrite an accepted snapshot: an existing cursor keeps its stored profile/effective mode and still reauthorizes live evidence. A fresh search uses the newly configured profile, falling back to keyword if its generation is incomplete. Operator rollback can select the retained old profile without re-embedding; deletion erases vectors from every profile.

## Implemented M3 index status and recovery

`GET W/indexing` returns a content-free snapshot for the API's configured embedding profile: nullable `embedding_profile_id`, `backend=disabled|unavailable|local|test`, and integer `documents`, `ready_documents`, `waiting_for_keyword`, `chunks`, `ready_chunks`, `pending_chunks`, `failed_chunks`, `retryable_chunks`. Counts include live parents and only their current note revision or active source reader generation with the current chunker. Documents without a lexical manifest count as waiting for keyword indexing/extraction; empty indexed source generations cannot become meaning-ready. Pending chunks include exhausted work. Failed chunks have consumed three attempts and have no unexpired lease; retryable additionally requires the revision author's active workspace membership. Disabled/unavailable configurations return zero semantic counts while retaining document/chunk/keyword-waiting counts. This describes stored coverage and configuration, without running inference or promising model health. The browser loads it independently of search and offers manual refresh.

`POST W/indexing/retry` requires the ordinary authenticated session and same-origin mutation guard, with `{embedding_profile_id}` containing the displayed 64-character profile digest. It returns 202 with `requeued_chunks` and the same snapshot fields after the transaction commits. A missing/unavailable configuration returns 409 `semantic_not_configured`; a changed profile returns 409 `embedding_profile_changed`; inaccessible workspaces return 404. The server queues at most 64 exhausted current-profile passages per request, authorizes and locks the workspace, rechecks live current evidence/author membership, skips active leases, and clears old lease tokens before resetting attempts. Repeated requests cannot duplicate work. Historical revisions, other profiles/workspaces and completed vectors remain untouched. A queued retry is not completed indexing. An uncertain response or profile conflict requires refreshing status before the browser offers another retry.

Source summaries on list/read/import/replacement/reprocess/retry/cancel now include nullable `embedding_profile_id` and accurate `semantic_ready`. True requires a nonempty lexical manifest and completed vectors for every chunk of the active reader generation in that profile. During replacement, this describes the retained active reader until the new reader publishes; the new generation then needs its own vectors. Source list/reader labels distinguish extraction/keyword state from meaning readiness. These fields do not alter immutable evidence, ETags or source revision preconditions.

## Search ranking and publication concurrency

Fresh keyword/semantic/hybrid searches now rank in a separate authorized read-only repeatable-read transaction without membership/workspace row locks. The API rechecks the session afterward. A second transaction acquires the ordinary membership/workspace locks, revalidates filters and assembles live current evidence while serializing content-free snapshot publication. A deleted/revised/replaced/unassigned candidate is omitted; a new match created after ranking appears only in a fresh search. A deleted selected label/source still returns 404. Coverage counts reflect the final transaction. Revoked workspace membership returns 404; session expiry/revocation detected at the final session check returns 401. No candidate payload is accepted from the browser.

Existing request/response shapes, model profile selection, retriever/fingerprint identity, twenty snapshots per actor/workspace, ten-minute expiry, bounded entries and cursor rechecks remain compatible. Later pages do not repeat ranking/inference. The two-second SQL statement deadline applies to ranking and fresh-result publication; timeout returns the existing 503 `search_temporarily_unavailable` envelope without publishing a snapshot. Source/note saves and lifecycle operations can commit while ranking runs. See [ADR 0017](../decisions/0017-two-phase-search.md).

## Meaning-search adjacent evidence

Effective semantic/hybrid search now retains partially overlapping canonical passages when they add evidence outside a higher-ranked passage. It suppresses fully contained ranges from the same document and keeps the three-passages-per-document bound. Results still expose separate exact immutable evidence handles and original ranges; excerpts/quotations are not merged or trimmed. Effective keyword search, including provider fallback, keeps the existing strict overlap policy. Non-keyword v2 cursors are rejected after the v3 retriever change and require a fresh search; keyword cursors remain compatible. No model-profile change or index rebuild is required. See [ADR 0018](../decisions/0018-evidence-preserving-passage-selection.md).

## Hybrid queries without strict keyword candidates

For requested hybrid mode with usable vector candidates and no strict keyword candidates across either type, the server may search 2–16 original non-stopword terms as alternatives and interleave those lexical/vector rankings. Quoted phrases, case-insensitive OR, negative terms and out-of-bound sets bypass this step. Existing response shapes, scope filters, evidence ranges, diversity limits and final live authorization/current-version checks remain. Semantic-only, keyword and keyword fallback remain unchanged; strict-match hybrid fusion remains RRF60. Non-keyword v3 cursors now require a fresh search under the v4 retriever. Embeddings/indexes and old exact evidence are retained. See [ADR 0019](../decisions/0019-hybrid-empty-keyword-fallback.md).

## Implemented first M4 slice: local answer-run transport

This narrower implemented contract supersedes the proposed answer example for now. The extensions below add experimental local generation and source/workspace retrieval; a separate `/usage` endpoint remains unimplemented. Let `A = W/answers`.

`POST A` requires the normal session, exact Origin and `Idempotency-Key` (1–100 characters), with `{question,evidence:[{target_type:"source"|"note",evidence_id}],consent:true}`. The question is 1–4,000 characters with non-whitespace content, evidence has 1–8 unique handles, and unknown fields are rejected. Server-resolved evidence must be current at admission, live and in the authorized workspace; no browser snippet or metadata is trusted. Selected text is capped at 12,000 Unicode characters. Missing/inaccessible scope returns 404; duplicate/context/consent errors return 422; missing key returns 400. It returns 202 with the durable run representation after commit. Exact key/payload retries return that run even if terminal/stale; changed payload returns 409. Keys currently persist with the run rather than expiring after 24 hours.

`GET A` returns the requesting actor's twenty most recent `{id,question,status,created_at}` records plus `backend`, `daily_requests`, `daily_request_limit`, `daily_units`, `daily_unit_limit`, `active_runs` and an explicit `unit` label. This is a bounded recent list, not a paginated archive. Usage/concurrency is workspace-wide. `GET A/{id}` returns only that actor's run. `POST A/{id}/cancel` returns 200 with the actual committed state; active runs become cancelled, terminal runs are unchanged. Every route enforces membership and run ownership.

Run fields are `id`, `question`, `status`, `provider`, `prompt_version`, `is_fake`, nullable `output`/`error_code`/`completed_at`, `created_at`, `reserved_units`, `used_units`, and `evidence`. Each evidence item extends the existing exact evidence representation with a server-generated `citation_id` (E1–E8). The packet resolves the pinned revision/generation, including older versions after an edit. Status is `queued|running|complete|insufficient_evidence|cancelled|failed|stale`. Output follows `{status,claims:[{text,evidence_ids,exact_quote:null|string}],limitations}`. At this initial stage only the deterministic adapter was exposed and it always returned insufficient evidence with no claims; `complete` is exercised through test-only injected output, not a live generation feature.

The default backend is off (`409 answer_provider_disabled`). Explicit local/test `fake` enables the labeled transport workflow; production rejects it. One active run/workspace returns `409 answer_already_active`. Daily default caps are twenty requests and 200,000 UTF-8 test transport bytes, not model tokens/money (`429 answer_budget_exhausted`). Admission reserves actual input JSON bytes plus 6,000 output bytes atomically. See [ADR 0023](../decisions/0023-durable-local-answer-transport.md) for cancellation/expiry charging and configuration bounds. These are not paid-generation accounting claims.

Deletion or requesting-member revocation clears question, output and reference metadata immediately in the visibility transaction and invalidates the lease. Accessible stale runs return only content-free unavailable state; revoked access returns 404. Cancellation, expiry and superseded tokens reject late completion. The worker never automatically retries ambiguous running work. The browser polls and can reopen stored runs after reload; uncertain create responses use the original immutable payload/key on retry. No question is sent in a URL or persisted to browser storage.

## Real local generation extension

[ADR 0024](../decisions/0024-local-qwen-generation.md) extends the initial fake-only contract. Backend is now `off|fake|ollama`; `ollama` is an experimental pinned local model and is rejected in production. `GET A` additionally returns nullable `provider_id`/`model_name`, `daily_tokens`, `daily_test_bytes`, and `unit=test_bytes|tokens`. Existing `daily_units`/`daily_unit_limit` describe the currently configured backend's unit, while daily request counts include both. Real/default token limit is 20,000; fake bytes keep their existing separate cap.

`POST A` accepts optional `provider_id`. It is mandatory and must match the displayed identity for real generation; a supplied fake identity must also match. Missing/mismatched real consent returns `409 answer_provider_changed` before queueing. The identity binds model/runtime/prompt/context/output/deadline configuration. Include it in the exact payload on uncertain retries. A provider change requires refreshing the notice and consenting again; it never silently generates under a previously displayed test mode.

Real admission reserves a conservative input-token upper bound plus the configured maximum output (default 768, maximum 1,500), rejecting selections beyond the 8,192-token window with `422 answer_model_context_too_large`. This can happen below the general character limit. Runs add `usage_unit`, nullable `input_tokens`/`output_tokens`/`model_name`/`model_digest`, `usage_estimated` and `support_state=not_evaluated`. Real `used_units` is measured tokens when available, otherwise a labeled conservative charge; historical fake bytes are never converted to tokens. No paid-provider bill is represented.

A real `complete` result is an AI draft whose allowed citation IDs and exact quotes passed validation, not a support/accuracy guarantee. Real unsupported requests may return `insufficient_evidence`; broad calibration/evaluation remains open. Hard deadline, cancellation, truncation, model/runtime/usage mismatch or invalid output fails safely without prose publication or automatic repair/retry. Known usage on invalid output remains recorded. The model outage does not disable source/note/search endpoints. See [local operations](21-local-generation.md).

## Implemented M4 extension: bounded source/workspace retrieval

`POST A` accepts exactly one of nonempty `evidence` or `scope`. For scoped runs use `{question,scope:{kind:"sources",source_ids:[...]},consent:true,provider_id}` or `{question,scope:{kind:"workspace",source_ids:[]},consent:true,provider_id}`. `source_ids` defaults to `[]`; selected-source scope requires 1–20 distinct nonempty IDs of at most 100 characters. Workspace scope rejects nonempty source IDs. Scoped questions are capped at 1,000 characters and follow existing search query validation; manual passage questions retain 4,000. Ambiguous/empty/invalid selection returns 422. Consent, provider identity, Origin, budget and idempotency rules still apply.

The server performs shared hybrid ranking outside mutation locks, then reauthenticates, validates the full source scope and resolves current evidence under publication locks. Missing/foreign/deleted scope or candidates returns 404; session expiry returns 401; bounded search timeout returns 503 `search_temporarily_unavailable`. The server never broadens an inaccessible source selection. At most fifty candidates are inspected, up to eight whole passages are pinned within character/model bounds, and an all-too-large packet returns 422 `answer_model_context_too_large`.

Runs add nullable `retrieval`: `{kind,source_ids,requested_mode:"hybrid",effective_mode,degraded_reason,embedding_profile_id,retriever_version,candidate_count,limited}`. Manual/historical runs return null. Mode/profile/version and IDs are provenance, not a semantic support verdict. No matches return 202 with a durable terminal `insufficient_evidence`, zero reservation/usage and no model call; accepted request count still increases. Later exact retries return the frozen run without retrieval. Deleting any selected source or contributing evidence and revoking the actor clear retrieval metadata along with question/output/references. See [ADR 0025](../decisions/0025-scoped-answer-retrieval.md).

## Implemented M4 extension: bounded repair and explicit recovery

`POST A` adds strict boolean `allow_repair=false`. True opts into a maximum of two calls and reserves both at admission. Each fits the existing model context/output limit; scoped selection includes repair overhead. A fixed repair instruction is used only after a completed, bounded response with verified usage fails output validation. It reuses the same evidence and original wall deadline. No repair follows network/identity/usage/truncation/deadline failures or valid abstention; there is no third call. Final publication still reauthorizes evidence and lease ownership.

Runs add `allow_repair`, `attempts`, nullable fixed `repair_code`, nullable `retry_of` and computed `can_recover`. Historical attempts are zero/unrecorded. Token counts sum verified calls; estimated usage can include measured first-call counts plus a conservative repair charge. The internal unused repair allocation is released if never attempted, including cancellation/deletion/revocation. This supersedes blanket full-reservation charging for opted-in two-call runs. Changed prompt metadata beyond the admitted budget fails before inference with `answer_context_changed`. Real provider identity now binds repair policy; changed identities require fresh consent.

`POST A/{id}/retry` returns 202 and accepts only `{consent:true,provider_id,allow_repair:false}` with normal Origin/session and a new `Idempotency-Key`. The actor-owned original must be failed/cancelled, not itself a recovery, and have available pinned evidence. Create a new run, keep original usage, reserve fresh budget and copy the original question/evidence/retrieval provenance without reranking. A recovery can use an earlier live revision. One recovery per actor/original is enforced by PostgreSQL uniqueness; a second new key returns 409 `answer_recovery_exists`, ineligible state returns 409 `answer_recovery_unavailable`, missing access/evidence returns 404. Exact key/payload retries return the accepted child even after terminal state or evidence erasure. Changed consent/provider/repair/parent under a reused key conflicts. Existing provider-change, concurrency and daily-budget errors apply. See [ADR 0026](../decisions/0026-bounded-answer-repair-and-recovery.md).

## Question-specific prompt v2

[ADR 0028](../decisions/0028-question-specific-answer-prompt.md) changes packet policy to `evidence-only-v2` and the local raw prompt/profile to `qwen3-raw-evidence-v2`. Missing requested facts are explicitly instructed to abstain; complete drafts are instructed to avoid speculative limitations and preserve cited source qualifications. These remain model instructions: schema/citation/quote validators and runtime `support_state=not_evaluated` are unchanged. The longer prompt counts toward context admission, so fewer passages may fit. Old provider consent is rejected; queued old prompt/profile runs fail before inference, while completed historical outputs keep their pinned versions. No migration is required.

The [paired tuning record](../evals/answers/prompt-v2-tuning/README.md) shows 20/20 validated outputs and 5/6 correct abstentions, with required comparison coverage still 0/4. No fresh holdout has been consumed or acceptance granted. `make eval-answers-tuning-check` verifies retained artifacts in normal CI; `make eval-answers-tuning` is a separate explicitly budgeted live job. The full 50-case candidate job now uses a separate output path and a 300,000-token offline cap; application quotas remain unchanged. Stop the owned app/model processes, run `make generation-setup` to verify/reuse the exact pinned assets and refresh recognized v1 metadata, then restart API/worker/model service. Unknown asset/profile manifests are rejected.

## Selectable local model profiles

With an operator-enabled catalog, `GET A` adds `model_choices: [{provider_id,model_name,timeout_seconds}]`. The existing `provider_id` is the default; clients choose an advertised opaque identity in `POST A` or recovery and obtain fresh consent on each change. Arbitrary tags/URLs are refused with `409 answer_provider_changed`. All choices use the same workspace token/request budgets. Saved profile/model/digest and prompt version determine worker execution independently of the current default; removal/change fails without fallback. Exact uncertain retries retain their original payload. The local multi-model guard is 3,600 seconds, and its lease is thirty seconds longer; cancellation and lifecycle fences remain. The choices are experimental and do not assert semantic support. See [ADR 0032](../decisions/0032-selectable-local-answer-models.md).

## Experimental Qwen3.5 quotation mode

[ADR 0033](../decisions/0033-qwen35-evidence-quotation-answers.md) supersedes the default 4B freeform prompt with AI-selected exact quotations. The model emits at most three allowed evidence IDs; the server copies and revalidates complete pinned passages. Each passage is bounded to 2,000 Unicode characters and expanded output to 16,000 UTF-8 bytes. Selection inference retains the existing token accounting, deadlines, cancellation, repair/recovery and deletion fences. The API advertises `answer_style` and `prompt_version` in model choices and returns the stored run style; historical drafts remain `generated`, while the new profile returns `evidence_quotes`. Model-specific provider identity and fresh consent prevent reuse of an old 4B profile. The installation descriptor and 8B draft profile are unchanged.

The [twenty-case extractive tuning trial](../evals/answers/model-qwen35-grounding/README.md) selects the required evidence for fourteen questions, both sides of four comparisons, and nothing for six unanswerable cases. This is source fidelity and reviewed tuning relevance, not freeform synthesis qualification, independent review, or fresh-holdout/M4 acceptance. Both models remain installed.

## Optional Groq backend

[ADR 0035](../decisions/0035-optional-groq-draft-provider.md) adds `groq` alongside off/fake/local modes for experimental local/test drafts. Requests use server-resolved immutable evidence, provider-bound external consent, existing token budgets, cancellation, repair/recovery and publication/deletion fences. The API advertises the fixed hosted model and returns `processing_location=external` for saved Groq runs even after switching backend. Model digests are null for the mutable hosted alias; keys never enter API payloads or browser bundles. Normal startup preserves local models; `make local-deploy-groq` explicitly selects Groq. The UI discloses transfer of question, passage titles and text, possible thirty-day retention and US retained-data storage; account ZDR is not verified. No credential is copied from chat into source or fixtures. A locally configured credential passed synthetic live connectivity, source-scoped generation and lifecycle checks; broader quality qualification remains open. See [setup and limits](22-groq-generation.md).


## Implemented portable lifecycle and workspace settings

[The complete route and archive contract](23-functional-completion.md#api-and-operation) supersedes the earlier unimplemented-export status. Owner-created, actor-private exports use idempotency, a private worker snapshot, manifest hashes, 24-hour expiry, revocation and recent authenticated downloads. `/workspaces/{id}/settings` exposes current provider/storage/usage and a persisted generation pause. Owner-confirmed `/workspaces/{id}/erase` and account-confirmed `/account/erase` remove visibility before durable cleanup; `/account/erasure` exposes only the signed-in actor's content-free receipts. All normal Origin/workspace checks remain in force, and closed accounts cannot be restored through identity provisioning. No archive import, public download link or production backup/restore claim is added.


## Password accounts and private provider keys

[Password access](24-password-access.md) adds `POST /auth/password`, `POST /auth/accept-invitation`, `POST /auth/guest`, `GET /account/access`, `PUT /account/password`, `PUT|DELETE /account/groq-key`, `GET /admin/access`, `POST /admin/invitations`, `DELETE /admin/invitations/{id}` and `DELETE /admin/accounts/{user}`, and `POST /admin/accounts/{user}/restore` beneath `/api/v1`. Mutations enforce the same exact-Origin boundary. Invitation/key/admin mutations require recent sign-in. Only the server-side owner role manages access; it grants no reader access to others’ workspaces. Key values/passwords are accepted only and never returned; the single-use invitation link is returned only on creation. Password protection disables `/auth/local` on the built application.
