import { test, expect, type Page } from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';
import { execFileSync } from 'node:child_process';
const base = '/api/v1/workspaces/local-workspace';
const headers = { Origin: 'http://127.0.0.1:5181' };
function worker() {
  execFileSync(
    'uv',
    [
      'run',
      '--inexact',
      '--project',
      'services/api',
      'python',
      '-c',
      `
from pathlib import Path
from sqlalchemy import create_engine
from fieldnotes.config import Settings
from fieldnotes.domain.lifecycle import export_one, erasure_one
from fieldnotes.domain.deletions import cleanup_one
from fieldnotes.ingestion.jobs import process_one
from fieldnotes.providers.blobs import LocalBlobStore
c=Settings(environment='test', database_url='postgresql+psycopg://fieldnotes:local-app-only@127.0.0.1:55432/fieldnotes_test',blob_root=Path('.data/e2e-source-blobs'),answer_backend='fake')
e=create_engine(c.database_url,hide_parameters=True)
for i in range(100):
 worked=export_one(e,c,'local-workspace')
 worked=cleanup_one(e,'local-workspace') or worked
 worked=process_one(e,LocalBlobStore(c.blob_root),c,'local-workspace') or worked
 worked=erasure_one(e,c,'local-workspace') or worked
 if not worked:break
else:raise RuntimeError('Synthetic lifecycle did not settle')
e.dispose()
`,
    ],
    { stdio: 'pipe' },
  );
}
function reset() {
  execFileSync(
    'uv',
    [
      'run',
      '--inexact',
      '--project',
      'services/api',
      'python',
      'services/api/tests/reset_e2e.py',
    ],
    { stdio: 'pipe' },
  );
  execFileSync(
    'uv',
    [
      'run',
      '--inexact',
      '--project',
      'services/api',
      'python',
      '-m',
      'fieldnotes.seed',
    ],
    {
      stdio: 'pipe',
      env: {
        ...process.env,
        FIELDNOTES_DATABASE_URL:
          'postgresql+psycopg://fieldnotes:local-app-only@127.0.0.1:55432/fieldnotes_test',
      },
    },
  );
}
async function open(page: Page) {
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await page.goto('/settings');
  await page.getByRole('button', { name: 'Open local workspace' }).click();
  await expect(
    page.getByRole('heading', { name: 'Deterministic test mode' }),
  ).toBeVisible();
}

test('settings creates, downloads and revokes a durable portable archive', async ({
  page,
}) => {
  await open(page);
  await expect(
    page.getByRole('heading', { name: 'External AI is off' }),
  ).toHaveCount(0);
  await page.getByLabel('I want a private copy of this workspace.').check();
  await page.getByRole('button', { name: 'Request workspace export' }).click();
  await expect(
    page.getByText('Preparing archive', { exact: true }),
  ).toBeVisible();
  worker();
  await page.reload();
  await expect(
    page.getByText('Ready to download', { exact: true }),
  ).toBeVisible();
  const received = page.waitForEvent('download');
  await page.getByRole('button', { name: 'Download ZIP' }).click();
  const file = await received;
  expect(file.suggestedFilename()).toBe('fieldnotes-export.zip');
  expect(await file.failure()).toBeNull();
  const jobs = await (await page.request.get(base + '/exports')).json();
  const ready = jobs.items.find(
    (j: { status: string }) => j.status === 'ready',
  );
  await page.getByRole('button', { name: 'Revoke archive' }).click();
  await expect(
    page.getByText('Access revoked', { exact: true }).first(),
  ).toBeVisible();
  expect(
    (
      await page.request.get(base + '/exports/' + ready.id + '/download')
    ).status(),
  ).toBe(410);
  worker();
});

test('a lost export acceptance response retries the same request', async ({
  page,
}) => {
  await open(page);
  const before = await (await page.request.get(base + '/exports')).json();
  await page.route(
    '**/api/v1/workspaces/local-workspace/exports',
    async (route) => {
      if (route.request().method() !== 'POST') return route.continue();
      await route.fetch();
      await route.abort('failed');
      await page.unroute('**/api/v1/workspaces/local-workspace/exports');
    },
  );
  await page.getByLabel('I want a private copy of this workspace.').check();
  await page.getByRole('button', { name: 'Request workspace export' }).click();
  await expect(page.getByRole('alert')).toContainText('could not be confirmed');
  await page.getByRole('button', { name: 'Request workspace export' }).click();
  await expect(
    page.getByText('Preparing archive', { exact: true }),
  ).toBeVisible();
  const after = await (await page.request.get(base + '/exports')).json();
  expect(after.items.length).toBe(before.items.length + 1);
  await page.getByRole('button', { name: 'Revoke archive' }).click();
  worker();
});

test('settings is accessible on mobile and generation can be paused', async ({
  page,
}) => {
  await open(page);
  const toggle = page.getByLabel('Allow answer generation in this workspace');
  await toggle.uncheck();
  await expect(
    page.getByRole('status').filter({ hasText: 'Answer generation paused.' }),
  ).toBeVisible();
  await page.reload();
  await expect(toggle).not.toBeChecked();
  await toggle.check();
  await expect(
    page.getByRole('status').filter({ hasText: 'Answer generation enabled.' }),
  ).toBeVisible();
  expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
  await page.screenshot({
    path: '.data/lifecycle-settings-desktop.png',
    fullPage: true,
  });
  await page.setViewportSize({ width: 320, height: 740 });
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBe(true);
  expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
  await page.screenshot({
    path: '.data/lifecycle-settings-mobile.png',
    fullPage: true,
  });
});

test('workspace and account erasure survive reload and finish through the worker', async ({
  page,
}) => {
  try {
    await open(page);
    const note = await page.request.post(base + '/notes', {
      headers: { ...headers, 'Idempotency-Key': crypto.randomUUID() },
      data: {
        title: 'Synthetic erase marker',
        markdown_body: 'Only in the dedicated browser test database.',
      },
    });
    expect(note.status()).toBe(201);
    const saved = await note.json();
    await page
      .getByLabel(
        'I understand that erasure is permanent and copies outside this application remain outside its control.',
      )
      .check();
    await page.getByText('Erase this workspace', { exact: true }).click();
    await page
      .getByLabel('Workspace name confirmation')
      .fill('Personal workspace');
    await page
      .getByRole('button', { name: 'Permanently erase workspace' })
      .click();
    await expect(
      page.getByRole('heading', { name: 'Erasure progress' }),
    ).toBeVisible();
    expect((await page.request.get(base + '/notes/' + saved.id)).status()).toBe(
      404,
    );
    worker();
    await page.reload();
    await expect(page.getByText(/Workspace: Erasure complete/)).toBeVisible();
    await page
      .getByText('Close account and erase owned workspaces', { exact: true })
      .click();
    await page
      .getByLabel('I understand this permanently removes my account access.')
      .check();
    await page
      .getByLabel('Account closure confirmation')
      .fill('DELETE MY ACCOUNT');
    await page
      .getByRole('button', { name: 'Permanently close account' })
      .click();
    await expect(page.getByText(/Account: Access removed/)).toBeVisible();
    worker();
    await page.reload();
    await expect(page.getByText(/Account: Erasure complete/)).toBeVisible();
    expect(
      (await page.request.post('/api/v1/auth/local', { headers })).status(),
    ).toBe(403);
    await page.getByRole('button', { name: 'Sign out', exact: true }).click();
    await expect(
      page.getByRole('button', { name: 'Open local workspace' }),
    ).toBeVisible();
    expect((await page.request.get('/api/v1/account/erasure')).status()).toBe(
      401,
    );
  } finally {
    reset();
  }
});
