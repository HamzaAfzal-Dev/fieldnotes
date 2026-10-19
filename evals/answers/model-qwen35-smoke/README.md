# Qwen3.5 4B: initial local application smoke

On 2026-10-19 the user requested `qwen3.5:4b`, retained `qwen3:8b`, and application model selection. [ADR 0032](../../../decisions/0032-selectable-local-answer-models.md) records the fixed profiles, per-run consent and long-run guards. This is a small source-reviewed smoke, **not M4 answer-quality acceptance**. No fresh holdout was created or consumed.

## Observed results

All three frozen tuning packets passed schema/citation/quotation validation and manual source-context review by the authoring Codex agent:

| Case | Behavior | Elapsed | Measured input/output tokens |
| --- | --- | --- | --- |
| Q01 | Seven days after ingestion, with audit-record and deletion-latency qualifications | 18.234 s | 818 / 75 |
| Q27 | Separate seven-day and thirty-day recommendations, their reasons, unadopted status and missing measurements | 19.171 s | 860 / 107 |
| Q36 | Correct abstention: project lead home address absent from this packet | 9.807 s | 816 / 30 |

[run.json](run.json) retains exact packets, profile and output hashes, measured usage and reservations. [review.json](review.json) binds that run and every reviewed claim to its supplied evidence. This is author review, not independent human adjudication. Three cases do not establish category-wide quality, robustness or full tuning/holdout acceptance.

Through the actual built UI, same-origin API, PostgreSQL and durable worker, the supported direct question completed in **19.259 s** and the absent-cost question correctly abstained in **14.059 s**. [The direct observation](ui-direct.json), [the absent-cost observation](ui-absent.json) and [their source review](ui-review.json) preserve the results. UI wall time includes submission, worker scheduling, polling and reload; it is not pure model decoding time. **The UI direct response repeats the same supported claim twice.** This quality issue is retained rather than normalized away.

Four built workflows passed: authenticated save/index/evidence, real opt-in direct answer and abstention, real source-scoped retrieval/generation, and explicit recovery from the original pinned evidence. Recovery was rerun after updating the browser locator for the new model-named consent label. An initial overlapping browser launch and the outdated-locator run were interrupted; their own synthetic fixtures were deleted through authenticated revision-checked API calls, and usage was preserved. Ordinary browser tests separately cover consent reset, selected request identity, desktop/mobile layout and accessibility. Neither deterministic tests nor this small live sample replace the remaining M4 evaluation.

The 8 GiB machine remained available at its loopback gateway during these 4B calls. This is not a load/capacity qualification. The previous 8B observation took 676.678 s under its separate protocol; these are different models and packets/runtimes, not a controlled speed comparison. The 8B assets are retained, selectable and unchanged; a new full 8B application completion was not attempted here.

## Runtime and reproduction

The selected Qwen3.5 runnable GGUF manifest is `d8b0f5e9760cd1682034f292d7ef72ec46f432149be0df7574bf2d6e92e38c04`, with Ollama 0.40.4 and explicit `llamacpp` selection. The tag listing reports its default MLX child instead; the adapter separately checks the selected GGUF child through `/api/show` before and after generation. [installation.json](installation.json) records both model identities and that no previous model was removed.

Context is 8,192; output cap 768; temperature/seed zero; raw nonthinking prompt; generic JSON decoding followed by full output validation; keep-alive zero. The owned service fixes q8_0 KV cache and Flash Attention. The profile binds these settings and a 3,600-second stalled-run guard. Configured cache options are not a numerical-parity or precision-equivalence claim. No paid provider, tools, image input or cloud service is used.

```sh
make generation-models-setup
make generation-models-serve # keep running in one terminal
# Another terminal, from the repository root; choose a new output file each time:
uv run --inexact --project services/api python evals/answers/model-qwen35-smoke/probe.py --output .data/evals/qwen35-smoke-new.json
```

[probe.py](probe.py) uses only Q01/Q27/Q36 tuning packets, reserves at most 20,000 tokens before any call, refuses an existing output even under `python -O`, durably records intent before each call and atomically updates results. It never resumes/repeats uncertain work. Stop with Ctrl+C to cancel the current bounded child; partial results remain. The retained original run used the equivalent initial probe before formatting, output-path parameterization and atomic-update hardening; no model packet or generation setting changed.

For the live application, use the multi-model service above and `make local-deploy`; open `http://localhost:5183/answers`. `make local-deploy-check` preserves persistent quotas and skips if conservative budget capacity is unavailable. A skip is not a live pass. UI interaction waits remain short; generation waits follow the server-advertised stalled-run guard.
