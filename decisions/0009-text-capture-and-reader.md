# ADR 0009 — Private UTF-8 capture and a leased reader pipeline

Status: **Accepted and implemented for the first M2 slice, 2026-10-16; PDF extension in ADR 0010**

## Context

M1 is locally accepted. The next useful workflow is a real source upload through durable processing to an inspectable original and canonical reader. PDF parsing needs isolation and resource limits; installing a parser in the web process would not meet that gate. Search and annotations must later refer to stable evidence rather than overwrite reader text.

## Decision

Ship `.txt` and `.md` UTF-8 sources first, separately from authored notes. PDFs, URLs, archives and other formats remain unavailable. Check suffix, compatible declared media type and actual text: strict UTF-8, optional BOM, no binary control characters, PDF/ZIP signatures, or empty content. Markdown is displayed as escaped plain text; it executes nothing and fetches no remote resources.

Admission defaults to 2,000,000 bytes per file, 2,000,000 canonical Unicode code points, three pending ingest jobs and 100,000,000 original bytes per workspace. Limits are server configuration; the browser obtains the upload capabilities from the authorized API. The hard upload maximum is 25 MiB and canonical maximum is two million code points. A private spooled request buffer bounds actual bytes, including chunked bodies, before multipart parsing; other write routes retain the one-million-byte limit. Multipart accepts exactly one file and at most one title, with no arbitrary object keys or URLs.

The API and shared worker use the same local private blob root and PostgreSQL database. Blob paths use a hash of the workspace ID and a server-generated UUID, never the supplied filename. Create-only files have mode 0600 in 0700 directories; file/directory fsync precedes acceptance. The accepted transaction records source identity, an immutable original revision, the ingest job and actor/workspace-scoped idempotency ledger together. The original write happens under the workspace lock before commit; a rollback can leave an invisible orphan. A retry with identical key/payload returns the existing source; a different explicit key creates a distinct source. No silent content deduplication occurs.

Use ADR 0003's PostgreSQL queue without a broker. One ingest job per source currently targets one immutable revision and fixed `utf8-reader-v1` pipeline. Claims have a fresh token and 30-second lease. Heartbeat renewal requires current unexpired ownership. Automatic ingestion attempts stop at three, with 5- and 10-second retry waits. Explicit retry requeues the same job, resets that budget and checks workspace queue capacity. An integrity mismatch is not retryable through the UI. Cancellation invalidates the lease. Original reads and normalization run outside database transactions; bounded text work renews before publication. This is not yet a general sandbox/heartbeat implementation for slow PDF parsers or external calls.

Claims first select bounded candidates, then recheck under the same membership → workspace → source → job lock order as API mutations. They do not hold a job-first `SKIP LOCKED` lock while waiting for a workspace mutation. This favors simple deadlock avoidance at the current small scale over parallel claims within one workspace. Publication requires active membership, a live source, matching current revision and an unexpired matching lease, in one transaction with generation insertion, active pointer and job completion. Expired, duplicate, cancelled and deleted work cannot publish. Immutable revision/generation rows deny ordinary application UPDATE/DELETE; scoped composite foreign keys protect pointers. A source tombstone cannot be changed back to live.

Canonical text removes an optional UTF-8 BOM, converts CRLF/CR to LF and applies NFC without stripping indentation or other authored spacing. Generation metadata includes original revision, pipeline/normalization versions, SHA-256 and code-point length. The reader requests at most 16,000 code points and pins subsequent segments to that generation. Both lexical and semantic readiness remain false: `readable_pending_index` is honest reader availability, not completed search indexing. No citation or semantic-support claim is made.

## Deletion and recovery

Revision-preconditioned source deletion atomically hides the source, clears its title/pointers, cancels ingestion and enqueues cleanup. Original creation retries cannot revive it. Cleanup is already authorized erasure and must finish even if membership is subsequently revoked; HTTP status access still requires current membership. The worker idempotently removes and syncs the original first, then calls a narrow SECURITY DEFINER function that checks a live cleanup lease and tombstone before removing generations/revisions and completing the job. The function has a fixed search path and explicit application grant; normal live-history erasure privileges remain revoked. A crash between object deletion and database completion is safe to retry. Cleanup retries indefinitely with bounded backoff, rather than abandoning erasure after three attempts.

An orphan sweep runs every five minutes in the long-running worker, or manually with `make sweep-blobs`. It only removes unattached UUID source originals older than 24 hours, up to 100 removals per pass. It shares the admission workspace lock, preventing a sweep from racing an uncommitted admitted original. Attached originals are preserved regardless of age. This namespace contains source originals only; it is not a general export/temp-artifact collector. Unknown/deleted workspace directories need a future account-erasure policy.

Source tombstones, content-free job lifecycle fields, immutable cutoff IDs and hashed admission fingerprints remain for replay prevention. Reader bodies and original filenames disappear with revision cleanup. Already-open browser content cannot be remotely erased. There is no claim of physical disk, WAL, backup or restored-ledger erasure.

## Alternatives and consequences

Waiting for every format delays a useful safe capture path. A web-process PDF parser violates the isolation requirement. In-process background tasks lose work on restart, and a broker would require a committed outbox without helping this slice. Mutable extraction rows would break evidence identity.

Local disk is appropriate for synthetic development, not a hosted object-storage selection. API and worker must share the same configured root. No AI provider or paid service is required. Per-workspace serialization and orphan scanning are intentionally simple; revisit after measurements show contention or object counts justify finer locks or a persistent object ledger.

## Acceptance and remaining M2 work

Real PostgreSQL tests cover admission bounds/content checks, every route's workspace denial, scoped generation lookup, leases/reclaim/renewal, duplicate and stale publication, rollback, cancel/retry, revocation, deletion during work, immutable permissions/FKs and orphan grace. Browser checks cover upload, lost acceptance response, processing recovery, generation-pinned Unicode segments, safe text/original download, mobile accessibility and deletion.

M2 is still in progress. Remaining work includes restricted PDF extraction with corrupt/encrypted/scanned states, chunks and lexical search, evidence locators/annotations integrated with notes, source organization/connections, source replacement/reprocessing with prior-generation stability, and broader lifecycle/restore gates. Revisit the schema and pipeline identity before introducing replacement or concurrent pipeline versions; the current unique source/kind job is intentionally a single-revision slice.

[ADR 0010](0010-restricted-pdf-reader.md) supersedes this slice’s PDF-unavailable restriction with isolated extraction and immutable page metadata. Its parser image/runtime is now built by `make setup`; search and other remaining M2 work stay open.
