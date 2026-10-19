import { defineConfig, devices } from '@playwright/test';

export default defineConfig({
  testDir: './tests/deployment',
  workers: 1,
  reporter: 'list',
  timeout: 120_000,
  use: {
    ...devices['Desktop Chrome'],
    baseURL: 'http://localhost:5183',
    trace: 'off',
    actionTimeout: 10_000,
    screenshot: 'off',
    video: 'off',
  },
});
