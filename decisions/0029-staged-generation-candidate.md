# ADR 0029 — Isolated generation candidate evaluation

Status: Accepted for synthetic local evaluation; deployed model/prompt and M4 acceptance unchanged.

## Decision

Keep the application's pinned Qwen3 1.7B/v2 provider and its consent identity. Reject three later prompt candidates rather than replacing the deployed prompt on a partial metric improvement. Retain every actual tuning response, explicit statement review, exact evidence, policy and wire-protocol snapshot. A valid citation can accompany unsupported prose, including a fact copied from a trusted demonstration; no lexical filter or citation validator is presented as a semantic guard.

Stage one pinned Qwen3 4B model alongside the existing assets. Its manifest is fixed in a separate adapter and verified before and after each loopback call. Staging writes a candidate manifest rather than replacing the deployed manifest. Existing HTTPX/Pydantic, runtime and bounded inference child are reused. A fixed evaluator flag selects only this child; model names, entrypoints and URLs are never supplied by source text or a client request. The Settings/API/UI provider remains unchanged and rejects client attempts to select the candidate.

Use identical wire prompts, questions, evidence, output/context caps, deadline and inference settings when comparing the instruction-only 1.7B candidate with 4B. Keep repair disabled. Bind the model, manifest, prompt, evidence and packet selection into each run. Different candidates cannot resume one another's work. Ordinary checks use retained observations and deterministic transports; downloading/inference require separate explicit commands. No new dependency, schema, migration, orchestration framework or paid provider is introduced.

## Evidence and limits

The three additional 1.7B prompt iterations improve individual behaviors but each fails complete tuning coverage. The few-shot revision contaminates an unrelated response with a demonstration assertion; the instruction-only revision regresses abstention and timing. All are rejected. This evidence motivates testing a model with more parameters, rather than weakening the labels or trying to certify claims through string matching.

The 4B model is an isolated candidate on this 8 GiB machine, not a hosted provider choice or a production/private-beta approval. A successful installation is not evidence of quality or performance. A successful lifecycle probe is not semantic adjudication. All quality review is by the authoring Codex agent, with its limits explicit. The fresh acceptance holdout remains unused until tuning succeeds. See [candidate records, measurements and commands](../evals/answers/candidate-quality.md).
