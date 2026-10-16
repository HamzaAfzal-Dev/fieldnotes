import { test, expect, type Page } from '@playwright/test';
import { execFileSync } from 'node:child_process';
import { readFile } from 'node:fs/promises';
import AxeBuilder from '@axe-core/playwright';
const api = '/api/v1/workspaces/local-workspace';
const headers = { Origin: 'http://127.0.0.1:5181' };
const original = '# Preserved reading\n\nCafé 𝄞 学習. Exact earlier evidence.';
const updated =
  '# Revised reading\n\nA new observation. <script>unsafe()</script>';
function worker() {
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
}
async function setup(page: Page) {
  await page.goto('/sources');
  await page.getByRole('button', { name: 'Open local workspace' }).click();
  await page.getByLabel('Text, Markdown or PDF file').setInputFiles({
    name: 'preserved.md',
    mimeType: 'text/markdown',
    buffer: Buffer.from(original),
  });
  await page.getByLabel('Source title').fill('Versioned synthetic reading');
  await page
    .getByRole('button', { name: 'Import source', exact: true })
    .click();
  await expect(page).toHaveURL(/\/sources\/[^/]+$/);
  worker();
  await expect(page.getByLabel('Source text', { exact: true })).toHaveText(
    original,
    { timeout: 10000 },
  );
  const id = new URL(page.url()).pathname.split('/').pop()!;
  const source = await (await page.request.get(`${api}/sources/${id}`)).json();
  return { source, path: `${api}/sources/${id}`, url: `/sources/${id}` };
}
async function select(page: Page, body = updated, name = 'revised.md') {
  await page.getByLabel('Replacement file', { exact: true }).setInputFiles({
    name,
    mimeType: name.endsWith('.pdf') ? 'application/pdf' : 'text/markdown',
    buffer: Buffer.from(body),
  });
  await expect(
    page.getByRole('button', { name: 'Accept replacement', exact: true }),
  ).toBeEnabled();
}
async function download(page: Page, label: string) {
  const received = page.waitForEvent('download');
  await page.getByRole('link', { name: label, exact: true }).click();
  return readFile((await (await received).path())!, 'utf8');
}
async function accessible(page: Page) {
  expect(
    (
      await new AxeBuilder({ page })
        .withTags(['wcag2a', 'wcag2aa', 'wcag21aa', 'wcag22aa'])
        .analyze()
    ).violations,
  ).toEqual([]);
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBe(true);
}
test.beforeEach(async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'reduce' });
});

