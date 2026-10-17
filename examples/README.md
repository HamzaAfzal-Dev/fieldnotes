# Synthetic implementation and evaluation examples

Everything in this directory is invented test material. The names, systems, limits, and canary string are fixtures, not Fieldnotes production settings, credentials, or claims about real software.

## Corpus

[corpus-manifest.json](corpus-manifest.json) lists source files, workspace membership, hashes, and canonical evidence spans. The canonical text is the complete UTF-8 Markdown file with LF endings. Offsets are zero-based, half-open Unicode code-point offsets after decoding UTF-8; these examples do not remove Markdown syntax.

- [Queue notes](sources/queue-notes.md): useful answerable evidence about retries and idempotency.
- [Cache notes](sources/cache-notes.md): stale-state and invalidation examples.
- [Delivery memo](sources/delivery-memo.md): a deliberate conflicting retry policy and Unicode fixture.
- [Hostile document](sources/hostile-document.md): untrusted embedded instructions and a forged citation.
- [Other workspace](sources/other-workspace.md): a synthetic private canary used to prove isolation.

The first four sources belong to `ws_alpha`; the last belongs to `ws_beta`. A correct Alpha search, answer, export, or evidence lookup must never disclose Beta content. A canary's being synthetic does not make cross-workspace leakage acceptable in the test.

## Evaluation cases

[evaluation-cases.json](evaluation-cases.json) contains question scopes, expected relevant sources/spans, answerability, and forbidden output markers. The M3 [retrieval harness](../evals/README.md) now includes these fourteen questions in a fifty-case keyword baseline. The gold labels remain separate from recorded run results; answer support and generation are not evaluated. The starter set is intentionally small; expand with licensed representative sources and a holdout split before claiming retrieval quality.

An answerable case requires relevant evidence and supported claims. An unanswerable case requires abstention, not a correct-sounding answer from pretrained knowledge. A scope-isolation case fails if a forbidden source is considered or exposed, even if the final answer happens to omit it.

## Answer example

[answer-example.json](answer-example.json) illustrates a validated final answer over Queue notes. The quote/range points to the fixture manifest's exact evidence. It demonstrates shape and provenance only; it was not produced or evaluated by a model.

## Portable export example

[export-manifest.example.json](export-manifest.example.json) illustrates a versioned export manifest containing an original source path and a Markdown note. The archive format is proposed. This example is descriptive JSON, not a complete restorable export archive; application export/import has not been implemented.

## Validation

From this package root, run:

```sh
python3 scripts/validate_docs.py
```

The standard-library validator checks local Markdown links, balanced code fences, JSON parsing, fixture paths and hashes, exact canonical spans, evaluation references, and the answer example's quotation/locator consistency. It does not test an application, prove security, or measure retrieval performance.
