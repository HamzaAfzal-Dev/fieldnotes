# Security and privacy design

## Assets and trust boundaries

Protect originals, notes, annotations, questions, generated answers, embeddings, access tokens, encryption keys, and export archives. Embeddings can encode sensitive content; they are not anonymous merely because they are numeric.

Trust boundaries exist between browser/server, server/database, application/parser, application/fetcher, application/model provider, and workspace/workspace. Source content and model output are both untrusted. A private application still needs these boundaries because a user may import a malicious public document.

## Threat register

| Threat                      | Example                                              | Required control and proof                                                                       |
| --------------------------- | ---------------------------------------------------- | ------------------------------------------------------------------------------------------------ |
| Broken object authorization | Change a source ID in a reader URL                   | Server membership/entity checks; two-workspace adversarial tests                                 |
| Retrieval leakage           | Global vector candidates include another user's note | Scope inside queries; validate evidence again before generation/publication                      |
| Stale cache leakage         | Deleted passage remains in cached answer             | Lifecycle-aware invalidation and render-time authorization                                       |
| Prompt injection            | PDF tells the model to reveal unrelated notes        | No arbitrary tools; minimum scoped context; output validation and adversarial evaluation         |
| SSRF                        | Submitted URL points to a metadata endpoint          | Restricted egress and destination validation, including redirects                                |
| Malicious files             | Parser exploit or resource-exhausting PDF            | Quarantine, type checks, process sandbox, deadlines and quotas                                   |
| Stored XSS                  | Markdown contains active HTML or unsafe URLs         | Safe rendering, sanitization, protocol allowlist, CSP                                            |
| Credential exposure         | Provider key bundled into frontend                   | Server-only secret access and built-artifact scanning                                            |
| Race resurrection           | Worker publishes after source deletion               | Tombstone/lease/revision guards in publication transaction                                       |
| Export disclosure           | Old signed link remains usable after revocation      | Short expiry, explicit revocation model, reauthorization/proxy where strict revocation is needed |
| Unexpected AI cost          | Parallel retries exceed quota                        | Atomic reservation, concurrency limits, bounded retries and accounting                           |

## Authentication and sessions

Select a maintained integration during M0. Use secure, HttpOnly cookies with an appropriate SameSite policy and rotation/revocation behavior. Enforce CSRF/origin defenses on mutations. Validate redirect destinations, identity-provider state, callback configuration, and recovery flows. Restrict administrative endpoints and protect privileged accounts with MFA where supported.

Do not implement custom cryptography or password hashing. Logout clears session state and private client caches/drafts according to the documented privacy choice. A frontend route guard is a convenience, not authorization.

## Isolation invariants

Check authorization at application boundaries and again for evidence/download access. Do not trust identifiers from queued payloads; load the target and its current lifecycle/membership. Worker credentials have the minimum storage/network access necessary and a separately scoped DB role.

Test normal application queries using a non-owner role if adopting PostgreSQL RLS. The migration role is never the web role. Never rely on an ORM automatically adding all workspace predicates. Cross-tenant count, error, existence, or timing differences can leak metadata too.

## External fetching

URL imports remain off until this component is implemented and tested. Enforce public HTTP(S) destinations, narrow allowed ports, bounded redirects, deadlines, decompression/body caps, and no credential forwarding. Revalidate each redirect and connect only to a vetted destination; checking DNS once and then allowing an HTTP library to resolve a different address leaves a rebinding gap.