test('replacement and reprocessing preserve note quotations, reader history and exact original downloads', async ({
  page,
}, testInfo) => {
  const { source, path, url } = await setup(page);
  const note = await (
    await page.request.post(api + '/notes', {
      headers: { ...headers, 'Idempotency-Key': crypto.randomUUID() },
      data: {
        title: 'Version evidence notebook',
        markdown_body: 'My independent interpretation.',
      },
    })
  ).json();
  await page
    .getByRole('button', { name: 'Add annotation', exact: true })
    .click();
  await page
    .getByLabel('Exact quote from this passage')
    .fill('Café 𝄞 学習. Exact earlier evidence.');
  await page
    .getByLabel('Your commentary', { exact: true })
    .fill('Keep this earlier observation.');
  const picker = page.getByLabel('Attach to a note (optional)');
  for (let index = 0; index < 10; index++) {
    const response = page.waitForResponse(
      (response) =>
        response.url().includes('/annotations/note-candidates') &&
        response.request().method() === 'GET',
    );
    await page
      .getByRole('button', {
        name: index === 0 ? 'Refresh note choices' : 'Load more note choices',
        exact: true,
      })
      .click();
    const choices = await (await response).json();
    if (choices.items.length)
      await expect(
        picker.locator(`option[value="${choices.items.at(-1).id}"]`),
      ).toHaveCount(1);
    if (await picker.locator(`option[value="${note.id}"]`).count()) break;
  }
  await picker.selectOption(note.id);
  await page
    .getByRole('button', { name: 'Save annotation', exact: true })
    .click();
  await expect(
    page.getByText('Annotation saved to server.', { exact: true }),
  ).toBeVisible();
  await select(page);
  await page
    .getByRole('button', { name: 'Accept replacement', exact: true })
    .click();
  const versions = page.getByRole('region', {
    name: 'Source versions',
    exact: true,
  });
  await expect(versions.getByRole('status')).toContainText('Update accepted.');
  await expect(page.getByLabel('Source text', { exact: true })).toHaveText(
    original,
  );
  expect(await download(page, 'Download reader original ↗')).toBe(original);
  expect(await download(page, 'Download original ↗')).toBe(updated);
  worker();
  await expect(
    page.getByRole('link', { name: 'Open current reader', exact: true }),
  ).toBeVisible({ timeout: 10000 });
  await page
    .getByRole('link', { name: 'Open current reader', exact: true })
    .click();
  await expect(page.getByLabel('Source text', { exact: true })).toHaveText(
    updated,
  );
  expect(await page.locator('.source-text script').count()).toBe(0);
  await page.getByText('Published reader history', { exact: true }).click();
  await expect(versions.locator('.source-history li')).toHaveCount(2);
  await versions.scrollIntoViewIfNeeded();
  await page.screenshot({
    path: testInfo.outputPath('source-versions-desktop.png'),
  });
  await page
    .getByRole('button', { name: 'Reprocess original', exact: true })
    .click();
  await expect(versions.getByRole('status')).toContainText('Update accepted.');
  worker();
  await expect(
    page.getByRole('link', { name: 'Open current reader', exact: true }),
  ).toBeVisible({ timeout: 10000 });
  await expect(versions.locator('.source-history li')).toHaveCount(3);
  await page.goto('/notes/' + note.id);
  await expect(page.getByLabel('Note body in Markdown')).toHaveValue(
    'My independent interpretation.',
  );
  const evidence = page.getByRole('region', {
    name: 'Attached source evidence',
    exact: true,
  });
  await expect(evidence).toContainText('Café 𝄞 学習. Exact earlier evidence.');
  await evidence
    .getByRole('link', { name: 'Open quoted passage', exact: true })
    .click();
  await expect(page.locator('.source-text mark')).toHaveText(
    'Café 𝄞 学習. Exact earlier evidence.',
  );
  expect(new URL(page.url()).searchParams.get('generation_id')).toBe(
    source.active_generation_id,
  );
  expect(await download(page, 'Download reader original ↗')).toBe(original);
  await page.setViewportSize({ width: 320, height: 800 });
  await page.getByText('Published reader history', { exact: true }).click();
  await accessible(page);
  await page
    .getByRole('region', { name: 'Source versions', exact: true })
    .scrollIntoViewIfNeeded();
  await page.screenshot({
    path: testInfo.outputPath('source-versions-mobile.png'),
  });
  const current = await (await page.request.get(path)).json();
  expect(current.current_revision_id).not.toBe(source.current_revision_id);
  await page.goto(url);
});

test('lost replacement and reprocessing responses retry their accepted operation without creating extra versions', async ({
  page,
}) => {
  const { path } = await setup(page);
  const keys: string[] = [];
  await page.route('**' + path + '/revisions', async (route) => {
    keys.push(route.request().headers()['idempotency-key']!);
    if (keys.length === 1) {
      await route.fetch();
      await route.abort('failed');
    } else await route.continue();
  });
  await select(page);
  await page
    .getByRole('button', { name: 'Accept replacement', exact: true })
    .click();
  await expect(page.getByRole('alert')).toContainText('not confirmed');
  await expect(
    page.getByLabel('Replacement file', { exact: true }),
  ).toBeDisabled();
  await page.getByRole('button', { name: 'Retry update', exact: true }).click();
  await expect(
    page
      .getByRole('region', { name: 'Source versions', exact: true })
      .getByRole('status'),
  ).toContainText('Update accepted.');
  expect(keys).toHaveLength(2);
  expect(keys[0]).toBe(keys[1]);
  worker();
  await page.reload();
  await expect(page.getByLabel('Source text', { exact: true })).toHaveText(
    updated,
  );
  const reprocessKeys: string[] = [];
  await page.route('**' + path + '/reprocess', async (route) => {
    reprocessKeys.push(route.request().headers()['idempotency-key']!);
    if (reprocessKeys.length === 1) {
      await route.fetch();
      await route.abort('failed');
    } else await route.continue();
  });
  await page
    .getByRole('button', { name: 'Reprocess original', exact: true })
    .click();
  await expect(page.getByRole('alert')).toContainText('not confirmed');
  await page.getByRole('button', { name: 'Retry update', exact: true }).click();
  await expect(
    page
      .getByRole('region', { name: 'Source versions', exact: true })
      .getByRole('status'),
  ).toContainText('Update accepted.');
  expect(reprocessKeys).toHaveLength(2);
  expect(reprocessKeys[0]).toBe(reprocessKeys[1]);
  worker();
  const history = await (await page.request.get(path + '/generations')).json();
  expect(history.items).toHaveLength(3);
});

