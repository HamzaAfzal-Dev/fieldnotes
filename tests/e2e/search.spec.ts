import { test, expect, type Page } from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';
import { execFileSync } from 'node:child_process';

const workspace = '/api/v1/workspaces/local-workspace';
const origin = 'http://127.0.0.1:5181';
const headers = { Origin: origin };
test.beforeEach(async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'reduce' });
});
function indexPending() {
  // Real shared worker service, bounded to the synthetic browser workspace/database.
  execFileSync(
    'uv',
    [
      'run',
      '--project',
      'services/api',
      'python',
      '-c',
      `from sqlalchemy import create_engine
from fieldnotes.retrieval.indexing import index_one
engine = create_engine('postgresql+psycopg://fieldnotes:local-app-only@127.0.0.1:55432/fieldnotes_test', hide_parameters=True)
for kind in ['source', 'note']:
    for attempt in range(100):
        if not index_one(engine, kind, 'local-workspace'): break
    else: raise RuntimeError('synthetic backlog did not drain')
engine.dispose()`,
    ],
    { stdio: 'pipe' },
  );
}
async function login(page: Page) {
  await page.goto('/search');
  await page.getByRole('button', { name: 'Open local workspace' }).click();
  await expect(
    page.getByRole('heading', { name: 'Find the passage.' }),
  ).toBeVisible();
}
async function note(page: Page, title: string, body: string) {
  const response = await page.request.post(workspace + '/notes', {
    headers: { ...headers, 'Idempotency-Key': crypto.randomUUID() },
    data: { title, markdown_body: body },
  });
  expect(response.status()).toBe(201);
  return response.json();
}
async function search(page: Page, query: string) {
  await page.getByLabel('Words or phrase', { exact: true }).fill(query);
  await page.getByRole('button', { name: 'Search', exact: true }).click();
  await expect(
    page.getByRole('heading', { name: `Results for “${query}”` }),
  ).toBeVisible();
}
async function accessible(page: Page) {
  expect(
    (
      await new AxeBuilder({ page })
        .withTags(['wcag2a', 'wcag2aa', 'wcag21aa', 'wcag22aa'])
        .analyze()
    ).violations,
  ).toEqual([]);
}

test('search opens safe exact saved evidence, preserves query and distinguishes an older revision', async ({
  page,
}, testInfo) => {
  await login(page);
  const phrase = 'unicodetrail' + Date.now();
  const body = `# Reading\n\nCafé 𝄞 学習 ${phrase}.\n<script>window.injected = true</script>`;
  const saved = await note(page, 'A trail through authored evidence', body);
  indexPending();
  await search(page, phrase);
  await expect(page.locator('.search-result')).toHaveCount(1);
  await expect(page.locator('.search-result')).toContainText('AUTHORED NOTE');
  await accessible(page);
  await page.screenshot({ path: testInfo.outputPath('search-desktop.png') });
  await page
    .getByRole('link', { name: 'Open exact passage', exact: true })
    .click();
  await expect(page.locator('.evidence-text')).toHaveText(body);
  const evidenceUrl = page.url();
  expect(await page.locator('.evidence-text script').count()).toBe(0);
  await page.locator('.source-provenance summary').click();
  await expect(page.locator('.source-provenance')).toContainText(
    saved.revision_id,
  );
  await accessible(page);
  const edit = await page.request.put(workspace + '/notes/' + saved.id, {
    headers: { ...headers, 'If-Match': `"${saved.revision_id}"` },
    data: {
      title: saved.title,
      markdown_body: 'A different saved explanation.',
    },
  });
  expect(edit.status()).toBe(200);
  await page
    .getByRole('link', { name: 'Open current note', exact: true })
    .click();
  await expect(page.getByLabel('Note body in Markdown')).toHaveValue(
    'A different saved explanation.',
  );
  await page.goBack();
  await expect(
    page.getByText('This passage belongs to an earlier saved version.', {
      exact: false,
    }),
  ).toBeVisible();
  await expect(page.locator('.evidence-text')).toHaveText(body);
  await page.setViewportSize({ width: 320, height: 800 });
  await accessible(page);
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBe(true);
  await page.screenshot({ path: testInfo.outputPath('evidence-mobile.png') });
  await page
    .getByRole('link', { name: 'Back to search', exact: false })
    .click();
  await expect(page.getByLabel('Words or phrase')).toHaveValue(phrase);
  await expect(
    page.getByRole('heading', { name: 'No matching passages.' }),
  ).toBeVisible();
  await accessible(page);
  await page.screenshot({ path: testInfo.outputPath('search-mobile.png') });
  const updated = await edit.json();
  expect(
    (
      await page.request.delete(workspace + '/notes/' + saved.id, {
        headers: { ...headers, 'If-Match': `"${updated.revision_id}"` },
      })
    ).status(),
  ).toBe(202);
  await page.goto(evidenceUrl);
  await expect(page.getByRole('alert')).toContainText(
    'This evidence is unavailable or has been deleted.',
  );
});