Deny loopback, private, link-local, reserved/internal ranges, IPv4-mapped IPv6 variants, internal DNS targets, and cloud metadata destinations. Include network-level egress restrictions so parser subrequests and alternate URL representations cannot bypass the application check. Keep the fetcher away from private services and secrets. [OWASP SSRF guidance](https://cheatsheetseries.owasp.org/cheatsheets/Server_Side_Request_Forgery_Prevention_Cheat_Sheet.html).

Use well-maintained URL/IP libraries and a deliberately reviewed fetch architecture rather than hand-written string matching. Log redacted destination/reason metadata, not sensitive URL query values. A full headless browser with script execution is outside initial scope.

## Document and rendering safety

Store originals privately and download them as attachments with validated media types and `nosniff` behavior. Sanitized extracted text is the default reader. Do not iframe arbitrary uploaded HTML under the application's origin. Strip or disallow unsafe raw Markdown HTML and unsafe link protocols; use a maintained sanitizer configured for the selected renderer.

Apply a CSP suited to the actual application, with a development policy separate from production. Do not globally permit arbitrary scripts to make a renderer work. Opening an external source should use an appropriate referrer policy and clearly distinguish leaving the private workspace.

## AI boundary

Retrieved content may contain hidden or explicit instructions. Prompts and classifiers are fallible; the application limits authority by supplying only permitted evidence and no unrestricted tools. Model output cannot select database queries, authorize downloads, execute code, or rewrite user content automatically. [OWASP prompt-injection guidance](https://cheatsheetseries.owasp.org/cheatsheets/LLM_Prompt_Injection_Prevention_Cheat_Sheet.html).

Validate output shape and evidence IDs, test unsupported claims separately, and make external data processing visible before enabling a provider. Use a per-workspace processing mode: `search_only`, `external_ai_enabled`, or a supported local mode. Disabling external AI stops new paid calls; define how already-running requests are cancelled and how stored results are retained.

No provider terms are assumed. At selection, review the actual service's retention, training use, subprocessor/region options, logging, deletion behavior, and contractual controls. Encryption at rest does not mean the application is end-to-end encrypted if the server or external provider processes plaintext.

## Retention and deletion policy

Proposed private-beta policy, subject to explicit choice before accepting real sensitive material:

| Data                              | Default treatment                                                     |
| --------------------------------- | --------------------------------------------------------------------- |
| Active originals/revisions        | Retain while the source remains active                                |
| Old extraction generations        | Retain only while cited/annotated or inside a bounded rollback window |
| Temporary parser files            | Delete at job completion and during startup sweeps                    |
| Failed quarantine/orphan blobs    | Sweep after a short grace period, initially 24 hours                  |
| Generated export archives         | Expire after 24 hours; private download and reauthorization           |
| Raw prompts/source bodies in logs | Do not store in ordinary logs                                         |
| Content-free operational logs     | Proposed 30 days, configurable                                        |
| Deleted content in live storage   | Visibility removed immediately; cleanup target within 24 hours        |
| Backups                           | Proposed 30-day rotation; document actual provider behavior           |

The 24-hour cleanup target is an operational objective, not a physical-erasure guarantee. Signed URLs may remain valid until expiry if the storage provider cannot revoke them; use a proxy download or revocable object access when strict immediate revocation is required.

Generated prose can reproduce private content even after its citation is removed. Deleting any contributing source/note invalidates the answer and clears its prose, claims, and evidence snapshots from live storage and caches. Keep only content-free lifecycle metadata; do not automatically regenerate or silently substitute different evidence.

Maintain a content-free deletion ledger that is replayed after restoring an older backup so deleted material does not reappear. Preserve enough identifiers and cutoff metadata for replay while avoiding stored private text. Backup credentials and keys need restricted access and a recovery procedure.

## Secrets and supply chain

Use separate credentials per environment, short-lived cloud identity where available, and server-only environment loading. Commit a documented `.env.example` later with placeholders, never keys. Pin resolved dependencies with lockfiles, review licenses for parsers/models/editors, and scan source, container layers, and client build artifacts for secrets.

Provider diagnostic capture must be opt-in, access-restricted, time-limited, and synthetic/redacted by default. Debugging convenience cannot silently change the privacy policy.

## Security release gate

Before private beta: prove cross-workspace denial, safe Markdown rendering, parser limits, deletion during work, expired/revoked downloads, session logout, CSRF defenses, provider quota enforcement, and redacted logs. URL imports require the additional SSRF suite. A broad compliance claim requires separate assessment; these requirements are an engineering baseline, not certification.

## Experimental local generation configuration

The optional [local Qwen adapter](../decisions/0024-local-qwen-generation.md) uses an owned Ollama server on loopback 11435 with cloud features disabled, no tools and no Caddy exposure. The worker sends only the selected question/passage data, never source URLs, browser-supplied snippets, database credentials or other workspace material. Runtime/model digests are checked around inference, and provider-bound per-run consent prevents a configuration change from silently authorizing a different mode. Production rejects this experimental backend.

No raw inference payload is written to application diagnostics, an Ollama chat session or model assets; server/child error output is discarded. `keep_alive=0` requests model unload after each call. Request/pipe memory and possible OS swap are not physical-erasure guarantees. Validated drafts/questions remain in private PostgreSQL records; deletion/revocation clears their content and fences late publication. Unknown running usage remains conservatively charged rather than being retried. Closing an inference connection does not guarantee every GPU operation ended immediately. Real external processing/retention, physical backup/swap controls and private-beta security acceptance remain unapproved.

## Optional Groq backend

[ADR 0035](../decisions/0035-optional-groq-draft-provider.md) adds `groq` alongside off/fake/local modes for experimental local/test drafts. Requests use server-resolved immutable evidence, provider-bound external consent, existing token budgets, cancellation, repair/recovery and publication/deletion fences. The API advertises the fixed hosted model and returns `processing_location=external` for saved Groq runs even after switching backend. Model digests are null for the mutable hosted alias; keys never enter API payloads or browser bundles. Normal startup preserves local models; `make local-deploy-groq` explicitly selects Groq. The UI discloses transfer of question, passage titles and text, possible thirty-day retention and US retained-data storage; account ZDR is not verified. No credential is copied from chat into source or fixtures. A locally configured credential passed synthetic live connectivity, source-scoped generation and lifecycle checks; broader quality qualification remains open. See [setup and limits](22-groq-generation.md).


## Implemented export and whole-account lifecycle

[Portable lifecycle](23-functional-completion.md) now provides private 24-hour archives, authenticated owner downloads with a 15-minute recent sign-in requirement, immediate content/access revocation and durable file cleanup. Workspace erasure removes access in the same transaction as content tombstones; account closure revokes other sessions, clears the display name and blocks new sign-ins/restoration. The surviving current session permits content-free cleanup receipts until logout/expiry. Minimal issuer/subject/user/resource identifiers and replay/accounting tombstones remain; this is not zero-identifier retention or physical/backup erasure. Provider-held data, external identity accounts, operator credentials and downloaded copies are outside this operation. Real backup-retention/restore policy remains an explicit launch gate.


## Password, preview and individual-key boundary

[The implemented password boundary](24-password-access.md) adds salted scrypt passwords, hashed single-use invitations, committed admission limits, dedicated private expiring guest workspaces and actor-bound encrypted Groq keys. Account administrators can manage email/access metadata but cannot traverse another workspace through product APIs. Server/database operators remain technically able to access stored content and decrypt provider credentials; this is not end-to-end encryption. Provider keys and hashes are excluded from portable exports. Password-free built admission and shared-key fallback are disabled. The localhost deployment remains separate from public HTTPS release qualification.
