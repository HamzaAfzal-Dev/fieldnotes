import { test, expect, type Page } from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';
import { execFileSync } from 'node:child_process';
const workspace = '/api/v1/workspaces/local-workspace';
const headers = { Origin: 'http://127.0.0.1:5181' };
test.beforeEach(async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'reduce' });
});
function work(answers = false) {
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
from sqlalchemy import create_engine
from fieldnotes.config import Settings
from fieldnotes.retrieval.indexing import index_one
from fieldnotes.domain.answers import process_one
from fieldnotes.domain.deletions import cleanup_one
from fieldnotes.ingestion.jobs import process_one as source_one
from fieldnotes.providers.blobs import LocalBlobStore
from pathlib import Path
config=Settings(environment='test', database_url='postgresql+psycopg://fieldnotes:local-app-only@127.0.0.1:55432/fieldnotes_test', answer_backend='fake',blob_root=Path('.data/e2e-source-blobs'))
engine=create_engine(config.database_url,hide_parameters=True)
for attempt in range(100):
    worked=process_one(engine,config,workspace='local-workspace') if ${answers ? 'True' : 'False'} else index_one(engine,'note','local-workspace')
    if not ${answers ? 'True' : 'False'}:
        worked=source_one(engine,LocalBlobStore(config.blob_root),config,'local-workspace') or worked
        worked=index_one(engine,'source','local-workspace') or worked
    worked=cleanup_one(engine,'local-workspace') or worked
    if not worked: break
else: raise RuntimeError('Synthetic work did not drain')
engine.dispose()
`,
    ],
    { stdio: 'pipe' },
  );
}
async function prepare(page: Page) {
  await page.goto('/answers');
  await page.getByRole('button', { name: 'Open local workspace' }).click();
  await expect(
    page.getByRole('heading', { name: 'A question, with evidence.' }),
  ).toBeVisible();
  const word = 'answertrail' + Date.now();
  const body = `Café 学習. ${word}. Synthetic answer evidence. <script>window.injected=true</script>`;
  const response = await page.request.post(workspace + '/notes', {
    headers: { ...headers, 'Idempotency-Key': crypto.randomUUID() },
    data: { title: 'Synthetic answer trail ' + word, markdown_body: body },
  });
  expect(response.status()).toBe(201);
  const note = await response.json();
  work();
  await page.getByLabel('Find passages', { exact: true }).fill(word);
  await page
    .getByRole('button', { name: 'Find evidence', exact: true })
    .click();
  await expect(page.locator('.passage')).toHaveCount(1);
  await page.locator('.passage input[type=checkbox]').check();
  const question = 'What does ' + word + ' establish?';
  await page.getByLabel('Your question', { exact: true }).fill(question);
  await page.getByLabel('I choose to run the local deterministic test').check();
  return { note, body, question };
}

test('opt-in run persists, honestly abstains, opens pinned evidence and clears deleted content', async ({
  page,
}, testInfo) => {
  const { note, body } = await prepare(page);
  await page
    .getByRole('button', { name: 'Start test run', exact: true })
    .click();
  await expect(page.locator('#run-heading')).toHaveText('Queued');
  await page.reload();
  await expect(page.locator('#run-heading')).toHaveText('Queued');
  work(true);
  await page.getByRole('button', { name: 'Refresh run', exact: true }).click();
  await expect(page.locator('#run-heading')).toHaveText(
    'Insufficient evidence',
  );
  await expect(page.locator('.answer-result')).toContainText(
    'No research answer was generated',
  );
  await expect(page.locator('.pinned-evidence blockquote')).toHaveText(body);
  expect(await page.locator('.pinned-evidence script').count()).toBe(0);
  expect(
    (
      await new AxeBuilder({ page })
        .withTags(['wcag2a', 'wcag2aa', 'wcag21aa', 'wcag22aa'])
        .analyze()
    ).violations,
  ).toEqual([]);
  await page.evaluate(() => {
    (document.activeElement as HTMLElement)?.blur();
    window.scrollTo(0, 0);
  });
  await page.screenshot({
    path: testInfo.outputPath('answers-desktop.png'),
    fullPage: true,
  });
  await page.locator('.pinned-evidence a').click();
  await expect(page.locator('.evidence-text')).toHaveText(body);
  await page.getByRole('link', { name: 'Answers', exact: true }).click();
  await expect(page.locator('#run-heading')).toHaveText(
    'Insufficient evidence',
  );
  const deleted = await page.request.delete(workspace + '/notes/' + note.id, {
    headers: { ...headers, 'If-Match': `"${note.revision_id}"` },
  });
  expect(deleted.status()).toBe(202);
  await page.getByRole('button', { name: 'Refresh run', exact: true }).click();
  await expect(page.locator('#run-heading')).toHaveText('Evidence unavailable');
  await expect(page.locator('.pinned-evidence')).toHaveCount(0);
  await expect(page.locator('.run-question')).toHaveCount(0);
  work(true); // Finish the scoped synthetic deletion; do not leave global worker backlog.
  await page.setViewportSize({ width: 320, height: 780 });
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
  ).toBe(true);
  expect(
    (
      await new AxeBuilder({ page })
        .withTags(['wcag2a', 'wcag2aa', 'wcag21aa', 'wcag22aa'])
        .analyze()
    ).violations,
  ).toEqual([]);
  await page.evaluate(() => {
    (document.activeElement as HTMLElement)?.blur();
    window.scrollTo(0, 0);
  });
  await page.screenshot({
    path: testInfo.outputPath('answers-mobile.png'),
    fullPage: true,
  });
  // A recurring poll of the same stale run must not erase a new evidence selection.
  const word = 'continuetrail' + Date.now();
  await page.request.post(workspace + '/notes', {
    headers: { ...headers, 'Idempotency-Key': crypto.randomUUID() },
    data: { title: word, markdown_body: word },
  });
  work();
  await page.getByLabel('Find passages', { exact: true }).fill(word);
  await page
    .getByRole('button', { name: 'Find evidence', exact: true })
    .click();
  await page.locator('.passage input[type=checkbox]').check();
  await page.waitForResponse(
    (response) =>
      response.request().method() === 'GET' &&
      /\/answers\/[^/]+$/.test(new URL(response.url()).pathname),
  );
  await expect(page.locator('.passage input[type=checkbox]')).toBeChecked();
});

test('lost acceptance response retries the same durable run, then cancellation prevents output', async ({
  page,
}) => {
  await prepare(page);
  let intercepted = false;
  await page.route(
    '**/api/v1/workspaces/local-workspace/answers',
    async (route) => {
      if (route.request().method() === 'POST' && !intercepted) {
        intercepted = true;
        expect((await route.fetch()).status()).toBe(202);
        await route.abort('failed');
      } else await route.continue();
    },
  );
  await page
    .getByRole('button', { name: 'Start test run', exact: true })
    .click();
  await expect(
    page.getByRole('button', { name: 'Retry same run', exact: true }),
  ).toBeVisible();
  const before = await (await page.request.get(workspace + '/answers')).json();
  await page
    .getByRole('button', { name: 'Retry same run', exact: true })
    .click();
  await expect(page.locator('#run-heading')).toHaveText('Queued');
  const after = await (await page.request.get(workspace + '/answers')).json();
  expect(after.daily_requests).toBe(before.daily_requests);
  expect(after.items[0].id).toBe(before.items[0].id);
  await page.getByRole('button', { name: 'Cancel run', exact: true }).click();
  await expect(page.locator('#run-heading')).toHaveText('Cancelled');
  work(true);
  await page.reload();
  await expect(page.locator('#run-heading')).toHaveText('Cancelled');
});

test('provider changes require fresh consent before creating a run', async ({
  page,
}) => {
  await prepare(page);
  const previous = await (
    await page.request.get(workspace + '/answers')
  ).json();
  let changed = false;
  await page.route(
    '**/api/v1/workspaces/local-workspace/answers',
    async (route) => {
      if (route.request().method() === 'GET' && !changed) {
        changed = true;
        const response = await route.fetch();
        const data = await response.json();
        await route.fulfill({
          response,
          json: {
            ...data,
            backend: 'ollama',
            provider_id: 'synthetic-changed-model',
            model_name: 'Synthetic local model',
          },
        });
      } else await route.continue();
    },
  );
  await page
    .getByRole('button', { name: 'Refresh recent runs', exact: true })
    .click();
  await expect(
    page.getByRole('button', { name: 'Generate draft', exact: true }),
  ).toBeVisible();
  await page
    .getByRole('button', { name: 'Generate draft', exact: true })
    .click();
  await expect(page.getByRole('alert')).toContainText('provider changed');
  await expect(
    page.getByLabel('I choose to run the local deterministic test'),
  ).not.toBeChecked();
  const after = await (await page.request.get(workspace + '/answers')).json();
  expect(after.daily_requests).toBe(previous.daily_requests);
});

test('workspace question retrieves and pins evidence without selecting passages', async ({
  page,
}, testInfo) => {
  const { note, body } = await prepare(page);
  const word = body.match(/answertrail\d+/)![0];
  await page.getByLabel('Look for evidence in').selectOption('workspace');
  await expect(
    page.getByLabel('I choose to run the local deterministic test'),
  ).not.toBeChecked();
  await expect(page.getByLabel('Find passages', { exact: true })).toHaveCount(
    0,
  );
  await page.getByLabel('Your question', { exact: true }).fill(word);
  await page.getByLabel('I choose to run the local deterministic test').check();
  await page
    .getByRole('button', { name: 'Start test run', exact: true })
    .click();
  await expect(page.locator('#run-heading')).toHaveText('Queued');
  await expect(page.locator('.answer-result')).toContainText(
    'Workspace retrieval',
  );
  await expect(page.locator('.pinned-evidence blockquote')).toHaveText(body);
  await page.reload();
  await expect(page.locator('.answer-result')).toContainText(
    'Workspace retrieval',
  );
  work(true);
  await page.getByRole('button', { name: 'Refresh run', exact: true }).click();
  await expect(page.locator('#run-heading')).toHaveText(
    'Insufficient evidence',
  );
  await page.setViewportSize({ width: 320, height: 780 });
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBe(true);
  expect(
    (
      await new AxeBuilder({ page })
        .withTags(['wcag2a', 'wcag2aa', 'wcag21aa', 'wcag22aa'])
        .analyze()
    ).violations,
  ).toEqual([]);
  await page.evaluate(() => {
    (document.activeElement as HTMLElement)?.blur();
  });
  await page.screenshot({
    path: testInfo.outputPath('workspace-answers-mobile.png'),
    fullPage: true,
  });
  await page.request.delete(workspace + '/notes/' + note.id, {
    headers: { ...headers, 'If-Match': `"${note.revision_id}"` },
  });
  work();
});

test('source selection excludes matching notes and empty scope results never call the worker', async ({
  page,
}) => {
  const { body } = await prepare(page);
  const word = body.match(/answertrail\d+/)![0];
  const imported = await page.request.post(workspace + '/imports', {
    headers: { ...headers, 'Idempotency-Key': crypto.randomUUID() },
    multipart: {
      title: 'Scoped source ' + word,
      file: {
        name: 'scope.md',
        mimeType: 'text/markdown',
        buffer: Buffer.from(word + ' imported evidence only.'),
      },
    },
  });
  expect(imported.status()).toBe(202);
  const source = await imported.json();
  work();
  await page.getByLabel('Look for evidence in').selectOption('sources');
  await page.getByLabel('Scoped source ' + word).check();
  await page.getByLabel('Your question', { exact: true }).fill(word);
  await page.getByLabel('I choose to run the local deterministic test').check();
  await page
    .getByRole('button', { name: 'Start test run', exact: true })
    .click();
  await expect(page.locator('#run-heading')).toHaveText('Queued');
  await expect(page.locator('.answer-result')).toContainText(
    'Retrieval within 1 selected source',
  );
  await expect(page.locator('.pinned-evidence blockquote')).toHaveText(
    word + ' imported evidence only.',
  );
  await page.getByRole('button', { name: 'Cancel run', exact: true }).click();
  await expect(page.locator('#run-heading')).toHaveText('Cancelled');
  await page
    .getByLabel('Your question', { exact: true })
    .fill('nomatchingphrase' + Date.now());
  await page.getByLabel('I choose to run the local deterministic test').check();
  await page
    .getByRole('button', { name: 'Start test run', exact: true })
    .click();
  await expect(page.locator('#run-heading')).toHaveText(
    'Insufficient evidence',
  );
  await expect(page.locator('.answer-result')).toContainText(
    'No matching indexed evidence',
  );
  await expect(page.locator('.pinned-evidence')).toHaveCount(0);
  await page.request.delete(workspace + '/sources/' + source.id, {
    headers: { ...headers, 'If-Match': `"${source.current_revision_id}"` },
  });
  work();
});
