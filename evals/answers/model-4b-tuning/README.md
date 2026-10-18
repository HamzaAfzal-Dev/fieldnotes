# Staged Qwen3 4B tuning result

The larger candidate improves several tuning behaviors but **does not qualify for promotion**. The application remains on 1.7B/v2. No fresh acceptance holdout has been consumed.

The same 20 tuning questions use byte-identical wire prompts to the [instruction-only 1.7B v5 run](../prompt-v5-tuning/README.md), with the same schema, inference settings, output/context caps, deadline and repair disabled. Tests compare every wire digest. The model manifest is `359d7dd4bcdab3d86b87d73ac27966f4dbb9f5efdfcc75d34a8764a09474fae7`; runtime remains 0.40.4. The separate candidate profile and fixed evaluation child cannot be selected through the application API.

| Measure | 1.7B v5 | Staged 4B |
| --- | --- | --- |
| Validated output | 19/20 | 20/20 |
| Supported claims | 25/27 | 20/21 |
| All factual statements | 27/29 | 24/25 |
| Correct formal abstention | 2/6 | 4/6 |
| Responsive answer with required facets | 9/14 | 12/14 |
| Preserved comparisons with required facets | 0/4 | 2/4 |

The clock-start answer and adopted-versus-untested-proposal comparison are correct. Two comparisons still omit required non-adopted-joint-policy or shared-sample/no-established-explanation qualifications. Q38 repeats accurate April/May/no-June facts with complete status instead of abstaining. Q40 also fails formal abstention and corrupts the source value `2,000,000` to `2,00:000` in its claim despite a canonical exact quotation; the whole statement is marked mixed. Names/revision labels also show visible transcription defects, separately disclosed in the review. Apparent unambiguous name typos were not treated as claims about distinct entities; critical numeric corruption was not credited as a supported quantity. Another reviewer can inspect these judgments directly.

[Run](run.json), [measurement](measurement.json), [report](report.md), [source-context packet](review-packet.md), [statement review](review.json) and [wire protocol](protocol.json) retain the complete observation. Every actual claim/limitation was reviewed against actual supplied/cited evidence by the authoring Codex agent, not a blind or independent human reviewer. No lexical or model judge certified support. A successful schema/citation/quote check does not establish support or completeness.

The run completed all 20 calls on this 8 GiB machine: 96,429 tokens reserved within the explicit 180,000-token offline cap, 18,186 measured charged tokens, zero estimated calls and approximately 254.6 seconds total provider time. No private application data or workspace quota was used. Keep-alive is zero between calls. These tiny local measurements include child/loopback checks but exclude application admission/retrieval and do not establish production latency or concurrent-load capacity.

Keep this result as a regression. Next investigate the numeric/name transcription defects with a controlled decoding-format comparison and improve comparison completeness and formal abstention on tuning data. Do not promote this candidate, weaken labels or consume the fresh acceptance holdout while these failures remain. Broader representative-domain, independent human and private-data gates remain in M5.