test('two-tab replacement conflict keeps the file and navigation drafts; mobile controls remain accessible', async ({
  page,
  context,
}) => {
  const { url } = await setup(page);
  const other = await context.newPage();
  await other.goto(url);
  await select(other, 'A competing synthetic replacement.', 'competing.txt');
  await select(page);
  await page
    .getByRole('button', { name: 'Accept replacement', exact: true })
    .click();
  await expect(
    page
      .getByRole('region', { name: 'Source versions', exact: true })
      .getByRole('status'),
  ).toContainText('Update accepted.');
  worker();
  await other
    .getByRole('button', { name: 'Accept replacement', exact: true })
    .click();
  await expect(other.getByRole('alert')).toContainText(
    'changed in another tab',
  );
  await expect(
    other.getByRole('button', { name: 'Accept replacement', exact: true }),
  ).toBeDisabled();
  other.once('dialog', (dialog) => dialog.dismiss());
  await other
    .getByRole('link', { name: 'Back to sources', exact: true })
    .click();
  await expect(other).toHaveURL(new RegExp(url + '$'));
  await other.setViewportSize({ width: 320, height: 800 });
  await accessible(other);
  await other
    .getByRole('button', { name: 'Refresh before update', exact: true })
    .click();
  await expect(
    other.getByRole('button', { name: 'Accept replacement', exact: true }),
  ).toBeEnabled();
  await other
    .getByRole('button', { name: 'Accept replacement', exact: true })
    .click();
  await expect(
    other
      .getByRole('region', { name: 'Source versions', exact: true })
      .getByRole('status'),
  ).toContainText('Update accepted.');
  worker();
  await other.close();
});

test('failed replacement keeps the old reader and allows an explicit corrected original', async ({
  page,
}) => {
  const { path } = await setup(page);
  await select(page, '%PDF-1.7\nSynthetic corrupt PDF', 'corrupt.pdf');
  await page
    .getByRole('button', { name: 'Accept replacement', exact: true })
    .click();
  await expect(
    page
      .getByRole('region', { name: 'Source versions', exact: true })
      .getByRole('status'),
  ).toContainText('Update accepted.');
  worker();
  const processing = page.getByRole('region', {
    name: 'Source processing',
    exact: true,
  });
  await expect(processing.getByRole('status')).toContainText(
    'Processing failed',
    { timeout: 10000 },
  );
  await expect(processing).toContainText('could not be read safely');
  await expect(page.getByLabel('Source text', { exact: true })).toHaveText(
    original,
  );
  expect(await download(page, 'Download reader original ↗')).toBe(original);
  expect(await download(page, 'Download original ↗')).toContain('%PDF-1.7');
  await select(page);
  await page
    .getByRole('button', { name: 'Accept replacement', exact: true })
    .click();
  await expect(processing.getByRole('status')).toContainText('Updating');
  worker();
  await page.reload();
  await expect(page.getByLabel('Source text', { exact: true })).toHaveText(
    updated,
  );
  const history = await (await page.request.get(path + '/generations')).json();
  expect(history.items).toHaveLength(2);
});
