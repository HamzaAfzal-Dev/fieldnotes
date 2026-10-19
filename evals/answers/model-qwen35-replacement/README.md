# Can Qwen3.5 4B replace the retained Qwen3 8B?

**Not yet as a qualified replacement for the draft-writing role.** It is usable as the application's default exact-quotation model. Keeping 8B does not establish that 8B is better: its retained benchmark is only one completed direct answer, not a full quality qualification.

At the user's request, a new four-case synthetic diagnostic checked proposals/reasons/adoption, measured comparisons without an established cause, a revision distractor, and missing cost information. Each case ran through both the historical 4B draft renderer and the deployed 4B quotation renderer: eight actual local calls. This is a small author-reviewed diagnostic with cases fixed before inference, not a fresh acceptance holdout, independent review or M4 acceptance. No application configuration or quota was changed.

| Check | 4B historical draft mode | 4B current quotation mode |
| --- | --- | --- |
| Competing proposals, reasons and policy status | Preserved | Preserved verbatim |
| Opposing measurements/recommendations; cause absent | Preserved within supplied-packet scope | Preserved verbatim |
| Adopted revision versus proposal distractor | Correct | Correct passage selected |
| Missing storage cost | Correct formal abstention, but an added wording overreach | Correct empty selection and neutral limitation |

The last draft says retention duration “is not a price factor.” Its source says duration “is not a price.” A duration is not itself a price; that does not establish that it cannot affect storage cost. The unnecessary added wording receives mixed support. This is separate from the correct decision to abstain. All actual outputs, including this limitation, remain in [run.json](run.json), with [manual source-context review](review.json).

The larger [twenty-case historical draft benchmark](../model-qwen35-tuning/README.md) still misses a required comparison (3/4 against 4/4), and has mixed-support statements. The later [quotation-mode trial](../model-qwen35-grounding/README.md) succeeds on its twenty tuning cases because source prose is copied by the server, not synthesized. That narrower product behavior does not qualify a full draft-writing replacement.

The recommendation is to keep 4B as default and retain 8B until the draft replacement condition is met or the user explicitly chooses to give up the draft option. No model was removed, and no claim is made that retaining 8B improves answer quality. The current quotation profile remains unchanged; the historical draft renderer was invoked only by this explicit offline diagnostic.

## Reproduction and integrity

With the owned loopback service running and pinned assets installed:

```sh
uv run --inexact --project services/api python evals/answers/model-qwen35-replacement/probe.py --output .data/evals/replacement-diagnostic-new.json
uv run --inexact --project services/api pytest services/api/tests/test_model_replacement_diagnostic.py -q
```

The probe refuses existing outputs, freezes cases before calls, durably records each intent/result and uses a 60,000-token offline reservation cap (separate from persistent application quotas). It verifies the pinned Qwen3.5 GGUF runtime before/after inference, limits context/output, and closes a bounded child on cancellation. Ambiguous work is never automatically retried. Both modes use the existing 3,600-second stalled-call guard; latency is descriptive rather than an acceptance threshold. `review.json` records summed elapsed times by mode. Ordinary integrity tests run no model and are not semantic adjudication.
