# Qwen3 8B local runtime trial

The extended q8_0/JSON-format trial subsequently completed one supported direct answer in **676.678 seconds (11 minutes 17 seconds)**. This is a successful runtime observation, not broad quality or M4 acceptance. See the extended result below.

## Initial one-minute attempts

In the initial trial, Qwen3 8B installed successfully, but **both one-minute attempts failed to return an answer within that deadline** on this 8 GiB machine. The twenty-question semantic benchmark has not been run for this candidate. These failures do not establish whether 8B would produce better-grounded answers on suitable hardware. No fresh acceptance holdout was consumed and no model was promoted.

| Attempt | Case | Wall time including child cleanup | Outcome | Charged upper bound | Measured tokens |
| --- | --- | --- | --- | --- | --- |
| Initial load | Q01 | 60.659 seconds | Provider failure at the 60-second bound | 4710 | Unknown |
| Separate second attempt | Q01 | 60.395 seconds | Local inference deadline expired | 4710 | Unknown |

The [first observation](runtime-probe.json) and [second observation](runtime-probe-second.json) retain exact configuration and packet hashes, elapsed time and accounting. The second call was an explicitly separate diagnostic attempt after the first failed, not an automatic application retry or replacement of the first record. Its bounded child reports `Local inference deadline expired`. Both calls lack verified usage, so their full reservations remain charged: **9,420 upper-bound tokens**, not measured consumption. Neither call used workspace quota or private application data.

Both calls used the same first synthetic tuning question, exact evidence and byte-identical wire prompt as the previous 4B candidate: 8,192-token context, 768-token maximum output, 60-second deadline, deterministic settings, no repair, fixed loopback runtime 0.40.4 and cloud disabled. The [protocol snapshot](protocol.json) retains all twenty tuning prompt hashes for a future bounded run. Installation verifies the exact manifest `500a1f067a9f782620b40bee6f7b0c89e17ae61f686b92c24933e4ca4b2b8b41`; a mutable tag alone is insufficient.

During the first call, system swap usage rose from about 6.1 GiB to 10.2 GiB; during the second, from about 7.5 GiB to 10.2 GiB. These system-wide observations include other applications and do not isolate a causal memory diagnosis. They are consistent with memory pressure; the demonstrated result is failure to meet this project's runtime deadline on this machine in its observed state. Different context limits, workloads or hardware could behave differently and were not tested. The inference service was stopped after the trial.

## Installation and cleanup

The [verified installation record](installation.json) shows only `qwen3:8b` in Fieldnotes' owned Ollama model store: 5,225,388,164 logical bytes (approximately 5.2 GB). At the user's request, `ollama rm` removed the older `qwen3:1.7b` and `qwen3:4b` installations, approximately 3.9 GB combined logical model sizes, and their matching installed-profile descriptors were deleted. The embedding model was hash-verified and retained for meaning search. Application records and committed historical evaluation evidence were preserved.

Only `candidate-profile.json` remains in the answer-model store; the application’s historical `profile.json` is absent. The healthy built deployment therefore uses its existing, visibly labeled deterministic test answer provider. Notes, sources, saved drafts and meaning search remain available. Installing 8B does not enable it in the app. Restoring the historical 1.7B adapter would require an explicit model download.

[ADR 0030](../../../decisions/0030-8b-evaluation-and-model-cleanup.md) records the fixed candidate change and cleanup. Ordinary CI verifies these records offline without loading a model. Full semantic and lifecycle acceptance remains open; the later extended trial below establishes one completed answer on this machine while broader application operation remains unqualified.

## Extended trial: time is measured rather than a one-minute gate

The user accepts slow generation. [ADR 0031](../../../decisions/0031-quality-before-generation-latency.md) adds an explicit 3,600-second candidate stalled-request guard, with cancellation and safe-resume identity retained. It is not a performance acceptance threshold. Earlier observations remain unchanged.

| Configuration | Observed elapsed time | Outcome | Accounting |
| --- | --- | --- | --- |
| Default cache, schema decoding | 1,602.862 seconds | Operator-cancelled after memory pressure and concurrent database connection closures; no answer | 4,710 unknown-usage upper-bound tokens |
| q8_0 cache, Flash Attention, schema decoding | 434.534 seconds | Operator-cancelled to investigate decoding; no answer | 4,710 unknown-usage upper-bound tokens |
| q8_0 cache, Flash Attention, JSON decoding | 676.678 seconds | Completed; schema/citation/quote validation passed | 808 input + 82 output = 890 measured tokens |

The [extended default-cache observation](runtime-probe-extended.json) and [q8_0/schema observation](runtime-probe-q8-cache.json) were both cancelled by the operator before the extended guard. They do not establish how long those calls would have taken if left running. The [completed JSON observation](runtime-probe-q8-json.json) records a separate experimental identity binding cache and decoding options, and includes content-free loaded-model measurements and observed runner flags. The actual runtime allocation reported for q8_0 was 6,096,829,806 bytes, including an 8,192-token context; this is not a measurement of exclusive physical memory usage. [An intermediate numeric progress sample](runtime-progress-q8-json.json) also confirms request processing.

The completed response says: **Cedar revision 1 retains application event logs for seven days after ingestion.** It cites E1 and supplies the exact supporting source sentence. The [manual source-context review](probe-source-review.json) checks the actual entity, revision, log kind, duration, ingestion anchor and quotation against the supplied passage. The claim is supported for this one question. This authoring-agent review is not independent human adjudication, a complete twenty-case tuning review, a comparison/abstention check, or a fresh acceptance holdout.

The cache and decoding configuration changed, the trials were stopped at different points, and other machine workloads differed. These observations cannot isolate a causal speed improvement from JSON mode, cache quantization or the longer timeout alone. The completed run includes model loading, prompt evaluation, generation and client/child checks; it excludes application admission, retrieval and durable worker publication. No private application data, paid provider or application quota was used.

Concurrent PostgreSQL checks failed with closed connections during the first memory-heavy trial. The project's own built app was temporarily stopped for isolation, then restored after inference stopped. Checks were rerun without live inference; that does not certify concurrent application operation. The app continues using labeled deterministic answers. No model promotion or M4 acceptance was granted.

## Reproduce a single synthetic runtime observation

The [Mac-only probe harness](runtime_probe.py) owns and stops its loopback daemon, preserves a durable intent/result, refuses to overwrite an existing observation, permits only frozen tuning cases, records cache/decoding identity, and retains final output validation. Stop any owned `make generation-serve` process first.

```sh
make probe-generation-8b
# Equivalent; select a fresh output path for another explicit attempt:
uv run --inexact --project services/api python evals/answers/model-8b-tuning/runtime_probe.py \
  --cache-type q8_0 --json-output --timeout-seconds 3600 --case-id Q01 \
  --output .data/evals/answer-8b-runtime-probe.json
# Request cancellation from another terminal:
touch .data/evals/cancel-8b-runtime-probe
```

A cancellation file should be removed before a later explicit attempt; an existing result cannot be overwritten or silently retried. `make eval-answers-8b-tuning` separately runs the extended **default-cache/schema baseline**; it does not automatically select this probe's q8_0/JSON combination or certify its quality. The application's timeout and durable lease remain unchanged while its replacement is unqualified. A future integration needs an explicit complete provider profile and appropriate long-running lifecycle behavior.
