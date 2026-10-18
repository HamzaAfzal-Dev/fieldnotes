# Rejected v5 tuning candidate

This instruction-only revision removes factual demonstrations. It regresses to 2/6 correct formal abstentions, retains the clock-start error and invents that a manufacturer is reported. One completed output fails validation and no comparison meets every frozen facet. It was rejected and was not deployed.

[The report](report.md), [measurement](measurement.json), [run](run.json), [source-context packet](review-packet.md) and [statement review](review.json) retain all 20 original tuning cases. No holdout case was used. Corpus bytes, labels, required facets and thresholds are unchanged. Every actual claim and limitation received explicit source-context review by the authoring Codex agent; this is not independent or blind human adjudication.

[protocol.json](protocol.json) preserves the exact trusted wire prefix/suffix and per-case raw prompt hashes, reconstructed from the unchanged candidate implementation before the next edit. Tests rebuild each synthetic wire packet and verify its digest and original byte-based token reservation. No rejected response prose is retained. These observations do not grant local acceptance or private-beta approval.

Each candidate made 20 real local calls with the same pinned 1.7B model/runtime, 768 output-token cap, 60-second deadline, repair disabled and a separate explicit 180,000-token evaluation cap. The JSON measurement records actual reserved/measured usage. No private data, paid provider or application quota was used. The deployed v2 prompt and assets remain unchanged. See [the candidate protocol](../candidate-quality.md) for comparisons and commands.
