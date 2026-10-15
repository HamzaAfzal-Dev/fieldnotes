# Risks, open questions, and future scope

## Risk register

| Risk                                              | Impact                                    | Early detection                               | Mitigation                                                                         |
| ------------------------------------------------- | ----------------------------------------- | --------------------------------------------- | ---------------------------------------------------------------------------------- |
| Product becomes a generic chat box                | Capture/read/write workflow remains weak  | Users cannot recover passages without AI      | Make M1/M2 independently useful; preserve reader-first navigation                  |
| PDF quality is insufficient                       | Wrong reading order produces bad evidence | Representative multi-column/table fixtures    | Extraction diagnostics, page references, explicit limitations, optional OCR later  |
| Citation looks valid but does not support claim   | Misleading synthesis                      | Manual claim-support evaluation               | Claim/evidence structures, abstention, bounded context, visible evidence           |
| Private data leaks through search/cache           | Loss of user trust                        | Two-workspace integration and cache tests     | Scope at query/service boundaries, lifecycle-aware caches, render-time checks      |
| AI cost grows unexpectedly                        | Unpredictable operation                   | Per-run reservations and usage reconciliation | Token/concurrency limits, bounded retry, deterministic CI, measured reindex policy |
| Early architecture overcomplicates delivery       | No useful first release                   | Many services before note/search workflow     | Modular application and worker, postpone broker/vector service/agent framework     |
| Editor loses or overwrites notes                  | Core workflow fails                       | Two-tab/offline/navigation tests              | Optimistic concurrency, explicit save status, optional private recovery drafts     |
| Deletion does not reach derived artifacts         | Privacy failure                           | Delete-during-work and restore tests          | Tombstones, cleanup ledger, citation redaction, backup replay                      |
| Local-first chosen without update/recovery design | Data loss or unsafe distribution          | Packaging and migration spike                 | Signed update strategy, backup/export tests, local key recovery plan               |

## Questions before M0 is complete

1. Hosted web delivery is selected through Option B. Which region and hosting environment will support the private beta?
2. Option B is selected. Which supported versions, package managers, and persistence/authentication integrations will be pinned during bootstrap?
3. Are external embedding/generation providers acceptable for private material? If yes, under which documented settings and region constraints?
4. Is the first deployment personal/invite-only, and what usage budget should it enforce?
5. Which authentication and hosting integrations will be maintained by the builder?
6. Is URL capture necessary for the first beta, or are uploads/pasted text sufficient?
7. What representative sources and languages define acceptable extraction/retrieval quality?
8. What retention and recovery targets are feasible on the selected hosting plan?

Record answers in DECISIONS.md. These questions do not block reading or refining the specifications, but they do affect bootstrapping and real-data deployment.

## Post-MVP roadmap

| Feature                       | Value                            | Prerequisite and boundary                                                           |
| ----------------------------- | -------------------------------- | ----------------------------------------------------------------------------------- |
| Restricted public URL capture | Faster reading capture           | SSRF/egress tests and permitted-content policy                                      |
| OCR                           | Support scanned documents        | Extraction-quality eval, cost/deadline limits, OCR provenance                       |
| Browser extension             | Capture current page selections  | Explicit permissions, sanitized capture, no ambient browsing history collection     |
| Rich/block editor             | Better long-form writing         | Markdown/storage round-trip, accessibility, revision/conflict tests                 |
| Related-material suggestions  | Discover useful connections      | Retrieval quality and pending/accept/reject model                                   |
| Citation-format export        | Fit academic writing workflows   | Validated bibliographic metadata; never invent author/date/DOI                      |
| Graph view                    | Explore accepted connections     | Accessible list equivalent; large-graph performance tests                           |
| Local inference               | Reduce external data transfer    | Hardware/license evaluation and transparent degraded modes                          |
| Collaboration                 | Shared research                  | Invitations/roles, per-item authorization if needed, conflict and revocation design |
| Sync/offline web              | Work across devices              | Local encryption/cache choices, conflict resolution, tombstone propagation          |
| Additional connectors         | Import existing libraries        | Explicit least-privilege scopes, revocation, incremental sync, provenance           |
| External search               | Find sources outside the library | Separate mode, clear trust boundary and citation provenance                         |

## Features to resist until there is evidence

Do not add autonomous web browsing, arbitrary plugin execution, a separate graph database, a dedicated vector service, distributed microservices, real-time collaborative editing, or an all-purpose workflow builder solely because adjacent AI products offer them. Each adds its own operational and security contract.

Do not treat all connections as factual agreement. A source can contradict, qualify, repeat, or merely mention another idea. The relation model and UI should preserve that distinction.

## Research questions worth measuring

How often does keyword search already solve the task? Does a reranker improve recall or merely add latency? What chunking strategy works for the actual reading corpus? Can users detect unsupported AI statements using the evidence panel? Does a related-items list outperform a graph for finding a useful next source? Which input formats cause the most failed imports?

Use small, versioned experiments with a clear decision at the end. Record a change only when the evidence supports it; avoid accumulating complexity from isolated demonstrations.
