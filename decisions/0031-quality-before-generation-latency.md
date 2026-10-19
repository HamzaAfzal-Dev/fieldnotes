# ADR 0031 — Evaluate completion and evidence quality without a one-minute gate

Status: User-directed local experiment; no model promotion or M4 acceptance.

## Decision

The user explicitly accepts slow local generation and requests measuring how long Qwen3 8B needs instead of rejecting it at sixty seconds. Record generation latency as an observation, not an answer-quality acceptance gate. Evidence support, complete comparisons, correct abstention, opt-in consent, cancellation, budgets and deletion fences remain requirements.

Give the isolated candidate evaluator an explicit `--timeout-seconds` option, up to 3,600 seconds per call as a stalled-request guard. The inference transport and owning child must both allow that duration. Bind the selected guard into the recorded provider profile and resume identity. Keep the same pinned model, evidence, prompts, context/output caps and decoding settings. Do not overwrite the earlier one-minute failures or resume them with a changed configuration.

Only trusted offline candidate commands can select this override. The application's settings, job leases and exposed provider remain unchanged while its replacement model is unqualified. A working long-running model will need an explicit application profile and appropriate durable lease handling before deployment; changing a watchdog alone does not establish an integrated feature.

## Trial conditions

The first extended call uses the original synthetic Q01 packet and no private application data. Concurrent PostgreSQL checks suffered connection closures during the memory-heavy call. Those checks must be rerun after inference, rather than treated as product regressions or a successful concurrent-load result. The project's own built application is temporarily stopped to reduce competition during the isolated trial and must be restored afterward. No unrelated application is stopped and no additional model download is needed.

Retain measured completion time and the actual validated answer if returned. If it fails for another reason, report that reason separately from latency. A single supported answer does not establish the comparison, abstention or fresh-holdout quality gates.

## Observed outcome

The default-cache/schema call did not finish before the operator cancelled it at 1,602.862 seconds after observing memory pressure and database connection closures. A separately owned q8_0/Flash Attention schema call was cancelled at 434.534 seconds to investigate decoding. Neither cancellation exhausted the extended guard, and neither measures eventual completion time.

The q8_0/Flash Attention **JSON-format** call completed at **676.678 seconds**, with 808 measured input tokens and 82 output tokens. Existing schema/citation/exact-quote validation passed. Manual agent source review supports its actual Q01 retention claim and quotation. [The retained evidence](../evals/answers/model-8b-tuning/README.md) records settings and experimental identities separately; changed cache/format and differing run conditions prevent attributing completion solely to the longer deadline. Comparison, abstention, full tuning, concurrent application operation and fresh holdout acceptance remain untested for this combination.

The [reproducible Mac-only probe](../evals/answers/model-8b-tuning/runtime_probe.py) owns its loopback daemon, records only synthetic evidence/results and content-free runtime observations, refuses to overwrite an existing observation, supports a cancellation file and stops the daemon after inference. JSON output is an explicit trusted candidate-only diagnostic choice; final Pydantic, citation and quotation validation is retained. [Ollama's cache guidance](https://docs.ollama.com/faq#how-can-i-set-the-quantization-type-for-the-kv-cache) documents the memory/precision tradeoff; a cache change requires actual quality review.
