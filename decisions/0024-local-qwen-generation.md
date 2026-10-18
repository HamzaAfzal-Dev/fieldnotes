# ADR 0024 — Bounded local Qwen generation

Status: accepted for experimental synthetic/licensed-public local use, 2026-10-18.

## Selected integration

The next M4 task replaces constant fake abstention with an optional real model, without requiring a paid account or sending research content off this machine. Use installed Ollama **0.40.4**, the existing HTTPX/Pydantic adapters and the shared worker. Select `qwen3:1.7b`, whose installed manifest SHA-256 is `8f68893c685c3ddff2aa3fffce2aa60a30bb2da65ca488b61fff134a4d1730e7`. The ~1.4 GB quantized model is a bounded first integration on this Apple M1 / 8 GiB machine, not a claim that it is the best model or has passed research-answer quality acceptance. The [model library](https://ollama.com/library/qwen3:1.7b) and [upstream Apache-2.0 model card](https://huggingface.co/Qwen/Qwen3-1.7B) identify the model and license.

Normal development keeps generation off; CI retains deterministic fakes. `answer_backend=ollama` is explicit for development. The built local deployment selects it only after explicit generation setup has installed a matching profile. Both fake and this experimental adapter remain rejected in production. No hosted generation provider, paid token price, cloud region or external retention agreement is selected.

## Transport and reproducibility

A separate foreground `make generation-serve` process owns Ollama on **127.0.0.1:11435**, using ignored `.data/generation-models`. It sets `OLLAMA_NO_CLOUD=1`, clears inherited Ollama settings, limits parallel inference/loaded models/queue to one, disables debug capture and discards server output. It does not install a login-time service. The ordinary application can start and keep notes/search working when generation is unavailable; generation jobs fail safely.

The adapter uses only fixed loopback `/api/version`, `/api/tags` and `/api/generate`, without proxy-environment trust, redirects, tools, web search or user-supplied endpoints/model IDs. Runtime version and model manifest must match before and after inference. A run's provider identity binds runtime, manifest, raw-prompt protocol, context window, output cap and deadline. The browser submits the displayed provider identity with consent; an absent/mismatched real-provider identity returns `409 answer_provider_changed` before admission. An accepted exact retry still returns the same run. This prevents an old fake-provider notice from authorizing real generation after an operator changes settings.

Follow the [native generation API](https://docs.ollama.com/api/generate) and [structured output contract](https://docs.ollama.com/capabilities/structured-outputs). Send a bounded JSON schema and a fixed raw Qwen ChatML prompt with thinking disabled. Only question, citation IDs, typed origin, title and selected text enter model context; URLs/locators/other workspace material are excluded. Literal angle brackets in untrusted JSON strings are escaped before wrapping, avoiding injected chat-control delimiters. This is a defense layer, not a prompt-injection or semantic-support guarantee.

## Token accounting, deadlines and cancellation

Use an 8,192-token context and a configurable 128–1,500 output-token cap (default 768). For this pinned byte-level Qwen tokenizer, UTF-8 bytes of the complete raw prompt plus an eight-token margin conservatively bound input tokens. `raw=true` prevents an additional hidden chat template. Reject input-bound plus maximum output beyond the window; do not silently truncate selected evidence. Reserve that input upper bound plus maximum output atomically before queueing.

Migration `0014` labels every run's units as `test_bytes` or `tokens`, records model name/digest and nullable input/output token counts, and preserves prior fake accounting as bytes. Daily request count spans both kinds; real daily tokens (default 20,000) and fake bytes have separate sums/limits. Successful local usage comes from validated positive integer `prompt_eval_count`/`eval_count`, bounded against admission, and unused reservation is released. Known usage is retained even if citation/schema validation fails; unknown running failures/cancellation/expiry conservatively consume the reservation and are labeled estimated. Local inference has no API-provider fee; local hardware/electricity are not priced. These fields do not implement paid-provider billing reconciliation.

A dedicated inference child has a hard wall deadline (default 60 seconds, configurable 5–90), including import, model checks and HTTP. The parent polls the authoritative run/lease and closes/reaps the child on cancellation, deletion or revocation. The existing 120-second lease/publication fence prevents late results. Closing the HTTP connection does not prove every GPU operation stopped immediately; unknown usage is conservatively charged and no automatic retry is issued. Truncation, unexpected thinking, usage/model/runtime mismatch, oversized response, malformed output or invalid citations/quotes fail without publishing prose. Bounded repair remains the next recovery task.

## Privacy and presentation

[Ollama's documented local-only mode](https://docs.ollama.com/faq#does-ollama-send-my-prompts-and-answers-back-to-ollamacom) keeps local inference separate from cloud features. Our owned server disables cloud features, stores only model assets in its configured root, accepts no tool instructions and is not exposed by Caddy. No interactive Ollama chat history is created. Prompts/responses are held in request/pipe memory, not application diagnostic files; `keep_alive=0` requests model unload after each call. This is not a physical RAM/swap erasure guarantee. Application questions and validated drafts remain private durable records until the existing deletion/revocation rules clear them; no generated text is inserted into authored notes.

The UI distinguishes a local AI draft from a deterministic test, displays token usage/estimated charges, and links exact evidence. Every real run has `support_state=not_evaluated`: citation IDs and exact quotations are checked, but claim support is not established. Unsupported-question and injected-instruction smoke examples are diagnostics, not broad grounding/abstention or adversarial acceptance.

## Validation and remaining M4 work

Ordinary tests simulate model HTTP and inference children; no model download or inference is required in CI. They cover identity pinning, request minimization, raw control-token escaping, output/usage bounds, deadline/cancellation cleanup, separate accounting, provider consent and lifecycle fences against PostgreSQL. The opt-in `make validate-generation` uses three fixed synthetic examples and records only fixture/claim hashes, observed statuses, token counts and timing. The compiled-deployment browser workflow additionally creates its own synthetic evidence, generates a real cited draft with the durable worker, checks measured usage, reloads it and deletes the fixture.

Broader source/workspace retrieval, bounded repair/recovery, claim-support/disagreement/negative-case evaluation and final M4 acceptance remain open. A paid or remotely hosted adapter requires its own authorization, region/retention notice, token pricing and billing reconciliation; this local integration does not approve external processing.
