# Official sources and implementation verification

These primary references informed technology capabilities and specific engineering cautions. The Fieldnotes product scope, architecture, limits, and performance targets are proposed designs. They are not claims that an external framework implements the application requirements automatically.

References were consulted while preparing this package. Recheck the selected framework/provider versions at bootstrap; documentation URLs and defaults may evolve.

| Source                                                                                                                               | Relevant fact or use                                                           |
| ------------------------------------------------------------------------------------------------------------------------------------ | ------------------------------------------------------------------------------ |
| [SvelteKit Node adapter](https://svelte.dev/docs/kit/adapter-node)                                                                   | Standalone Node deployment; use configuration for the selected SvelteKit major |
| [FastAPI background tasks](https://fastapi.tiangolo.com/tutorial/background-tasks/)                                                  | Small in-process post-response work differs from durable heavy ingestion       |
| [FastAPI containers](https://fastapi.tiangolo.com/deployment/docker/)                                                                | Container/process deployment choices depend on the operating environment       |
| [PostgreSQL full-text search](https://www.postgresql.org/docs/current/textsearch.html)                                               | Native text-search parsing, ranking, and indexes                               |
| [PostgreSQL row security](https://www.postgresql.org/docs/current/ddl-rowsecurity.html)                                              | Policy enforcement and privileged/owner-role caveats                           |
| [pgvector](https://github.com/pgvector/pgvector)                                                                                     | Vector types/indexes, exact/approximate search, filtering and iterative scans  |
| [Next.js data security](https://nextjs.org/docs/app/guides/data-security)                                                            | Server-side data handling and authorization considerations                     |
| [Django deployment checklist](https://docs.djangoproject.com/en/5.2/howto/deployment/checklist/)                                     | Production settings checklist; use the release selected at bootstrap           |
| [Tauri capabilities](https://v2.tauri.app/security/capabilities/)                                                                    | Desktop command/capability boundaries                                          |
| [SQLite FTS5](https://www.sqlite.org/fts5.html)                                                                                      | Local full-text indexing option                                                |
| [OWASP SSRF prevention](https://cheatsheetseries.owasp.org/cheatsheets/Server_Side_Request_Forgery_Prevention_Cheat_Sheet.html)      | Destination validation and network/application defenses                        |
| [OWASP prompt-injection prevention](https://cheatsheetseries.owasp.org/cheatsheets/LLM_Prompt_Injection_Prevention_Cheat_Sheet.html) | Layered handling of untrusted model inputs and outputs                         |
| [WCAG 2.2](https://www.w3.org/TR/WCAG22/)                                                                                            | Accessibility criteria and conformance target                                  |

## Verify when the stack is selected

- Supported runtime/framework versions, security advisories, and deployment adapter compatibility.
- PostgreSQL extension version and available vector dimensionality/index/operator support.
- ORM migration and raw-query support for composite references, row security, and vector queries.
- Editor/parser maintenance, licensing, security posture, and fidelity on the actual corpus.
- Selected model identity, context/input limits, tokenization, embedding dimensions, batching/rate limits, and current prices.
- Provider data retention/training settings, processing region, deletion controls, and available usage accounting.
- Authentication session/CSRF configuration and trusted reverse-proxy settings.
- Hosting worker timeouts, egress behavior, private storage, backup retention, restoration, and export costs.

No paid product, specific model, or cloud hosting plan is selected by this package. Cost decisions require the actual current pricing and expected workload, not an assumed free tier.
