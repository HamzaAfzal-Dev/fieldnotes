# Run Fieldnotes locally

From a fresh clone, start Docker and install Make, Bun, Node.js 24, uv, and Caddy. Run these commands from the repository root to install dependencies and build the restricted PDF parser:

```sh
bun install --frozen-lockfile
uv sync --project services/api --locked
make parser-build
```

For the first run, or after pulling changes that affect the frontend or database, run:

```sh
make local-deploy-setup
```

This starts PostgreSQL, builds the frontend and applies migrations to the persistent local database. Then start Fieldnotes:

```sh
make local-deploy
```

Keep that terminal open and visit [Fieldnotes](http://localhost:5183/library). Sign in with your account or choose **Try a private preview**. If you still need to set up the owner password, open the private link stored in `.data/local-deployment/owner-setup-link.txt`. To use AI answers, save your personal Groq key under **Settings & privacy → Your account & AI key**.

From another terminal, verify the gateway and API:

```sh
curl -fsS http://localhost:5183/api/health
```

Expect `{"status":"ok"}`. To stop a foreground run, press **Ctrl+C** in its terminal. Start it again with `make local-deploy`. Saved workspace data persists across restarts.

To load the fictional research library after owner activation, run `make showcase` in a separate terminal. It prompts for the local owner email and password. See the [showcase guide](examples/showcase/README.md).

For development, run `make setup` once and then `make dev` and open [the development workspace](http://127.0.0.1:5180/library). It has a separate database and synthetic sign-in. See the [password and access guide](docs/24-password-access.md) for invitations and owner setup.
