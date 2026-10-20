# Optional Groq draft generation

Current access update: the built deployment requires password sign-in, invitation-based accounts and a personal Groq key in Settings. The original synthetic local-login/shared-key instructions below apply only to historical/development fixtures; see [current setup and isolation](24-password-access.md).

Groq is an experimental external provider option using `openai/gpt-oss-120b`. It reuses Fieldnotes' saved runs, evidence, consent, budgets, cancellation and deletion fences. Local Qwen models remain installed. M4 remains open; no live quality claim follows from installing this adapter. [ADR 0035](../decisions/0035-optional-groq-draft-provider.md) records the decision.

## Configure a replacement key locally

Revoke any credential pasted into chat and create a replacement in [Groq's key console](https://console.groq.com/keys). Save the replacement using a local editor in `.data/groq-api-key`, one line without quotes. Do not paste it into chat, a shell command, a browser form or documentation. The prepared private file is ignored by git and must have mode 0600:

```sh
chmod 600 .data/groq-api-key
```

Fieldnotes checks file availability/permissions without exposing the credential. Missing/empty/permissive files disable Groq admission. The server-only `FIELDNOTES_GROQ_API_KEY` environment variable is also supported for development; it is excluded from Settings serialization and repr. The built deployment intentionally uses the private file and does not inherit that development variable.

Review your organization's [Groq Data Controls](https://console.groq.com/docs/your-data), model permissions, spend limits and available quota. Fieldnotes cannot verify ZDR or promise that a free tier covers a run. Its application token quota bounds calls; it is not a provider billing reconciliation or currency cap.

## Run the built app

Stop the existing local deployment with Ctrl+C before starting another on the same ports. Build the current frontend once, then explicitly select the provider:

```sh
make build
make local-deploy-groq
```

Open **http://localhost:5183/answers**. The page names Groq, the model, data sent externally and retention, and requires fresh unchecked consent. If the key is unavailable, generation stays disabled. Keep ordinary notes, reader and search usable during provider failures. No external call is made until an admitted nonempty-evidence run is processed.

Return to local generation by stopping the Groq deployment and running:

```sh
make generation-models-serve # only if the owned service is not already running
make local-deploy
```

The current implementation advertises one backend per server. Local mode retains the 4B/8B selector; Groq mode advertises the single fixed hosted model. There is no automatic local-to-cloud fallback, combined provider selector or model-driven routing. Saving the key does not automatically activate Groq. Existing stored answers retain their original model and external/local processing label.

For API/worker development, apply the same configuration to both processes:

```sh
FIELDNOTES_ANSWER_BACKEND=groq FIELDNOTES_ANSWER_MODELS='' FIELDNOTES_ANSWER_MODEL=qwen3:1.7b make dev
```

The legacy local-model field above is ignored by the Groq adapter; the hosted model is fixed server-side to `openai/gpt-oss-120b`. Do not use `FIELDNOTES_ANSWER_MODEL` to request arbitrary hosted models or URLs. The provider remains local/test only and is rejected in production configuration until broader release gates are satisfied.

## Privacy, accounting and failure behavior

Only the question, passage titles, origin type and bounded evidence text enter provider context; internal IDs, database/session credentials and the rest of the library do not. Groq receives these texts via its fixed HTTPS chat-completions endpoint. It can retain content for reliability/abuse monitoring for up to thirty days under default controls; customers may enable ZDR. Retained customer data is stored in the US. Fieldnotes cannot verify account settings or retract data from a completed provider request when a local source is deleted. See [Groq's policy](https://console.groq.com/docs/your-data).

Requests use strict JSON schema, no tools, no redirects, no environment proxy, no streaming, and no automatic HTTP retries. The existing user-enabled bounded repair can make one more call only for completed invalid output with verified usage. Refusals, truncation and malformed output never publish prose. Missing/invalid credentials, rate limits, service errors and transport failures produce generic errors without retaining upstream error bodies. A cancellation closes the local connection but cannot guarantee upstream computation/billing stopped.

The application retains its 8,192-token context cap, daily request/token limits and timeout. Completion usage includes provider-reported reasoning tokens; the request uses low reasoning effort and does not publish reasoning. Actual prompt/completion usage is recorded when verifiable; possibly attempted work with unknown usage is charged conservatively to the reserved bound. No paid-provider error is automatically retried or silently routed to another model. The Groq model is a mutable hosted alias, so stored runs have a model name and profile identity but no reproducible model-weight digest.

Ordinary tests use deterministic HTTP responses and actual PostgreSQL publication boundaries, never the exposed credential. With a locally configured credential, three synthetic transport calls, a source-scoped built-browser call, and an isolated recovery/durability/deletion witness have completed. The phrase-extraction witness abstained and the comparison smoke omitted required reasons/status, so these results do not grant semantic acceptance. [Retained observations](../evals/answers/groq-smoke/README.md) distinguish transport success from quality gaps. A future run of an already-consumed corpus is a regression comparison, not a fresh acceptance claim.

## Full tuning result

The [twenty-case Groq benchmark](../evals/answers/groq-tuning/README.md) is complete. Current drafts preserve all nineteen emitted claims and six factual limitations and correctly abstain on all six no-answer cases, but only 11/14 answers and 1/4 comparisons retain all required facets. The unchanged 90% answer-coverage and 100% comparison gates therefore fail. Groq is a fast usable experimental backend, **not yet a qualified local answer-model replacement**. Local 4B/8B and the separate meaning-search embedding assets remain installed. This task changed no application/provider behavior. Next work is comparison-completeness remediation on seen tuning data, followed by fresh acceptance only after tuning passes. `make eval-groq-tuning-check` verifies the retained result offline; the explicit `make eval-groq-tuning-gate` remains nonzero.


## Versioned comparison prompt trials

Three isolated profiles tested explicit completeness instructions and then nullable source-context fields against all twenty original tuning questions. [The results](../evals/answers/groq-v4-tuning/README.md) improve coverage to 13/14 answers and 3/4 comparisons, but the latest version invents adoption status and causal motivation, leaving only 17/19 fully supported claims. All three fail the unchanged gates. The active profile remains `groq-evidence-draft-v1`; no new UI selection, model removal or fresh acceptance follows. `make eval-groq-prompt-trials-check` verifies every retained candidate offline. [ADR 0036](../decisions/0036-groq-comparison-prompt-trials.md) records the version/consent boundaries and rejected promotion.
