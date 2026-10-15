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

## Search example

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
