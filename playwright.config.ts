import { defineConfig, devices } from '@playwright/test';
const database =
  'postgresql+psycopg://fieldnotes:local-app-only@127.0.0.1:55432/fieldnotes_test';
export default defineConfig({
  testDir: './tests/e2e',
  fullyParallel: false,
  workers: 1,
  reporter: 'list',
  use: { baseURL: 'http://127.0.0.1:5181', trace: 'off' },
  webServer: [
    {
      command:
        'uv run --project services/api uvicorn tests.oidc_provider:app --app-dir services/api --host 127.0.0.1 --port 9191 --no-access-log --no-proxy-headers',
      url: 'http://127.0.0.1:9191/.well-known/openid-configuration',
    },
    {
      command:
        'uv run --project services/api uvicorn fieldnotes.api.main:app --host 127.0.0.1 --port 8002 --no-access-log --no-proxy-headers',
      url: 'http://127.0.0.1:8002/api/health',
      env: {
        FIELDNOTES_DATABASE_URL: database,
        FIELDNOTES_BLOB_ROOT: process.cwd() + '/.data/e2e-source-blobs',
        FIELDNOTES_ENVIRONMENT: 'test',
        FIELDNOTES_ORIGIN: 'http://127.0.0.1:5182',
        FIELDNOTES_SESSION_SECRET:
          'synthetic-browser-oidc-session-secret-at-least-32',
        FIELDNOTES_OIDC_ISSUER: 'http://127.0.0.1:9191',
        FIELDNOTES_OIDC_METADATA_URL:
          'http://127.0.0.1:9191/.well-known/openid-configuration',
        FIELDNOTES_OIDC_CLIENT_ID: 'fieldnotes-synthetic',
        FIELDNOTES_OIDC_CLIENT_SECRET: 'synthetic-client-secret',
      },
    },
    {
      command: 'bun run --cwd apps/web dev --port 5182',
      url: 'http://127.0.0.1:5182',
      env: { FIELDNOTES_API_TARGET: 'http://127.0.0.1:8002' },
    },
    {
      command:
        'uv run --project services/api uvicorn fieldnotes.api.main:app --host 127.0.0.1 --port 8001 --no-access-log --no-proxy-headers',
      url: 'http://127.0.0.1:8001/api/health',
      env: {
        FIELDNOTES_DATABASE_URL: database,
        FIELDNOTES_BLOB_ROOT: process.cwd() + '/.data/e2e-source-blobs',
        FIELDNOTES_ENVIRONMENT: 'local',
        FIELDNOTES_ORIGIN: 'http://127.0.0.1:5181',
        FIELDNOTES_ANSWER_BACKEND: 'fake',
      },
    },
    {
      command: 'bun run --cwd apps/web dev --port 5181',
      url: 'http://127.0.0.1:5181',
      env: { FIELDNOTES_API_TARGET: 'http://127.0.0.1:8001' },
    },
    {
      command:
        'uv run --project services/api uvicorn fieldnotes.api.main:app --host 127.0.0.1 --port 8004 --no-access-log --no-proxy-headers',
      url: 'http://127.0.0.1:8004/api/health',
      env: {
        FIELDNOTES_DATABASE_URL: database,
        FIELDNOTES_BLOB_ROOT: process.cwd() + '/.data/e2e-source-blobs',
        FIELDNOTES_ENVIRONMENT: 'local',
        FIELDNOTES_ORIGIN: 'http://127.0.0.1:5184',
        FIELDNOTES_PASSWORD_AUTH_ENABLED: 'true',
        FIELDNOTES_CONTACT_EMAIL: 'hamzaafzal.dev@gmail.com',
        FIELDNOTES_CREDENTIAL_ENCRYPTION_KEY_FILE:
          process.cwd() + '/.data/e2e-credential-key',
        FIELDNOTES_ANSWER_BACKEND: 'groq',
      },
    },
    {
      command: 'bun run --cwd apps/web dev --port 5184',
      url: 'http://127.0.0.1:5184',
      env: { FIELDNOTES_API_TARGET: 'http://127.0.0.1:8004' },
    },
  ],
  projects: [
    {
      name: 'chromium',
      testIgnore: ['**/identity.spec.ts', '**/password.spec.ts'],
      use: {
        ...devices['Desktop Chrome'],
        viewport: { width: 1440, height: 1000 },
      },
    },
    {
      name: 'identity-chromium',
      testMatch: '**/identity.spec.ts',
      use: {
        ...devices['Desktop Chrome'],
        baseURL: 'http://127.0.0.1:5182',
        viewport: { width: 1280, height: 900 },
      },
    },
    {
      name: 'password-chromium',
      testMatch: '**/password.spec.ts',
      use: {
        ...devices['Desktop Chrome'],
        baseURL: 'http://127.0.0.1:5184',
        viewport: { width: 1440, height: 768 },
      },
    },
  ],
});