test('source search opens the pinned canonical generation and reader passage', async ({
  page,
}) => {
  await login(page);
  const word = 'sourcetrail' + Date.now();
  await page.getByRole('link', { name: 'Sources', exact: true }).click();
  await page.getByLabel('Text, Markdown or PDF file').setInputFiles({
    name: 'search-reading.md',
    mimeType: 'text/markdown',
    buffer: Buffer.from(
      `# Source\n\n${word} identifies this imported passage. Café 🌿`,
    ),
  });
  await page
    .getByRole('button', { name: 'Import source', exact: true })
    .click();
  await expect(page).toHaveURL(/\/sources\/[^/]+$/);
  execFileSync(
    'uv',
    [
      'run',
      '--project',
      'services/api',
      'python',
      '-m',
      'fieldnotes.worker.main',
      '--once',
    ],
    {
      env: {
        ...process.env,
        FIELDNOTES_DATABASE_URL:
          'postgresql+psycopg://fieldnotes:local-app-only@127.0.0.1:55432/fieldnotes_test',
        FIELDNOTES_BLOB_ROOT: process.cwd() + '/.data/e2e-source-blobs',
      },
      stdio: 'pipe',
    },
  );
  await expect(page.getByLabel('Source text')).toContainText(word, {
    timeout: 10000,
  });
  indexPending();
  await page.getByRole('link', { name: 'Search', exact: true }).click();
  await page
    .getByRole('combobox', { name: 'Search in', exact: true })
    .selectOption('source');
  await expect(
    page.getByRole('combobox', { name: 'Collection', exact: true }),
  ).toBeEnabled();
  await search(page, word);
  await expect(page.locator('.search-result')).toContainText('IMPORTED SOURCE');
  await page
    .getByRole('link', { name: 'Open exact passage', exact: true })
    .click();
  await page
    .getByRole('link', { name: 'Read this source version', exact: true })
    .click();
  await expect(page).toHaveURL(/\/sources\/[^/]+\?generation_id=/);
  expect(new URL(page.url()).searchParams.get('generation_id')).toBeTruthy();
  await expect(page.getByLabel('Source text')).toContainText(word);
});

test('search pagination, current filters and connection failure retain safe states', async ({
  page,
}) => {
  await login(page);
  const word = 'pagedtrail' + Date.now();
  const documents = [];
  for (let i = 0; i < 22; i++)
    documents.push(
      await note(page, `Paged evidence ${i}`, `The ${word} passage ${i}.`),
    );
  indexPending();
  await search(page, word);
  await expect(page.locator('.search-result')).toHaveCount(20);
  await page
    .getByRole('button', { name: 'Load more results', exact: true })
    .click();
  await expect(page.locator('.search-result')).toHaveCount(22);
  await expect(
    page.getByRole('button', { name: 'Load more results', exact: true }),
  ).toHaveCount(0);
  const collection = await page.request.post(workspace + '/collections', {
    headers,
    data: { name: 'Search shelf ' + word },
  });
  expect(collection.status()).toBe(201);
  const label = await collection.json();
  const organization = await (
    await page.request.get(
      workspace + '/notes/' + documents[0].id + '/organization',
    )
  ).json();
  expect(
    (
      await page.request.put(
        workspace + '/notes/' + documents[0].id + '/organization',
        {
          headers: {
            ...headers,
            'If-Match': `"${organization.metadata_revision}"`,
          },
          data: { collection_ids: [label.id], tag_ids: [] },
        },
      )
    ).status(),
  ).toBe(200);
  await page.reload();
  await page
    .getByRole('combobox', { name: 'Collection', exact: true })
    .selectOption(label.id);
  await search(page, word);
  await expect(page.locator('.search-result')).toHaveCount(1);
  await page.route('**/api/v1/workspaces/*/search', (route) => route.abort());
  await page.getByRole('button', { name: 'Search', exact: true }).click();
  await expect(page.getByRole('alert')).toContainText('Your query is kept');
  await expect(
    page.getByRole('heading', { name: 'No matching passages.' }),
  ).toHaveCount(0);
  await expect(page.getByLabel('Words or phrase')).toHaveValue(word);
  await page.unroute('**/api/v1/workspaces/*/search');
  await page.getByRole('button', { name: 'Retry search', exact: true }).click();
  await expect(page.locator('.search-result')).toHaveCount(1);
  await page.getByRole('button', { name: 'Sign out', exact: true }).click();
  await page.getByRole('button', { name: 'Open local workspace' }).click();
  await page.getByRole('link', { name: 'Search', exact: true }).click();
  await expect(page.getByLabel('Words or phrase')).toHaveValue('');
});

