# Product specification

## Product promise

Fieldnotes helps an individual collect reading, recover it later, connect related ideas, and turn evidence into their own understanding. Its core loop is **capture → read → annotate → retrieve → connect → write**. Asking AI a question is one optional step in that loop.

A useful result is not merely a plausible paragraph. The reader can inspect the exact passage, understand which source version it came from, and decide whether it supports the proposed connection.

## Intended users and situations

| User                          | Situation                                                  | Desired outcome                                                                |
| ----------------------------- | ---------------------------------------------------------- | ------------------------------------------------------------------------------ |
| Software engineer             | Saves documentation and architecture notes across projects | Find an earlier tradeoff and recover the supporting context                    |
| Independent researcher        | Reads several papers on a question                         | Compare evidence and preserve uncertainty and disagreement                     |
| Student or deliberate learner | Reads over several weeks                                   | Connect new reading with existing notes and explain an idea in their own words |
| Writer or analyst             | Collects quotations and references                         | Build a source-linked outline without losing attribution                       |

Begin with individuals using a private workspace. Do not claim enterprise governance, academic-reference accuracy, or team collaboration until those features have actual validation.

## MVP requirements

| ID    | Requirement                   | Acceptance criterion                                                                                                                          |
| ----- | ----------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------- |
| FN-01 | Private account and workspace | An authenticated user can access only their workspace; tests prove cross-workspace denial for every resource family                           |
| FN-02 | Capture material              | Upload Markdown, UTF-8 text, or a text-based PDF; receive a persistent processing record and actionable failure state                         |
| FN-03 | Read sources                  | Open a safe extracted-text view with title, capture time, provenance, and processing state                                                    |
| FN-04 | Write notes                   | Create/edit Markdown notes; show server-confirmed save state; reject conflicting writes without losing local text                             |
| FN-05 | Organize                      | Add sources/notes to collections and tags; rename and remove organization without deleting content                                            |
| FN-06 | Keyword search                | Search title/body with workspace and type/collection filters; show source-linked excerpts                                                     |
| FN-07 | Semantic and hybrid search    | Retrieve meaning-related passages using only an authorized, active index generation; visibly degrade to keyword search when necessary         |
| FN-08 | Annotation                    | Save a highlight and commentary anchored to an immutable text version; preserve the quotation if the source changes                           |
| FN-09 | Evidence-backed answers       | Ask an explicit question over selected sources or the workspace; show cited evidence, generation status, and an insufficient-evidence outcome |
| FN-10 | Explicit connections          | Link two notes/sources with a user-authored relation; generated suggestions require acceptance                                                |
| FN-11 | Export                        | Download an authenticated export of notes, metadata, sources, annotations, and references with a versioned manifest                           |
| FN-12 | Delete                        | Immediately hide a source and its derived content, cancel stale publication, and finish artifact cleanup with a visible status                |
| FN-13 | Usage visibility              | Show processing/generation limits and a privacy explanation before enabling an external AI provider                                           |

URL capture is the first post-MVP import type unless explicitly included at M0. Its SSRF controls and tests are release prerequisites, not a shortcut around file upload. OCR, password-protected PDFs, handwriting, and external authenticated sites are not supported initially.

## Important user stories

**Recover an idea:** save a Markdown article, wait for searchable status, enter an exact phrase or a paraphrase, open a matching passage, and retain the current search query when returning to results.

**Develop a note:** highlight a passage, add a personal interpretation, link it into a note, edit that note on a second tab, and receive a conflict prompt rather than silently overwriting the first tab.

**Compare sources:** select two sources with different conclusions, ask a narrow question, inspect both citations, and see disagreement stated rather than averaged into an invented consensus.

**Leave the product:** request an export, download it after reauthorization, delete a source, and verify it no longer appears in search or old generated-answer evidence views. A source-unavailable label replaces removed evidence.

## Boundaries

MVP is not an unrestricted agent, a web search engine, a paper recommendation crawler, a collaborative editor, or an automatically generated public knowledge graph. It does not guarantee that imported claims are true. A source may be incorrect or malicious; grounding describes provenance and support, not truth.

No automatic note rewriting. Generated drafts appear in a separate panel and become authored content only through an explicit user action. Preserve the generated origin when inserting a draft; do not mislabel it as a quotation.

## Proposed initial limits

These defaults keep the first implementation testable. Make them configuration, measure real usage, and adjust before launch.

| Resource       | Proposed private-beta limit                                                |
| -------------- | -------------------------------------------------------------------------- |
| Accounts       | Invite-only deployment, one owner per workspace                            |
| Upload         | 25 MiB/file, 200 PDF pages, at most 2 million extracted Unicode characters |
| Note           | 200,000 Unicode characters                                                 |
| Source capture | 3 concurrent ingestion jobs/workspace, 1 parser job/container initially    |
| Search input   | 1,000 Unicode characters                                                   |
| Question input | 4,000 Unicode characters; bounded conversation context                     |
| Answer         | 1,500 output tokens maximum initially                                      |
| Search page    | 20 results, maximum 50                                                     |
| AI concurrency | 1 active answer/workspace, configurable daily request/token budget         |

Configure decompression and process limits independently: a small upload can expand substantially. Pricing, disk use, and tokenization are different dimensions; do not substitute one limit for another.

## Success measures

Track without storing private text in analytics: successful imports by format, time to searchable status, searches followed by evidence opens, notes saved after evidence inspection, retrieval quality on the fixed evaluation set, answer abstention on unanswerable questions, and successful exports/deletions.

Proposed initial usability goal: a new user captures a source and finds a relevant passage within five minutes in a moderated test. Do not optimize daily engagement at the expense of trustworthy retrieval.

## Release definition

MVP is complete when FN-01 through FN-13 pass their acceptance criteria with the selected stack, browser workflows work without model access, authorization and deletion race tests pass, and a backup has been restored successfully. The full acceptance matrix is in [testing](10-testing-and-evaluation.md).
