# Fieldnotes build specification

Fieldnotes is a private research workspace for turning saved reading and personal notes into connected, source-backed understanding. Capture material, find it by meaning or exact wording, inspect the evidence, and develop your own notes. AI assistance remains visibly separate from source material and authored writing.

This repository began as a portable planning package dated **2026-10-15**. It now includes a local SvelteKit/FastAPI foundation and durable notes, text and restricted PDF source workflows. It has no dependency on the portfolio application. The specification describes the full product; see the implementation status below for what actually works.


## Run the local application

Prerequisites: Docker Desktop running, Node 24 LTS or newer compatible with Kit 3, Bun **1.4.2**, uv **0.13.1**, and Make. uv downloads Python 3.13 automatically. If uv was just installed, restart your shell or add `~/.local/bin` to PATH. No provider keys or cloud accounts are needed.

```sh
make setup
make dev
```

Open **http://127.0.0.1:5180/library** and select **Open local workspace**. The seed contains three explicitly synthetic authored notes. The API listens on loopback port 8000 and PostgreSQL on loopback port 55432. Port 5180 avoids the portfolio application's usual Vite port. Stop the app with Ctrl+C; database data remains in the Docker volume. `make api`, `make web`, and `make worker` can also run in separate terminals. The worker processes text and PDF sources, cleans deleted note/source content, and reclaims old unattached source originals; it starts automatically with `make dev`.

The built app at **http://localhost:5183/library** now uses password sign-in, selective email invitations, isolated temporary previews and personal Groq keys. The first owner setup link is prepared privately in `.data/local-deployment/owner-setup-link.txt`; set your own password there, then add your own key in Settings. The existing library is preserved. See [password setup and access management](docs/24-password-access.md). This is separate from the synthetic development sign-in above.

### Implemented in this slice

- Evidence-backed answer workflow at `/answers`: explicit passage/source/workspace scope, opt-in experimental Groq drafts or optional local models, pinned citations, token accounting, saved runs, cancellation, bounded repair/recovery. Current Groq performance is accepted for development; broader AI quality remains unqualified.

- Complete Settings & privacy at `/settings`: actual provider/model and usage/storage limits, generation pause/resume, durable portable workspace exports with revision/provenance manifests, authenticated expiring downloads/revocation, permanent workspace erasure and account closure with reloadable cleanup progress. See [the functional delivery and format guide](docs/23-functional-completion.md).

- UTF-8 `.txt`/`.md` and text-based `.pdf` import at `/sources`, private originals, bounded admission, lost-response idempotency, durable leased processing with cancellation/retry, immutable generation-pinned reader segments, safe original download, immediate deletion visibility removal and durable artifact cleanup. PDF extraction uses a restricted local container with page navigation and actionable encrypted/corrupt/OCR-required states. Background keyword indexing makes readable sources searchable. See [ADR 0009](decisions/0009-text-capture-and-reader.md) and [ADR 0010](decisions/0010-restricted-pdf-reader.md).

- Keyword, local semantic and hybrid search at `/search` across imported sources and current saved notes, with shared collection/tag filters, document diversity before candidate limits, explicit bounded-result notices, stable scoped pages and exact immutable passage/provenance views. Older evidence stays pinned; deletion removes visibility immediately. See [ADR 0011](decisions/0011-lexical-search-and-evidence.md) and [ADR 0016](decisions/0016-local-hybrid-search.md).

- Replace source originals or reprocess them without moving earlier quotations. Reader history preserves published generations and matching original downloads; old reader/search access remains available during updates and failures. See [ADR 0014](decisions/0014-source-replacement-and-reprocessing.md).

- Save exact source annotations from the reader or evidence view, add commentary, and attach them to a note without changing its authored body. Pinned reader links highlight the quotation; source deletion clears its quotation/commentary and leaves a source-unavailable marker. See [ADR 0012](decisions/0012-source-annotations-and-note-evidence.md).

