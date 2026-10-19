# ADR 0032 — Selectable local answer models

Status: Accepted by the user on 2026-10-19; experimental local use only.

## Decision

The user requested Qwen3.5 4B alongside the retained Qwen3 8B, with a model choice in the application. This supersedes the earlier restriction keeping candidates out of the application. It does not grant M4 answer-quality acceptance.

Use a fixed server catalog, never arbitrary client tags, URLs or runtime options. Pin Ollama 0.40.4 and each manifest: Qwen3.5 4B `d8b0f5e9760cd1682034f292d7ef72ec46f432149be0df7574bf2d6e92e38c04` (llamacpp GGUF), inside tag manifest list `492e37dc69072c5a189a0cf21d32d844c983d599e4553a1e4d2ebd3f6b1299e2`; The tag listing reports the default MLX child `7f3251fa6878a78a606bcb3c074283306e5ad2ea411a7774a9dd98a4bc7f2d13`, even for an explicit GGUF request. Verify that listing identity and the explicitly selected runnable GGUF child through `/api/show` before and after generation. The unused default MLX weights are not required. Qwen3 8B `500a1f067a9f782620b40bee6f7b0c89e17ae61f686b92c24933e4ca4b2b8b41` (ggml). Qwen3.5's official text-only, nonthinking ChatML suffix matches the existing renderer. No image input, tools or external calls are added.

The new profile binds tag, manifest, runtime, rendered system policy, context, output cap, deadline, repair policy, runner, JSON output and the owned service's q8_0 cache/Flash Attention settings. Final schema, citations, quotations and measured usage are still validated. Cache quantization can affect output quality; no equivalence with historical f16/schema runs is claimed. Historical adapters and retained evaluations keep their existing identities.

`make generation-models-setup` explicitly installs/verifies both pinned models without removing existing assets and writes a separate installation descriptor. `make generation-models-serve` owns the loopback-only service and fixes its runtime settings. It refuses an existing listener. The built deployment recognizes only the exact descriptor, defaults to Qwen3.5 4B, and advertises both choices. No login service is installed. Ordinary development and CI retain their off/fake defaults.

## Durable selection and long runs

The browser submits the selected opaque `provider_id`, resets consent on selection changes, and locks uncertain request payloads for exact retries. The server resolves only advertised operator-allowlisted profiles. Each accepted run persists its selected profile/model/digest; worker execution resolves that saved identity independently of the current default. Removed or changed profiles fail rather than fall back. Explicit recovery uses fresh consent and may choose an advertised model, retaining the parent's immutable evidence and existing usage.

The application accepts a configurable 5–3,600 second stalled-run guard; this machine uses 3,600. This is an operational guard, not a latency quality threshold. The lease lasts at least the run deadline plus thirty seconds. The child watchdog, cancellation polling, deletion/revocation fences, final lease/token validation, budgets and no ambiguous automatic retries remain. Optional repair shares the original deadline. One model is loaded at a time; the single worker can delay other queued work during inference. Reading and editing do not require inference.

## Validation and limits

Ordinary PostgreSQL tests exercise both selections, persisted identities despite default changes, bounded accounting, long leases, cancellation, deletion, lease expiry and removed-profile failure. Synthetic HTTP tests bind each selected manifest and runner. Browser checks cover accessible desktop/mobile controls, consent reset and selected request identity. Live observations are recorded separately in the local generation guide; deterministic checks are not evidence of model quality. Full tuning, semantic-support acceptance and a fresh holdout remain open.

Sources: [official Qwen3.5 model](https://ollama.com/library/qwen3.5:4b), [Qwen text/chat template](https://huggingface.co/Qwen/Qwen3.5-4B/blob/main/chat_template.jinja), [Ollama runtime API](https://github.com/ollama/ollama/blob/v0.40.4/api/types.go), [cache settings](https://docs.ollama.com/faq).
