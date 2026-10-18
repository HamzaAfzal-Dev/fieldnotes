# ADR 0030 — Larger local candidate and answer-model cleanup

Status: User-authorized local trial; no model promotion or M4 acceptance.

## Decision

The user requested trying Qwen3 8B and deleting the previous models to reclaim disk space. Remove only Fieldnotes’ 1.7B/4B answer-model installations through the owned loopback Ollama runtime and remove their matching installed-profile descriptors. Preserve application records, evaluation artifacts, runtime and the separate small embedding model used by meaning search. Do not remove unrelated user models or caches.

Advance the existing fixed evaluation adapter to `qwen3:8b`, Q4_K_M, manifest `500a1f067a9f782620b40bee6f7b0c89e17ae61f686b92c24933e4ca4b2b8b41`, protocol `qwen3-8b-instruction-v1`. The registry lists about 5.2 GB of weights; this machine has 8 GiB RAM. Memory suitability and answer quality must be measured rather than inferred from installation success. The owned runtime remains pinned to Ollama 0.40.4 and loopback port 11435 with cloud disabled.

Use byte-identical prompts to the retained 4B and instruction-only 1.7B candidate runs, with the same 8,192-token context, 768-token output, 60-second deadline, deterministic inference settings, no repair, and only the existing twenty tuning questions. `make stage-generation-candidate` stages the current fixed candidate (stop the owned service first); `make eval-answers-8b-tuning` invokes it with an explicit 180,000-token offline cap. Historical artifacts and their identities remain verifiable. No new dependencies, schema, arbitrary model selector or client-controlled entrypoints are added.

## Application behavior

Do not silently promote an unqualified model or redirect old consent. Removal of `profile.json` makes the built deployment select its existing, visibly labeled deterministic test provider on restart. Notes, sources, prior stored drafts and meaning search stay available. The original application adapter and its explicit setup command remain reproducible but are not installed on this machine. Candidate staging writes only `candidate-profile.json`; it cannot enable application generation.

## Validation and revisit

Retain actual tuning observations and source-context judgments, distinguish provider failures from unsupported answers, and report measured latency and the final installed-model inventory. A fresh acceptance holdout remains unused. Promote a candidate only after its quality and lifecycle gates pass with a new explicit provider identity. The older model assets need not be retained to preserve their committed benchmark evidence.

Primary artifact metadata: [official model](https://ollama.com/library/qwen3:8b) and [registry manifest](https://registry.ollama.ai/v2/library/qwen3/manifests/8b).

## Observed trial

The [retained runtime trial](../evals/answers/model-8b-tuning/README.md) installs the pinned model but fails both bounded Q01 calls at the 60-second limit. System-wide swap increases are disclosed with their attribution limits. No semantic benchmark or fresh acceptance holdout was run. Only 8B remains in the owned answer-model store, and the embedding profile was verified intact. The inference service is stopped; the built app is healthy in deterministic answer mode. These observations do not justify promotion.
