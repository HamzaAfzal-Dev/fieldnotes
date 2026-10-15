# Ingestion pipeline

## Supported inputs and status

MVP accepts UTF-8 `.md`/`.txt` and text-based `.pdf`. Detect actual type; extensions and client MIME declarations are hints. Reject encrypted PDFs with an actionable message. Detect image-only or effectively empty extraction and show “OCR required”; do not mark it as successful searchable text.

The source record and each job have separate lifecycles. Proposed processing states are `queued → extracting → chunking → indexing → ready`, with `readable_pending_index`, `failed`, `retry_wait`, and `cancelled` where appropriate. `deleting/deleted` belongs to the source lifecycle and overrides every processing state.

The worker's detailed stage can be more granular than the user-facing state. Store transitions durably. If updating a source with an active published generation, report `updating` alongside the old generation's capabilities.

## Upload and admission

1. Authenticate and authorize the workspace. Check configured capacity and concurrency limits.
2. Accept a bounded streaming upload, or a short-lived upload ticket bound to the authorized workspace and expected byte limit. The initial API uses a streaming multipart request for simplicity.
3. Store to a random quarantine key. Limit bytes while reading; do not trust Content-Length alone.
4. Validate magic/type, expected suffix compatibility, and hash. Never execute or serve active uploaded content inline from the application origin.
5. Atomically create the source revision and enqueue work. If object upload succeeds but DB commit fails, an orphan sweeper deletes the unattached quarantine object after a safe grace period.
6. Return `202 Accepted` with source/job IDs and a polling location. The job survives browser navigation.

Do not let a worker import a blob key supplied directly by a client. Resolve the blob record and verify ownership. A public object-store URL is not an acceptable default storage policy.

## Extraction

Run parsers in a restricted process/container with no unnecessary network access, limited CPU/memory/time, a temporary directory quota, and read access only to its input. Capture safe diagnostic codes. Keep stack traces and potentially private excerpts out of user-facing errors.

Preserve original bytes separately. Extraction produces canonical UTF-8 text, paragraph boundaries, headings, page markers where available, extraction diagnostics, and a versioned provenance record. For PDFs, test multi-column pages, ligatures, headers/footers, tables, code, and page transitions. Do not silently claim a text-only view preserves the visual reading order perfectly.

Proposed canonicalization uses Unicode NFC and LF line endings while preserving meaningful code indentation and paragraph boundaries. Avoid compatibility normalization such as NFKC without testing mathematical symbols and code identifiers. Confirm the exact policy in M2 and use deterministic normalization throughout. Preserve text offsets after normalization, not before. Store the normalization version and canonical-text hash. Any change that moves offsets produces a new extraction generation.

## Chunking

Begin with heading/paragraph-aware splitting. Proposed starting range is 400–700 tokenizer tokens/chunk with roughly 50–100 tokens of overlap and a hard maximum chosen below the embedding provider's actual limit. This is a tuning hypothesis, not a universal optimum. Keep short sources intact where possible and do not split every sentence into an independent vector.

Record source generation, ordinal, exact canonical range, heading path, page range, text hash, and tokenizer/profile identity. For a chunk crossing a page boundary, record the range honestly. Keep tables and code blocks together when practical; if a long block must split, preserve that relationship in metadata.

Generate deterministic chunk IDs from generation identity and ordinal/hash, or use unique constraints to make retries idempotent. Overlapping chunks should not cause duplicated quotations in answer context; retrieval performs deduplication.

## Indexing and publication

Create lexical indexes and embeddings against a **building** generation. Check authorization scope, current source revision, cancellation, and lease ownership before each expensive batch and before publication.

Embedding requests use bounded batches and a concurrency limit. Persist successful chunk/profile results so retry can resume. Treat timeout/429/transient upstream failures as retryable; malformed content, unsupported files, and revoked access are terminal until corrected. Never retry unboundedly.

A generation becomes publishable only after every required chunk is accounted for, hashes match, required indexes are ready, and the selected capabilities are explicit. If embeddings fail, one initial import may publish a lexical-ready generation with `semantic_ready=false`; the UI and retrieval branch must recognize it. Reprocessing an existing hybrid source should ordinarily keep its previous active generation until the new hybrid generation is ready.

Publish with a short compare-and-set transaction on current revision, source lifecycle, lease token, and generation state. Stale work is discarded and cleaned up. Partial vectors must never become searchable because a worker happened to finish half a batch.

## Retry and recovery policy

Proposed defaults: up to 5 attempts, exponential delay starting around 5 seconds, jitter, a 10-minute cap, and explicit handling of provider Retry-After. Persist the next eligible time. Tune based on provider limits and job characteristics.

Heartbeat leased work at an interval comfortably shorter than lease expiry. A parser deadline must not exceed its lease without heartbeat/extension. After worker termination, the lease expires and another worker resumes or safely restarts. Retry obtains a new lease token, making late completion from the old worker invalid.

Retry commands are idempotent while equivalent work is already pending. A user pressing retry repeatedly must not fan out duplicate paid jobs. Cancellation is best effort for a provider call already in flight; it is strict for local publication.

## Optional URL import

Implement only after the controls in [security](09-security-privacy.md) and their tests pass. Fetch a submitted public HTTP(S) URL through a restricted fetcher. Validate DNS and the actual connection destination, IPv4/IPv6 forms, each redirect, ports, body size, content type, deadlines, and decompression. A second request inside a page parser must not bypass the same restrictions.

Do not send application cookies, private headers, proxy credentials, or a user's logged-in browser session. Do not execute page JavaScript initially. Record original URL, resolved URL, capture timestamp, response metadata safe for retention, original snapshot policy, and normalized-text hash.

Canonicalization is conservative: normalize host/scheme and remove URL fragments where appropriate, but do not discard query parameters that may identify a different document. Deduplication is workspace-scoped and content-aware. Unsupported/paywalled/authenticated pages require a user-supplied permitted copy; do not attempt circumvention.

## Suggested extraction error vocabulary

| Code                 | Meaning                                 | User action                                |
| -------------------- | --------------------------------------- | ------------------------------------------ |
| `UPLOAD_TOO_LARGE`   | Byte limit exceeded                     | Use a smaller file                         |
| `UNSUPPORTED_TYPE`   | Actual type unsupported                 | Upload a supported format                  |
| `ENCRYPTED_PDF`      | Password/encryption prevents extraction | Upload an accessible copy                  |
| `OCR_REQUIRED`       | Insufficient extractable text           | Use a text-based PDF; OCR is later         |
| `EXTRACTION_TIMEOUT` | Parser limit reached                    | Retry once or simplify input               |
| `URL_BLOCKED`        | Destination violates fetch policy       | Use an allowed public URL or upload a copy |
| `PROVIDER_TEMPORARY` | Indexing upstream unavailable           | Retry automatically within policy          |
| `SOURCE_SUPERSEDED`  | A newer revision won                    | No retry; newer work is authoritative      |
| `CANCELLED`          | User/deletion cancelled work            | No automatic retry                         |

## Completion tests

Crash after blob upload; crash after source commit; duplicate job delivery; expired lease completing late; deletion during embedding; revision replacement during parsing; corrupt PDF; Unicode quotation offsets; provider outage after half a batch; exact duplicate upload; and retry after temporary failure. For every case, verify visible state and storage cleanup, not just HTTP status.
