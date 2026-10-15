# M1 acceptance and identity operations

## Milestone result

M1 implementation and local acceptance are complete. The user explicitly chose to keep the identity provider neutral. This closes the remaining integration/provisioning work with real protocol validation against a synthetic issuer; it does not claim a live hosted account, production deployment, or full MVP completion. M2 is the next implementation milestone.

| M1 criterion | Implemented behavior | Evidence |
| --- | --- | --- |
| Private identity/workspace | OIDC issuer/subject mapping, server sessions, membership checks, operator provisioning/revocation | Signed-token tests, actual browser redirect/callback, two-workspace denial across all current resource families |
| Dependable note CRUD | Durable create/read/save/delete, immutable revisions, retry keys, preconditions and deletion cleanup | PostgreSQL integration, reload/offline/conflict and deletion browser workflows |
| Recover saved notes/concurrent drafts | Server-confirmed status, losing draft preserved, server comparison/copy/reload, navigation protection | Two-tab browser checks and simultaneous database saves |
| Library/organization | Paging, loaded-title filter, server collection/tag filters, safe label removal and assignment conflicts | Scoped cursor/organization integration and browser tests |
| Manual links | Authored directed links, incoming backlinks, explanation, navigation and retry-safe removal | PostgreSQL boundary/race tests and browser workflows |
| Honest empty/error/loading states | Offline saves, unavailable notes, sign-in denial/outage, unprovisioned identity and no active workspace | Backend negative cases and browser recovery workflows |
| Keyboard/mobile and no model dependency | Native forms/dialogs/editor, focus handling, 320 px reflow, safe Markdown; external AI off | Chromium and automated axe checks; no paid provider in tests |

There is no source capture/reader yet, so the library contains authored notes only. Source-specific organization/links arrive with M2. Revision history browsing is not an MVP endpoint requirement. Dark theme, opt-in local recovery storage, full assistive-technology review, and production operational gates remain outside this M1 acceptance result.

## Configure an OIDC client before hosting

Use a maintained OIDC provider supporting confidential authorization-code clients, S256 PKCE, RS256 ID tokens and `client_secret_basic`. Register exactly `https://YOUR_APP_ORIGIN/api/v1/auth/callback` as the callback. Do not enable password or implicit grants for this application. Provider account recovery and MFA are configured there, not implemented as application passwords.

Set server-only configuration in the deployment secret store (locally, `services/api/.env` can override defaults):

- `FIELDNOTES_ENVIRONMENT=production`
- `FIELDNOTES_ORIGIN`: bare HTTPS application origin, no trailing slash/path/query.
- `FIELDNOTES_SESSION_SECRET`: independently generated secret of at least 32 characters.
- `FIELDNOTES_OIDC_ISSUER`: exact expected issuer, including any provider realm path.
- `FIELDNOTES_OIDC_METADATA_URL`: its HTTPS discovery URL.
- `FIELDNOTES_OIDC_CLIENT_ID` and `FIELDNOTES_OIDC_CLIENT_SECRET`: registered confidential client.
- `FIELDNOTES_DATABASE_URL`: non-owner application DB connection; migration credentials remain separate.

Do not put secrets in shell history, source files, browser public environment variables or issue/PR bodies. No real values are included here. Production rejects incomplete/unsafe configuration and local login is unavailable. Apply migrations with `make migrate` using migration credentials before starting API/worker binaries. The same-origin ingress must route `/api` to FastAPI, preserve the exact external Origin and keep the API private. It must not derive identity from forwarded user headers. Check Secure cookies over actual HTTPS.

## Provision a workspace owner

From an operator-controlled environment with the server configuration and database access, obtain the verified immutable subject directly from the provider's administration surface. An email address is not a substitute for the subject. This operator process is the current invite-only admission procedure; there is no public signup or invitation email service.

```sh
uv run --project services/api python -m fieldnotes.accounts provision \
  --subject VERIFIED_PROVIDER_SUBJECT \
  --display-name 'Research workspace owner' \
  --workspace-name 'Personal workspace'
```

The command uses the configured issuer and returns `user_id`, `workspace_id`, and `created`. Concurrent/repeated provisioning yields one owner/workspace; it does not grant another identity access. It does not reactivate a revoked account or change an existing name. Authenticated users cannot invoke this operation through the API.

## Revoke, restore, or recover access

```sh
uv run --project services/api python -m fieldnotes.accounts revoke --user-id USER_ID
uv run --project services/api python -m fieldnotes.accounts restore --user-id USER_ID
```

Revocation changes membership and deletes all sessions atomically. Restoration also deletes any old sessions; the owner must complete a fresh provider sign-in. Neither operation deletes notes or changes the issuer/subject. CLI failures roll back and report a fixed error code without DB parameters.

For lost provider credentials, use the provider's maintained recovery process and independently verify the account before restoring workspace access. If compromise is suspected, revoke application access first and revoke/recover the provider account through its administration tools. Rebinding to a new subject is deliberately unsupported; it needs an explicit identity-verification/migration decision. Application logout does not end the provider's own session. Require the provider's step-up/MFA policy where appropriate before launch.

## Verify and operate

`make check` includes real PostgreSQL tests, signed OIDC token validation and unsafe configuration checks; `make e2e` includes the existing local-note workflows plus a separate OIDC browser project. Its isolated synthetic issuer/API/frontend use ports 9191/8002/5182 and only `fieldnotes_test`. The normal browser project remains on 8001/5181. Fixtures use ephemeral RSA keys and explicit synthetic credentials, have no real user passwords, and must never be exposed or deployed. Browser screenshots/traces are not uploaded. To rerun only the identity project after a normal fixture setup, use `bunx playwright test --project=identity-chromium`.

Pending login transaction data expires after ten minutes and is swept when new login state is saved. Successful callbacks/denials consume it immediately. Direct-peer admission buckets also expire after ten minutes and are swept on admission; raw IP addresses are not retained. The API allows ten login starts per window and shows a fixed rate-limit explanation on refusal. Behind a reverse proxy this is a shared coarse limit, so verified ingress-level client throttling remains required. Do not enable HTTP client/Authlib debug logging in deployments: dependency debug output can include protocol secrets. Keep normal access logging disabled/redacted for authorization callback query strings.

Before real private data: select/register the hosted provider, test discovery/JWKS and actual redirects/cookies/logout/recovery under the final origin, validate ingress and account MFA, configure region/storage/retention/backups, and perform the release/restore gates. None of those external account/deployment changes occurred during M1. See [ADR 0008](../decisions/0008-provider-neutral-identity.md).
