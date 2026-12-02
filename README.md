# Fieldnotes

**A private research workspace for turning saved reading into notes you can trace back to the source.**

Import an article, find the passage you need, and write down what you think it means. Fieldnotes keeps the original text, your commentary, and any AI draft separate, so you can revisit a conclusion and see what informed it.

![Fieldnotes Library showing authored notes and collection filters](docs/images/01-library.png)

## A research workflow

### 1. Capture and find evidence

Import UTF-8 text, Markdown, or a text-based PDF. The background worker extracts a readable version and indexes it. Search notes and sources by keyword, narrow results by collection or tag, then open the exact matching passage.

![Keyword results for lease across notes and sources](docs/images/02-search.png)

### 2. Keep a trail back to the original

Open a source to read its extracted text or download the original. When a source is replaced, earlier quotations continue to point to the reader version they came from.

![Reader displaying an imported source with its original download control](docs/images/03-source-history.png)

### 3. Develop your own notes

Write in Markdown, attach an exact source quotation, and add separate commentary. Use named connections to explain how one source or idea supports, contrasts with, or extends another.

<details>
<summary>See attached evidence and authored connections</summary>

![Markdown note with an attached source quotation below the editor](docs/images/04-note-evidence.png)

![Source and note connections showing their relationships and explanations](docs/images/05-connections.png)

</details>

### 4. Ask a question, if useful

Choose passages, selected sources, or the workspace as your evidence scope. With a personal Groq key and explicit consent, Fieldnotes can send the question and selected evidence to Groq. Open the citations to judge whether the passages support the draft. Runs can also report insufficient evidence.

![Saved AI draft with a citation and the selected evidence shown below](docs/images/06-answer-citations.png)

The screenshots use fictional research included in the [showcase](examples/showcase/README.md).

## Run locally

Install Docker with Compose, Make, Bun, Node.js 24, and uv. Make sure Docker is running. uv can provision Python 3.13 for the API.

From the repository root:

```sh
make setup
make dev
```

Open [http://127.0.0.1:5180/library](http://127.0.0.1:5180/library) and select **Open local workspace**. This loopback development workspace starts with three synthetic notes and needs no cloud account or API key. Press **Ctrl+C** to stop the app. PostgreSQL data persists in its Docker volume.

To try password sign-in, invitations, the temporary guest preview, personal Groq keys, and the full screenshot dataset, use the [built local app instructions](RUNNING.md). This uses a separate database.

## What works locally

- **Reading and writing:** Source versions, exact quotations, separate commentary, Markdown notes with conflict protection, collections, tags, and backlinks.
- **Retrieval:** Keyword search with scope filters and version-pinned evidence. Meaning and hybrid modes show a keyword fallback when embeddings are disabled.
- **Workspace ownership:** Invite-only password accounts, isolated temporary previews, per-account keys, portable ZIP exports, and deletion with background cleanup.
- **Optional AI:** Groq drafts with evidence links and saved runs. Answer quality is experimental. Text-based PDFs are supported. Scans require OCR before import.

## Architecture and checks

SvelteKit and TypeScript provide the interface. FastAPI and PostgreSQL with pgvector hold accounts, research records, and durable job state. A Python worker processes imports, indexing, answers, exports, and cleanup. Originals and export archives use private local storage. PDF extraction runs in a restricted Docker container.

```sh
make check
make e2e
```

The first command runs formatting, static checks, backend tests, offline evaluations, documentation checks, and a build. The second exercises browser workflows against a dedicated test database.

- [Product specification](docs/01-product.md) and [architecture](docs/04-architecture.md)
- [Password access and workspace isolation](docs/24-password-access.md)
- [Export, deletion, and privacy controls](docs/23-functional-completion.md)
- [Showcase data](examples/showcase/README.md) and [screenshot guide](examples/showcase/SCREENSHOTS.md)

Fieldnotes is currently a local application. Public hosting and production backup and restore qualification remain outside this release.
