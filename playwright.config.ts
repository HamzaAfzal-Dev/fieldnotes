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
        'uv run --project services/api uvicorn fieldnotes.api.main:app --host 127.0.0.1 --port 8001 --no-access-log --no-proxy-headers',
      url: 'http://127.0.0.1:8001/api/health',
      env: {
        FIELDNOTES_DATABASE_URL: database,
        FIELDNOTES_ENVIRONMENT: 'local',
        FIELDNOTES_ORIGIN: 'http://127.0.0.1:5181',
      },
    },
    {
      command: 'bun run --cwd apps/web dev --port 5181',
      url: 'http://127.0.0.1:5181',
      env: { FIELDNOTES_API_TARGET: 'http://127.0.0.1:8001' },
    },
  ],
  projects: [
    {
      name: 'chromium',
      use: {
        ...devices['Desktop Chrome'],
        viewport: { width: 1440, height: 1000 },
      },
    },
  ],
});