- Responsive editorial library and native Markdown editor, built with the installed `taste-skill:minimalist-ui` design skill: warm paper, restrained sage, system sans controls, editorial serif, Phosphor icons.
- Create, list, read and update notes with durable PostgreSQL writes, immutable revisions, revision preconditions, create idempotency, signed list cursors, title filtering/sorting, and sanitized Markdown preview.
- Create, rename, and remove workspace-scoped collections/tags at `/organization`; assign them to notes or sources and filter the library/source directory and keyword search on the server. Removing organization keeps notes and their history. Metadata revisions protect concurrent assignments independently of note-body saves.
- Create authored source-to-source and source-to-note connections with direction, title-only candidates, explanations and backlinks, alongside note-to-note connections. Source deletion clears incident relationship text. See [ADR 0013](decisions/0013-source-organization-and-connections.md).
- Create authored note-to-note connections with a relation and optional explanation; follow outgoing links and incoming backlinks from the editor. Removing a connection keeps both notes and prevents old create retries from restoring that connection.
- Delete notes from the editor with explicit confirmation and revision preconditions. Notes disappear immediately after server acceptance; a durable worker removes stored revision content and a reloadable status page reports progress. Late saves and original create retries cannot restore a deleted note.
- Debounced autosave, explicit server-confirmed status, offline retry, navigation protection, and two-tab conflict recovery that preserves the losing draft and displays the server version. Draft recovery in browser storage is off.
- Server-side workspace membership checks, authoritative revocable sessions, origin checks, bounded JSON requests, non-owner application DB role, and a local synthetic sign-in. Provider-neutral Authlib OIDC sign-in uses server-side one-use state, PKCE, validated ID tokens, bounded login admission, and operator provisioning/revocation. Integration/browser tests use a synthetic issuer; no hosted provider is selected or configured.
- Reproducible synthetic keyword retrieval evaluation with fifty scoped questions, exact gold-span metrics, a reviewed baseline and regression checks. Run `make eval-retrieval`; opt-in real local model evaluation uses `make eval-hybrid` / `make eval-semantic`. The larger `make eval-retrieval-stress` suite runs in ordinary checks; `make eval-hybrid-stress` / `make eval-semantic-stress` use the local model. See [the evaluation guide](evals/README.md).
- Shared API/worker Python project, versioned migration, deterministic provider fakes, private local blob adapter, synthetic PDF/page-locator and workspace-filtered pgvector spikes, and CI configuration.

**M1 implementation and local acceptance are complete, with hosted identity kept provider-neutral by user decision. M0 hosted choices/spike limits and the remaining product milestones stay open.** M2 implementation and local acceptance are complete for bounded synthetic text/PDF capture, lexical research and source versioning; see [M2 acceptance](docs/18-m2-acceptance.md). Hosted generation, broad answer-support acceptance, export archives, account erasure, backup restore replay, dark theme, and hosted deployment are not implemented. Keep local mode restricted to synthetic data and the licensed public evaluation fixtures. See [M1 acceptance and identity operations](docs/17-m1-acceptance.md), [ADR 0008](decisions/0008-provider-neutral-identity.md), and [the build status](docs/16-build-status.md).

Existing local checkouts must run `make parser-build migrate` and restart API/worker processes. The worker backfills keyword indexes for readable sources and current notes. Docker Desktop (Linux containers with cgroup v2 and default seccomp) must remain running. The parser image build downloads only its pinned runtime/dependency; extraction has no network access.

### Optional local meaning search

After `make setup` (or `make migrate` on an existing checkout):

```sh
make semantic-setup         # install optional dependencies and download the pinned ~65 MiB model
make dev-semantic           # start API + worker with local meaning indexing enabled
```

At `/search`, choose **Words & meaning** or **Meaning**. The worker embeds current saved notes/readable sources in resumable batches. Keyword results stay available during indexing or model failure; the screen labels the effective mode and pending work. Nothing is sent to a hosted model. Ordinary `make dev` keeps meaning search off unless `FIELDNOTES_EMBEDDING_BACKEND=local` is configured for both API and worker. `make embeddings-retry` resets exhausted local embedding attempts. See [ADR 0016](decisions/0016-local-hybrid-search.md) for profiles, deadlines and limitations.

Meaning indexing status is available in Search → Meaning index status, with manual refresh and a bounded retry for exhausted current-model work. Source list/reader readiness refers to the active reader generation. Start the shared worker to process queued work; an accepted retry means queued, not completed. The status screen does not invoke the embedding model.

**M3 implementation and local acceptance are complete for the user-selected scope:** Codex source/context review and deployment on this machine. The fixed public sample meets Recall@10 0.860; all 112 reference vectors match, and real asset-profile switching/rollback/erasure pass. The built Node/Caddy/API/worker deployment retains 30/30 hybrid requests at p95 942 ms through the gateway. Agent review is explicitly not independent human adjudication; broader user/domain, full-scale real-model and hosted/private-beta validation remain M5 gates. See [M3 acceptance](docs/19-m3-acceptance.md) and [the reviewed evidence](evals/public/agent-review.json).

For the built local deployment, open **http://localhost:5183/library**. On an existing checkout with Caddy, use `make local-deploy-setup`, then `make local-deploy`. It has a separate persistent database and private originals; the development app remains at `http://127.0.0.1:5180`. See [local deployment commands and restart behavior](docs/20-local-deployment.md).

### Optional local answer workflow

