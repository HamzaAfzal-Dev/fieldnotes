# Qwen3 8B local runtime trial

Qwen3 8B installed successfully, but **both bounded runtime attempts failed to return an answer within the existing deadline** on this 8 GiB machine. The twenty-question semantic benchmark was not started. These failures do not establish whether 8B would produce better-grounded answers on suitable hardware. No fresh acceptance holdout was consumed and no model was promoted.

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

[ADR 0030](../../../decisions/0030-8b-evaluation-and-model-cleanup.md) records the fixed candidate change and cleanup. Ordinary CI verifies these records offline without loading a model. Full semantic and lifecycle acceptance remains open; a larger-memory machine or a separately selected hosted provider is the next practical evaluation target for this candidate.
