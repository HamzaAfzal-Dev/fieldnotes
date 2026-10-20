# Fictional research library

This local-only showcase adds three connected collections: Reading & learning, Reliable software, and Cooler streets. All participants, organizations, measurements and findings are fictional. These files are original demonstration material, not copies of published research.

Start the built app at `http://localhost:5183/library`, then run:

```sh
make showcase
# Optional: explicitly consent to up to three real Groq requests with fictional evidence only.
make showcase-answers
```

On the password-protected build, run these commands in a terminal: they prompt for the owner email and password without displaying the password. They refuse noninteractive password input and never use the owner setup link as a bypass. Unprotected development fixtures use the old loopback-only local login. All changes use ordinary authorized APIs. They preserve existing notes/sources, merge organization assignments, use stable idempotency keys and avoid overwriting note edits. The fixed target is the built local database; no hosted URL or secret is accepted as an argument. Deleted showcase items are not silently restored. If interrupted, rerun after the worker recovers; failures do not reset data or quotas.

The library includes twelve sources (ten Markdown and two PDF), thirteen authored notes including a tour, three collections, eight tags, twelve source quotations attached to notes, twelve source-to-note connections, six note connections and six source connections. One source publishes a second original after the quotation is attached, so reader history demonstrates immutable provenance. Source text, editable commentary and authored interpretations remain separate.

`--answers` selects indexed passages and requests three genuine Groq answers using normal workspace budgets and saved-run/citation handling. It never fabricates completed model output or uses a deterministic fake as a hosted answer. Existing source-scoped no-match examples from initial setup remain visible as honest insufficient-evidence results; keyword fallback may not find a match for an entire natural-language question. Try short searches such as `lease`, `shade`, `recall` and `quotation`, then select passages when asking a question.

The user requested removal of local models. The built deployment now defaults to Groq with local embeddings off. Approximately 8.65 GiB of Qwen/BGE weights and project model profiles were removed from this machine, and the project Ollama daemon was stopped. Ollama itself and the optional local adapters remain installed as software; no model setup is invoked by ordinary built startup. Meaning/hybrid search labels its keyword fallback until an online embedding integration is implemented. Groq generation does not provide embeddings in the current application.

Export/erasure controls remain available in Settings. Loading this library does not request erasure, close the account, change quotas or remove pre-existing content. Downloaded exports and external provider retention keep their existing limits. This showcase is not a model-quality qualification.
