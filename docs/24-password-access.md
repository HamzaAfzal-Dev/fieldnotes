# Password access, invitations and personal Groq keys

The built application (`make local-deploy` or `make local-deploy-groq`, port 5183) now requires password sign-in. Full access is invitation-only. The home page links to `hamzaafzal.dev@gmail.com` for requests. Existing owner notes, sources, annotations and saved answers stay in the original workspace. Migration 0018 adds separate identity/credential tables without rewriting that content.

## Owner setup

Apply the migration to the built database and restart the built runner. The runner prepares a random, seven-day, single-use setup link in the private file `.data/local-deployment/owner-setup-link.txt`. Open that link locally and choose a password of 12–128 characters. Do not paste the link, password or API key into chat or source control. The activation binds the original `local-researcher` identity and library to the owner email; it does not copy the library into a new account. Old password-free sessions are invalidated, and `/auth/local` is disabled on this deployment. The setup file is removed on a subsequent restart after activation.

The local operator can prepare/check the link again with:

```sh
uv run --inexact --project services/api python -m fieldnotes.account_bootstrap
```

Password changes are in Settings → Your account & AI key → Change your password. They verify the current password and end other sessions. There is no public password-reset or email-delivery service; an owner who loses their password needs local operator recovery. The historical OIDC provisioning CLI remains separate and unchanged.

## Granting and revoking access

The owner opens Settings → Manage full-access invitations, enters a selected email, and creates a private link. Send that link to the intended recipient yourself. No email is sent automatically. The raw bearer token is shown only on creation, placed in a URL fragment rather than a query string, removed from browser history when the form reads it, and stored only as a SHA-256 digest on the server. Links expire after seven days, can be revoked, and are consumed atomically once. New invitations invalidate older unused links for the same normalized email.

Accepting the link chooses a password and creates a fresh, empty workspace owned by that account. It never joins the owner’s workspace. Possession of the delivered invitation is the acceptance boundary; the application does not independently verify control of an email inbox. Administrators can see email/access status and revoke sessions, but have no application endpoint for browsing another account’s library. This is application-level isolation, not end-to-end encryption against the machine/database operator.

Revoking an account ends its sessions, revokes memberships, cancels/fences work through existing access triggers, and deletes its saved provider key. Content is preserved. The owner can restore a revoked account’s own non-erased workspace from the account list. Restoration preserves the existing password; invitations cannot reset a registered account or impersonate its owner. Erasure tombstones still prevent restoring an erased account or workspace. Registered accounts cannot be reset by issuing an invitation. Owner self-revocation is refused.

## Temporary preview

A visitor can request an isolated 30-minute preview without an email or password. It gets three fictional notes and one fictional text source in its own workspace. It can read, search, edit those notes and create up to two more. Notes are bounded to 20,000 characters and twenty-five saved revisions across the preview. Imports, generation, exports, erasure and account/provider changes are rejected on the server. No owner library or shared provider credential is exposed. Starting another preview creates another identity; there is no shared guest account.

Admission is bounded to twenty active previews, with committed rate limits. Expiry denies access immediately; the worker then requests ordinary durable workspace erasure, including notes, reader content and original objects. Cleanup continues independently of browser sessions. Minimal IDs/tombstones retain the existing erasure semantics; this is not a physical-disk or backup erasure guarantee.

## Bring your own Groq key

Every full-access account, including the owner, adds its own key in Settings. The old operator key file is never a fallback when password accounts are enabled. The UI returns only configured status and update time. It clears the field after a confirmed save, never reveals a stored key, and does not persist it in browser storage. Saving validates the format and encrypts it; it does not call Groq or certify availability. Real generation retains explicit external-processing consent and normal budgets.

Keys are stored with [Fernet authenticated encryption](https://cryptography.io/en/latest/fernet/) and an account binding inside the encrypted payload. The independent master key is private mode 0600 at `.data/credential-encryption-key`; preserve it separately from database backups. A missing or invalid key disables credentials, never falls back to another account’s key. Back up and restore this master key deliberately; automatic rotation/recovery is not implemented. Passwords use salted [scrypt](https://docs.python.org/3/library/hashlib.html#hashlib.scrypt), with a versioned record, bounded hashing concurrency and generic failed-login responses.

API and worker resolve the requesting actor’s key separately. Rotating/removing it cancels active answer work and changes provider-consent identity. Queued work cannot silently use a replacement key. Account erasure deletes the key and clears the password hash. Archive whitelists exclude passwords, invitations, credentials and master-key files. Already sent requests remain subject to Groq’s retention; application deletion cannot retract them.

## Scope and checks

The development fixture (`make dev`, port 5180) remains a distinct, loopback-only synthetic development mode. Do not use it as a public deployment or as a password bypass. The built deployment is still bound to localhost and does not become internet-accessible through these changes. A public release requires a selected HTTPS host, appropriate forwarded-client/rate-limit configuration, and the remaining deployment/backup/quality gates. Existing production validation still requires its HTTPS/OIDC integration; this delivery does not weaken it.

`make check` covers persistence, authorization, identity, worker and credential regressions. `make e2e` includes a separate `password-chromium` project with synthetic owner/member identities and fake key values in `fieldnotes_test`. It checks password entry, invitation acceptance/revocation, tenant isolation, private-key save/removal, guest preview, short-sidebar visibility, disabled cursor, mobile layout and accessibility. `make local-deploy-check` verifies the built password gate and a disposable isolated guest. Historical full-library built-deployment exercises skip explicitly when password protection is enabled; they do not bypass it or use the owner’s credentials.
