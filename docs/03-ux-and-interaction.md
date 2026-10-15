# UX and interaction specification

## Experience principles

The interface should feel like a thoughtful reading room: a clear library, a calm reader, a dependable editor, and evidence within reach. Use generous reading space and restrained typography. The portfolio's editorial sensibility can inform the design, but the application needs practical density and legibility rather than a cinematic hero.

Source text, personal annotations, and AI output need distinct labels and placement. Never rely on color alone to distinguish them. The default screen should help the user return to research, not advertise AI features or display activity metrics.

## Information architecture

| Route concept    | Primary purpose                    | Meaningful URL state                                              |
| ---------------- | ---------------------------------- | ----------------------------------------------------------------- |
| `/library`       | Sources and notes                  | Collection, tags, type, query, sorting, cursor                    |
| `/sources/{id}`  | Read a captured source             | Published extraction ID, evidence anchor                          |
| `/notes/{id}`    | Edit a personal note               | Note ID; selected linked evidence where useful                    |
| `/search`        | Find passages                      | Query, filters, mode; never confidential text in shared telemetry |
| `/research/{id}` | Saved question and cited answer    | Run ID and evidence selection                                     |
| `/settings`      | Account, AI privacy, usage, export | Settings subsection                                               |

A query in the URL can leak into browser history and referrers. Use a strict referrer policy, redact URLs from logs, and offer a private-search mode using session state when the content sensitivity warrants it. Never put source bodies, credentials, or full generated conversations in URLs.

## Library

Desktop uses a navigation rail, a list or table of content, and an optional detail panel. Mobile uses a compact header and a filter sheet with a clear close action. Filters are real controls, with state reflected in results and a “Clear filters” action.

Each item shows a title, type, capture/update time, collection/tag context, and indexing status. Long titles wrap or truncate with an accessible full title. Selection for batch operations must not make the entire row an inaccessible click target; use checkboxes and real title links.

Required states: first-use empty library, empty filtered result, loading, partial list failure with retry, deleted item, failed indexing, and stale but searchable content. The add-source flow explains supported formats and size limits before upload.

## Capture flow

1. Select a file or paste Markdown/text.
2. Validate obvious limits locally, then validate again on the server.
3. Show upload progress separately from processing progress.
4. The accepted source appears immediately with a stable source ID and “Processing” status.
5. Allow the user to leave and return. The backend owns progress, not the browser tab.
6. Show “Searchable” only after a published generation exists. A readable extraction may appear before semantic indexing completes, with the limitation explained.

Do not invent a percentage for stages whose completion time is unknown. Stage labels such as “Extracting text” and “Preparing semantic search” are more honest. A failed source offers a reason and action: unsupported scan, encrypted PDF, quota reached, temporary provider failure, or retry after correction.

## Reader and evidence

The default reader displays sanitized extracted text, headings, source metadata, original-file download, and extraction version. For a PDF, display page references when preserved; never invent page numbers for HTML or Markdown. The MVP can provide a text reader without embedding an untrusted PDF viewer.

A citation click opens the reader at the exact version and passage used. Highlight the cited range with enough surrounding context to evaluate it. If content is deleted or access revoked, show “Source unavailable” and no cached private quotation. If a newer extraction exists, show a link to it without moving the old citation silently.

Selecting text can open an accessible annotation action. Also provide keyboard-reachable “Add annotation” controls; text selection gestures cannot be the only path. Preserve the exact quotation, optional prefix/suffix, and canonical offsets.

## Note editor

MVP begins with a dependable Markdown editor and preview. A block editor is optional after a spike proves lossless storage, selections, and keyboard behavior. Distinguish “Editing locally,” “Saving,” “Saved,” “Offline — not saved to server,” and “Conflict.”

Debounce saves after roughly 750 ms as an initial setting, flush when navigating when possible, and retain a local recovery copy if the user opts in. A closing tab cannot guarantee delivery. Never label a browser draft as a server save. On revision conflict, preserve both versions and offer compare/copy/reload; no silent last-write-wins.

A private local recovery draft can expose content on a shared device. Explain this setting, limit retention, clear it on logout if enabled, and avoid storing source material unnecessarily.

## Search

Show passages with source title, section/page, original capture date, match excerpt, and search mode. Offer keyword and hybrid modes; a semantic-only mode is a useful later diagnostic, not an obligatory primary control. Preserve the query, filters, and scroll position when opening a result.

Do not present an embedding similarity number as a probability of correctness. Explain degraded mode directly: “Showing keyword matches while semantic search is unavailable.” A result can be topically related without supporting the user's conclusion.

## Ask and compare

Before submitting a question, show the selected scope: specific sources, a collection, or the workspace. The answer panel includes generation status, linked citations, provider-processing notice, and cancel. Keep generation separate from the user note editor.

Use the same answer states across all stacks: queued, retrieving, generating, validating, complete, insufficient evidence, cancelled, failed, and stale. During generation, text is provisional. The simple MVP polls and displays only a validated final answer; streaming may be added after citation integrity is established.

Do not show invented confidence percentages. On weak evidence, provide the passages found and explain that they do not answer the question. For disagreement, preserve each source's position and cite both.

## Connections

Start with explicit backlinks and a “Related material” list. A user-confirmed relation can include a type such as supports, contrasts, extends, or related, plus a personal explanation. A suggested connection is visually identified as a suggestion until accepted. A graph is optional later; the list must remain fully usable without it.

## Proposed visual foundation

Use a reading width near 65–75 characters; a system sans for application controls; an optional serif for source/note headings; mono only for metadata and technical excerpts. Body text should ordinarily begin at 16 CSS px with a comfortable line height. Provide light and dark themes, system preference, and visible focus with adequate contrast.

Use CSS layout rather than measuring routine geometry in JavaScript. Keep the reader usable at 360 px and with 200% zoom; check reflow at 320 CSS px where applicable. Limit motion to short, interruptible feedback and honor reduced motion. Data loading should not repeatedly replace the focused control.

## Accessibility acceptance

Target WCAG 2.2 AA and test the applicable criteria, including contrast, reflow, focus visibility and obstruction, labels, keyboard operation, errors, and status messages. Aim for 44 px touch controls where practical; the formal AA target-size criterion has different minimums and exceptions, so do not confuse a design target with a compliance claim. [WCAG 2.2](https://www.w3.org/TR/WCAG22/).

Test library → upload → reader → annotation → note → search → citation using only a keyboard and a screen reader. Modal dialogs trap focus, restore it on close, expose their title, and dismiss appropriately. Long-running jobs must not steal focus; use restrained live-region announcements.
