# 0038 · Password invitations and per-account hosted credentials

Accepted by the user on 2026-10-20. The built local deployment now uses password-authenticated, authoritative server sessions alongside the existing provider-neutral OIDC code. This supersedes password-free synthetic local admission for the built application only. Development fixtures remain separate.

The owner is `hamzaafzal.dev@gmail.com`. A local-operator-generated single-use setup link binds the existing library; selective email invitations create independent personal workspaces. No public registration, shared guest identity, shared model key, automatic email or cross-workspace administrator reader is added. A bounded thirty-minute private preview offers reading, search and note editing, then expires into durable erasure.

Use the existing PostgreSQL/FastAPI worker/session boundary. Add versioned salted scrypt password hashes and a direct dependency on the already-used cryptography package for authenticated encryption of user Groq keys with a separate local master key. No auth/orchestration service or new model is installed. Current model/grounding gates remain unchanged. See [implementation, security limits and operation](../docs/24-password-access.md).