test('meaning modes visibly fall back to keyword results and keep the selected mode', async ({
  page,
}, testInfo) => {
  await login(page);
  const word = 'meaningfallback' + Date.now();
  await note(page, 'Local search fallback', `Exact authored evidence ${word}.`);
  indexPending();
  await page
    .getByRole('combobox', { name: 'Match by', exact: true })
    .selectOption('hybrid');
  await search(page, word);
  await expect(
    page.getByText('Meaning search is not enabled. Showing keyword results.', {
      exact: true,
    }),
  ).toBeVisible();
  await expect(page.locator('.search-result')).toHaveCount(1);
  await accessible(page);
  await page.screenshot({
    path: testInfo.outputPath('hybrid-fallback-desktop.png'),
  });
  await page
    .getByRole('link', { name: 'Open exact passage', exact: false })
    .click();
  await page
    .getByRole('link', { name: 'Back to search', exact: false })
    .click();
  await expect(
    page.getByRole('combobox', { name: 'Match by', exact: true }),
  ).toHaveValue('hybrid');
  await page.setViewportSize({ width: 320, height: 820 });
  await page
    .getByRole('combobox', { name: 'Match by', exact: true })
    .selectOption('semantic');
  await search(page, word);
  await expect(
    page.getByText('Meaning search is not enabled. Showing keyword results.', {
      exact: true,
    }),
  ).toBeVisible();
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(320);
  await accessible(page);
  await page.screenshot({
    path: testInfo.outputPath('hybrid-fallback-mobile.png'),
  });
});

test('index status loads independently, recovers offline and reflows on mobile', async ({
  page,
}, testInfo) => {
  await login(page);
  await page.locator('#meaning-index-status summary').click();
  await expect(page.locator('#meaning-index-status')).toContainText(
    'Meaning search is not enabled.',
  );
  await page.route('**/api/v1/workspaces/*/indexing', (route) => route.abort());
  await page
    .getByRole('button', { name: 'Refresh index status', exact: true })
    .click();
  await expect(page.getByRole('alert')).toContainText(
    'Index status could not be loaded. Search is still available.',
  );
  await expect(page.getByLabel('Words or phrase')).toBeEnabled();
  await page.unroute('**/api/v1/workspaces/*/indexing');
  await page
    .getByRole('button', { name: 'Refresh index status', exact: true })
    .click();
  await expect(page.getByRole('alert')).toHaveCount(0);
  await accessible(page);
  await page.setViewportSize({ width: 320, height: 820 });
  await accessible(page);
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(320);
  await page.screenshot({
    path: testInfo.outputPath('index-status-disabled-mobile.png'),
  });
});

test('index retry presentation requires refreshed profile after a conflict or lost response', async ({
  page,
}, testInfo) => {
  // Presentation-only fixtures complement real PostgreSQL HTTP/worker tests in
  // test_indexing_status.py. Fake vectors are never enabled in the local app.
  let profile = 'a'.repeat(64);
  let failed = 3;
  let conflict = true;
  let loseResponse = false;
  const status = () => ({
    embedding_profile_id: profile,
    backend: 'test',
    documents: 4,
    ready_documents: 2,
    waiting_for_keyword: 1,
    chunks: 12,
    ready_chunks: 9,
    pending_chunks: 3,
    failed_chunks: failed,
    retryable_chunks: failed,
  });
  await page.route('**/api/v1/workspaces/*/indexing', (route) =>
    route.fulfill({ json: status() }),
  );
  await page.route('**/api/v1/workspaces/*/indexing/retry', (route) => {
    expect(route.request().postDataJSON()).toEqual({
      embedding_profile_id: profile,
    });
    if (conflict) {
      conflict = false;
      profile = 'b'.repeat(64);
      return route.fulfill({
        status: 409,
        json: { error: { code: 'embedding_profile_changed' } },
      });
    }
    if (loseResponse) return route.abort();
    failed = 0;
    return route.fulfill({
      status: 202,
      json: { ...status(), requeued_chunks: 3 },
    });
  });
  await login(page);
  await page.locator('#meaning-index-status summary').click();
  await expect(page.locator('#meaning-index-status')).toContainText(
    'Test embeddings · no meaning matching',
  );
  await expect(page.locator('#meaning-index-status')).toContainText('2 of 4');
  const retry = page.getByRole('button', {
    name: 'Retry failed indexing',
    exact: true,
  });
  await retry.click();
  await expect(page.getByRole('alert')).toContainText(
    'The meaning model changed.',
  );
  await expect(retry).toBeDisabled();
  await page
    .getByRole('button', { name: 'Refresh index status', exact: true })
    .click();
  await expect(retry).toBeEnabled();
  loseResponse = true;
  await retry.click();
  await expect(page.getByRole('alert')).toContainText(
    'The retry could not be confirmed.',
  );
  await expect(retry).toBeDisabled();
  loseResponse = false;
  await page
    .getByRole('button', { name: 'Refresh index status', exact: true })
    .click();
  await expect(retry).toBeEnabled();
  await retry.click();
  await expect(page.locator('#meaning-index-status')).toContainText(
    '3 passages queued for another attempt.',
  );
  await expect(retry).toBeDisabled();
  await expect(page.locator('#meaning-index-status')).toContainText(
    '9 of 12 passages indexed.',
  );
  await accessible(page);
  await page.screenshot({
    path: testInfo.outputPath('index-status-retry-desktop.png'),
  });
  await page.setViewportSize({ width: 320, height: 820 });
  await accessible(page);
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(320);
  await page.screenshot({
    path: testInfo.outputPath('index-status-retry-mobile.png'),
  });
});
