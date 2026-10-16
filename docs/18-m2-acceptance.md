# M2 local acceptance — capture, reader and lexical research

M2 implementation and local acceptance cover bounded synthetic text/Markdown and text-based PDF workflows. They do not authorize private hosted data or claim MVP completion. The user keeps identity provider-neutral; region, hosting, storage and live-provider choices remain deferred.

## Accepted workflows and evidence

| Acceptance | Implemented behavior | Verification |
| --- | --- | --- |
| Capture and processing | Bounded original admission, durable jobs, cancellation, bounded retry, private fsynced originals and isolated PDF parser | `test_sources.py`, `test_pdf.py`, `sources.spec.ts` |
| Honest unsupported input | Corrupt/encrypted/scanned PDFs have durable diagnostics; no host-parser or OCR fallback | Real parser isolation/resource/heartbeat tests and browser PDF failure states |
| Capture → search → evidence | Immutable chunks, active-generation lexical search, scoped filters/pages and exact passage reader links | `test_search.py`, `search.spec.ts` |
| Annotate → write | Unicode code-point quotes and authored commentary, optional structured note attachment, independent note editing | `test_annotations.py`, `annotations.spec.ts`, notes browser tests |
| Organize and connect | Shared source/note labels, filtered sources/search, authored directed links and backlinks | `test_source_integration.py`, `source-integration.spec.ts` |
| Replace and reprocess | New immutable originals/generations, old evidence retained, previous reader/search available until atomic switch, matching original downloads | `test_source_replacement.py`, `source-replacement.spec.ts` |
| Late work and deletion | Membership, current revision/job, lease/cancel fences; immediate visibility removal; every retained original and derived artifact cleaned | Source/PDF/replacement race and cleanup tests against PostgreSQL and private blob storage |
| Usable degraded states | Accessible native controls, offline/lost-response retries, conflict/file retention, mobile reflow, safe escaped source text | Chromium workflows, axe scans and synthetic desktop/mobile screenshot review |

`make check` runs formatting, lint, frontend/backend types, all PostgreSQL/provider/parser tests, docs/fixture validation, schema drift and the production build. `make e2e` runs the complete local browser suite against dedicated test workspaces. Neither command requires paid models or an identity vendor. See [build status](16-build-status.md) for recorded counts and [ADR 0014](../decisions/0014-source-replacement-and-reprocessing.md) for source history compatibility and retention.

## Local operations and limits

Existing checkouts run `make parser-build migrate`, then restart API/worker processes. Old worker code must not run against the new multi-job source workflow. `make dev` starts the local reader/editor, API and shared worker; `make worker-check` verifies the database and restricted parser runtime. Development and browser tests use separate databases/blob roots; never reset the development database to run tests.

Originals default to 2,000,000 bytes/file and 100,000,000 bytes/workspace, including retained revisions. Pending ingestion defaults to three jobs/workspace. The PDF hard maximum is 200 pages; text is capped at two million canonical code points. Parser deadlines, cgroup limits and diagnostic states are independent of file-byte limits. Published history pages contain at most fifty generations. Reprocessing is explicit local extraction and lexical indexing; it makes no external model call.

A source update keeps its identity and authored metadata. Earlier quotes, generations and known revision downloads remain available while the source is live. Published history exposes successful generations only. There is no selective old-version deletion, source rollback, arbitrary URL capture or archive import. Delete the source to hide all versions immediately and let the worker remove retained originals/text. Already-open browser content remains in memory until navigation/reload.

## Remaining milestones and launch gates

M3 adds versioned embeddings, semantic/hybrid retrieval and labeled retrieval evaluations. M4 adds opt-in budgeted generated answers and separate semantic grounding checks. M5 adds portable export, account erasure, backups/restore/tombstone replay and private-beta operations.

PDF layout/table accuracy on a representative corpus, full screen-reader review, hosted parser/storage/identity validation, final region/retention choices and remote CI remain open. Synthetic parser and browser checks demonstrate the bounded local workflow; they do not guarantee arbitrary PDF reading order, semantic retrieval quality or claim support.