The built deployment now defaults to **Groq** without local model files. The user requested removal of Qwen and BGE weights; local meaning search is off and semantic/hybrid requests visibly fall back to keywords. Optional local model adapters remain in the code but require deliberate reinstallation and `FIELDNOTES_LOCAL_ANSWER_BACKEND=local make local-deploy`. Historical experiments and setup are documented in [local generation](docs/21-local-generation.md).

Populate the running built app with a coherent fictional library using `make showcase`, or `make showcase-answers` to also request three genuine Groq examples. See [the showcase tour and data boundaries](examples/showcase/README.md). Existing material is preserved.

The optional historical application adapter uses the pinned local Qwen model after explicit `make generation-setup`, with `make generation-serve` kept running in another terminal. Restart the API/worker after migration/setup. The model generates experimental drafts from manually selected or automatically retrieved pinned passages; no content goes to a paid/external provider. Citation/quote checks do not establish claim support. See [local generation setup, limits and privacy](docs/21-local-generation.md).

Default development keeps generation off. Use `FIELDNOTES_ANSWER_BACKEND=ollama make dev` for the installed local model or `FIELDNOTES_ANSWER_BACKEND=fake make dev` for the always-abstaining test workflow; API and worker must share the setting. Reading/search remain useful during model failure.

### Checks

```sh
make check                 # formatting, lint, types, PostgreSQL tests, retrieval eval, docs, build
bunx playwright install chromium
make eval-retrieval        # disposable local DB; 50 synthetic keyword questions; no models
make bench-retrieval       # optional 100,000-chunk synthetic DB/API probe; test vectors
make bench-retrieval-load  # same corpus, concurrent readers + editor; test vectors
make bench-inference-load # optional real local model + loopback HTTP + background indexing
make validate-model-parity # optional reference comparison; same pinned model required
make semantic-stage-fp32   # optional second real asset download, separate immutable root
make validate-profile-migration # optional real profile switch/rollback/erasure check
# Optional sanitized keyword plans after measurements: see evals/README.md (--plans)
make eval-retrieval-stress # 95 documents / 70 questions; keyword regression gate; no models
make eval-retrieval-public # licensed public docs / 50 questions; labels await independent review
make eval-hybrid-public    # same public sample; optional real local model
make eval-semantic-public  # vector-only comparison on the fixed public sample
make e2e                   # dedicated test DB; local :8001/:5181 and OIDC :9191/:8002/:5182
# Focus a browser iteration while retaining isolated fixture setup:
sh scripts/e2e.sh tests/e2e/search.spec.ts --project chromium
make worker-check          # database, local parser image and isolation-runtime readiness
make worker-once           # attempt cleanup, source processing, source index and note index
make sweep-blobs           # reclaim unattached source originals older than 24 hours
```

The dedicated `fieldnotes_test` database isolates tests from development notes. Browser runs reset and reseed only their fixed synthetic workspace content in that test database. Browser tests use synthetic fixtures, with traces disabled and no screenshot artifact uploads. `make test` runs the real PostgreSQL integration suite; `make format`, `make lint`, `make typecheck`, and `make build` run individual checks. No paid live evaluation is present; real local model evaluation is an explicit opt-in command. The first M3 slice now measures a fifty-question synthetic keyword baseline against real PostgreSQL; the additional local-model runs measure semantic/hybrid ranking on that same tiny corpus, without establishing representative-corpus acceptance. The hash-based fake-adapter spike remains a transport check.

Configuration defaults work for local development. API and worker must share the same `FIELDNOTES_BLOB_ROOT` (default repository `.data/source-blobs`). Browser fixtures use a separate `.data/e2e-source-blobs` root. Optional overrides belong in `services/api/.env`; use the root `.env.example` as a template. Set migration credentials through `FIELDNOTES_MIGRATION_URL` in the shell, never frontend configuration. A hosted origin, identity provider, data region, private object storage, ingress/proxy, and backup policy must be selected and tested before production. Local database passwords in Compose are explicitly disposable local credentials.

## Specification reading order

1. Read [the product specification](docs/01-product.md).
2. Review the selected **Option B** in [the tech-stack guide](docs/02-tech-stack-options.md).
3. Read the accepted [stack decision](decisions/0001-tech-stack.md) and resolve the remaining bootstrap choices in [DECISIONS.md](DECISIONS.md).
4. Read [architecture](docs/04-architecture.md), [the data model](docs/05-data-model.md), and [security](docs/09-security-privacy.md) before bootstrapping.
5. Begin with milestone M0 in [the implementation plan](docs/12-implementation-plan.md). Ship the first non-AI capture-to-search workflow before adding generation.

**Selected stack: Option B — SvelteKit + TypeScript frontend, FastAPI backend, Python worker, PostgreSQL + pgvector, and private object storage.** The user accepted this direction on 2026-10-16. The comparison retains the alternatives for context; it no longer represents an open framework decision.

## Documents

| Document                                                               | Purpose                                                                          |
| ---------------------------------------------------------------------- | -------------------------------------------------------------------------------- |
| [01 Product](docs/01-product.md)                                       | Users, scope, requirements, limits, acceptance criteria                          |
| [02 Tech stack options](docs/02-tech-stack-options.md)                 | Five complete alternatives, tradeoffs, deployment choices, decision worksheet    |
| [03 UX and interaction](docs/03-ux-and-interaction.md)                 | Screens, flows, visual system, accessibility, failure states                     |
| [04 Architecture](docs/04-architecture.md)                             | Boundaries, job flow, consistency, tenancy, caching, local-first variation       |
| [05 Data model](docs/05-data-model.md)                                 | Entities, constraints, indexing, versioning, deletion, migrations                |
| [06 Ingestion](docs/06-ingestion.md)                                   | Uploads, fetching, extraction, chunking, retries, publication protocol           |
| [07 Retrieval and AI](docs/07-retrieval-and-ai.md)                     | Hybrid retrieval, evidence, citations, prompts, degradation, provider boundaries |
| [08 API contracts](docs/08-api-contracts.md)                           | Endpoints, request/response examples, errors, concurrency, event semantics       |
| [09 Security and privacy](docs/09-security-privacy.md)                 | Threat model, isolation, unsafe files/URLs, AI risks, retention                  |
| [10 Testing and evaluation](docs/10-testing-and-evaluation.md)         | Test pyramid, adversarial cases, retrieval evaluation, launch gates              |
| [11 Operations](docs/11-operations.md)                                 | Environments, deployment, monitoring, incidents, costs, recovery                 |
| [12 Implementation plan](docs/12-implementation-plan.md)               | Ordered milestones, work items, definition of done                               |
| [13 Repository and engineering](docs/13-repository-and-engineering.md) | Stack-specific layouts, coding practices, CI, handoff                            |
| [14 Risks and future scope](docs/14-risks-and-future-scope.md)         | Risks, choices still open, expansion triggers                                    |
| [15 Sources](docs/15-sources.md)                                       | Official references and what to recheck before implementation                    |
| [Decisions](DECISIONS.md)                                              | Current choices and assumptions                                                  |
| [Agent instructions](AGENTS.md)                                        | Portable instructions for a coding agent in the new repository                   |
| [Examples](examples/README.md)                                         | Synthetic sources and evaluation cases; no personal data                         |

## Check the planning package

```sh
python3 scripts/validate_docs.py
```

Python 3.9 or newer is sufficient; the validator has no third-party dependencies. It checks portable links, document code fences, and synthetic fixture integrity. It does not run an application or an AI evaluation.

## How to interpret the specifications

“Must” identifies a required invariant or release gate. “Proposed” identifies an initial design that can change through a recorded decision. Numerical budgets are engineering targets for an initial private beta, not measured results or provider guarantees. Features labeled later are outside the first release.

The primary reference architecture is a hosted, private workspace. Option E changes storage, authorization, and distribution assumptions; follow its explicit adaptation notes rather than applying server policies to a desktop application.

Framework versions, provider prices, model IDs, authentication vendors, and hosting plans are deliberately not pinned in a planning document. At bootstrap, select supported versions, verify compatibility in current official documentation, commit lockfiles, and record the choices. Option B is selected; exact versions, authentication integration, deployment region, and AI providers remain to be chosen during their documented milestones.

Optional Groq drafts are available through an explicit external backend, with server-only credentials and external-processing consent. Use a rotated key and [the Groq setup guide](docs/22-groq-generation.md); ordinary local startup and installed Qwen models are preserved. Live synthetic connectivity and lifecycle checks pass; broader answer-quality qualification remains pending.

The [full Groq tuning benchmark](evals/answers/groq-tuning/README.md) passes factual support and abstention but fails answer/comparison completeness. Current Groq is not yet a qualified replacement for the local answer models; no model assets were removed.

The [comparison prompt follow-up](evals/answers/groq-v4-tuning/README.md) completed three further twenty-case trials. Coverage improved, but none passes all existing quality gates; the active Groq profile remains v1 and M4 stays open.

The [Gemini key evaluation](evals/answers/gemini-tuning/README.md) confirms authentication, but Flash 3.8 was unavailable and the twenty-case Flash-Lite trial fails quality gates. The user confirmed a free-tier account; testing used only synthetic text. Gemini is not an application backend, and the current app/model selections remain unchanged.

The planned local functional workflows are delivered within documented limits. Hosted/private-beta release, verified backup/restore operations and broader AI quality validation remain separate work; no production-readiness claim follows from functional completion.
