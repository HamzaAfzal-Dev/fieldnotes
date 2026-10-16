import { test, expect, type Page } from '@playwright/test';
import { execFileSync } from 'node:child_process';
import { readFile } from 'node:fs/promises';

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
test.beforeEach(async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'reduce' });
});

async function openSources(page: Page) {
  await page.goto('/sources');
  await page.getByRole('button', { name: 'Open local workspace' }).click();
  await expect(
    page.getByRole('heading', { name: 'Your sources.' }),
  ).toBeVisible();
  await expect(page.getByLabel('Text, Markdown or PDF file')).toBeEnabled();
}
async function select(page: Page, title: string, body: string) {
  await page.getByLabel('Text, Markdown or PDF file').setInputFiles({
    name: 'synthetic-reading.md',
    mimeType: 'text/markdown',
    buffer: Buffer.from(body),
  });
  await page.getByLabel('Source title').fill(title);
}
async function submit(page: Page) {
  await page
    .getByRole('button', { name: 'Import source', exact: true })
    .click();
  await expect(page).toHaveURL(/\/sources\/[^/]+$/);
}
async function axe(page: Page) {
  const { default: AxeBuilder } = await import('@axe-core/playwright');
  expect(
    (
      await new AxeBuilder({ page })
        .withTags(['wcag2a', 'wcag2aa', 'wcag21aa', 'wcag22aa'])
        .analyze()
    ).violations,
  ).toEqual([]);
}

test('capture, worker publication, pinned segments, safe reader and original download', async ({
  page,
}, testInfo) => {
  const errors: string[] = [];
  page.on('pageerror', (error) => errors.push(error.message));
  await openSources(page);
  const body =
    '\ufeff# Synthetic reading\r\nCafe\u0301 🌿 学習\r\n<script>window.injected = true</script>\r\n' +
    'An imported paragraph.\r\n'.repeat(800);
  await select(page, 'A trail back to the original', body);
  await page.screenshot({
    path: testInfo.outputPath('source-capture-desktop.png'),
  });
  await submit(page);
  await expect(
    page.getByRole('region', { name: 'Source processing' }).getByRole('status'),
  ).toContainText('Waiting to process');
  worker();
  await expect(page.getByLabel('Source text')).toContainText('Café 🌿 学習', {
    timeout: 10000,
  });
  await expect(page.getByLabel('Source text')).toContainText(
    '<script>window.injected = true</script>',
  );
  expect(await page.locator('.source-text script').count()).toBe(0);
  expect(await page.evaluate(() => 'injected' in window)).toBe(false);
  await expect(
    page.getByRole('region', { name: 'Source processing' }).getByRole('status'),
  ).toContainText('Ready · keyword search');
  await axe(page);
  await page.screenshot({
    path: testInfo.outputPath('source-reader-desktop.png'),
  });
  await page.getByRole('button', { name: 'Next segment' }).click();
  await expect(
    page.getByRole('navigation', { name: 'Reader segments' }),
  ).toContainText('16,001');
  await page.getByRole('button', { name: 'Previous segment' }).click();
  await expect(page.getByLabel('Source text')).toContainText(
    '# Synthetic reading',
  );
  const download = page.waitForEvent('download');
  await page.getByRole('link', { name: 'Download original' }).click();
  const original = await download;
  expect(original.suggestedFilename()).toBe('synthetic-reading.md');
  expect(await readFile((await original.path())!)).toEqual(Buffer.from(body));
  await page.reload();
  await expect(page.getByLabel('Source text')).toContainText('Café 🌿 学習');
  expect(errors).toEqual([]);
});

test('lost upload response preserves selection and retries the same durable capture', async ({
  page,
}) => {
  await openSources(page);
  const title = 'Lost import response ' + Date.now();
  await select(
    page,
    title,
    'Synthetic import whose accepted response is lost.',
  );
  let first = true;
  const keys: string[] = [];
  await page.route('**/api/v1/workspaces/*/imports', async (route) => {
    keys.push(route.request().headers()['idempotency-key']);
    if (first) {
      first = false;
      await route.fetch();
      await route.abort('connectionreset');
    } else await route.continue();
  });
  await page
    .getByRole('button', { name: 'Import source', exact: true })
    .click();
  await expect(page.getByRole('alert')).toContainText(
    'Upload was not confirmed',
  );
  await expect(page.getByLabel('Source title')).toHaveValue(title);
  await submit(page);
  expect(keys).toHaveLength(2);
  expect(keys[0]).toBe(keys[1]);
  await page.getByRole('button', { name: 'Cancel processing' }).click();
  await expect(
    page.getByRole('region', { name: 'Source processing' }).getByRole('status'),
  ).toContainText('Processing cancelled');
  await page.getByRole('button', { name: 'Retry processing' }).click();
  worker();
  await expect(page.getByLabel('Source text')).toContainText(
    'Synthetic import',
    { timeout: 10000 },
  );
  await page
    .getByRole('link', { name: 'Back to sources', exact: true })
    .click();
  await expect(
    page.locator('.source-row').filter({ hasText: title }),
  ).toHaveCount(1);
});

test('unsupported files stay unsaved, import drafts require explicit discard, and mobile capture is accessible', async ({
  page,
}, testInfo) => {
  await openSources(page);
  await page.setViewportSize({ width: 320, height: 800 });
  await page.getByLabel('Text, Markdown or PDF file').setInputFiles({
    name: 'not-a-text.pdf',
    mimeType: 'application/pdf',
    buffer: Buffer.from('invalid synthetic PDF header'),
  });
  await page.getByLabel('Source title').fill('Rejected synthetic PDF');
  await page
    .getByRole('button', { name: 'Import source', exact: true })
    .click();
  await expect(page.getByRole('alert')).toContainText(
    'PDF with a valid PDF header',
  );
  await axe(page);
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBe(true);
  await page.screenshot({
    path: testInfo.outputPath('source-capture-mobile.png'),
  });
  await page.getByRole('link', { name: 'Your authored notes' }).click();
  await expect(
    page.getByText('Your import has not been submitted.', { exact: false }),
  ).toBeVisible();
  await page.getByRole('button', { name: 'Keep selection' }).click();
  await expect(page.getByLabel('Source title')).toHaveValue(
    'Rejected synthetic PDF',
  );
  await page.getByRole('link', { name: 'Your authored notes' }).click();
  await page.getByRole('button', { name: 'Discard and leave' }).click();
  await expect(page).toHaveURL(/\/library$/);
});

test('mobile reader and delete confirmation restore focus and finish durable erasure', async ({
  page,
}, testInfo) => {
  await openSources(page);
  await select(
    page,
    'Synthetic mobile erasure',
    'A short synthetic original. 🌿',
  );
  await submit(page);
  worker();
  await expect(page.getByLabel('Source text')).toBeVisible({ timeout: 10000 });
  const sourceUrl = page.url();
  await page.setViewportSize({ width: 320, height: 800 });
  await axe(page);
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBe(true);
  await page.screenshot({
    path: testInfo.outputPath('source-reader-mobile.png'),
  });
  await page
    .getByRole('button', { name: 'Delete source', exact: true })
    .click();
  await expect(page.getByRole('button', { name: 'Keep source' })).toBeFocused();
  await page.keyboard.press('Shift+Tab');
  await expect(
    page.getByRole('button', { name: 'Delete permanently' }),
  ).toBeFocused();
  await axe(page);
  await page.keyboard.press('Escape');
  await expect(
    page.getByRole('button', { name: 'Delete source', exact: true }),
  ).toBeFocused();
  await page
    .getByRole('button', { name: 'Delete source', exact: true })
    .click();
  await page.getByRole('button', { name: 'Delete permanently' }).click();
  await expect(
    page.getByRole('heading', { name: 'Source deleted.' }),
  ).toBeVisible();
  await expect(page.getByRole('status')).toContainText(
    'Cleanup of its original and reader text is pending',
  );
  worker();
  await expect(page.getByRole('status')).toContainText(
    'The stored original and reader text have been cleaned up',
    { timeout: 10000 },
  );
  await page.reload();
  await expect(
    page.getByRole('heading', { name: 'Source deleted.' }),
  ).toBeVisible();
  await page.goto(sourceUrl);
  await expect(page.getByRole('alert')).toContainText(
    'unavailable or has been deleted',
  );
});

function pdfFixture(kind: 'reader' | 'encrypted' | 'scanned'): Buffer {
  const expression =
    kind === 'reader'
      ? 'research_pdf(blank_middle=True)'
      : `unsupported_pdf('${kind}')`;
  return execFileSync(
    'uv',
    [
      'run',
      '--project',
      'services/api',
      'python',
      '-c',
      `import sys; from tests.pdf_fixtures import research_pdf, unsupported_pdf; sys.stdout.buffer.write(${expression})`,
    ],
    { stdio: ['ignore', 'pipe', 'pipe'] },
  );
}

test('PDF capture reads original pages with pinned provenance, safe text and accessible mobile controls', async ({
  page,
}, testInfo) => {
  await openSources(page);
  await page.getByLabel('Text, Markdown or PDF file').setInputFiles({
    name: 'synthetic-paper.pdf',
    mimeType: 'application/pdf',
    buffer: pdfFixture('reader'),
  });
  await page
    .getByLabel('Source title')
    .fill('Synthetic evidence across PDF pages');
  await submit(page);
  worker();
  await expect(
    page.getByRole('combobox', { name: 'PDF page', exact: true }),
  ).toHaveValue('1', {
    timeout: 10000,
  });
  await expect(page.getByLabel('Source text')).toContainText('Café');
  await expect(
    page.getByText('IMPORTED SOURCE · PDF', { exact: true }),
  ).toBeVisible();
  await expect(
    page.getByText(/PDF text may change reading order/),
  ).toBeVisible();
  await page.screenshot({
    path: testInfo.outputPath('pdf-reader-desktop.png'),
  });
  await page.route('**/api/v1/workspaces/*/sources/*/text?**', (route) =>
    route.abort('internetdisconnected'),
  );
  await page
    .getByRole('combobox', { name: 'PDF page', exact: true })
    .selectOption('3');
  await expect(page.getByRole('alert')).toContainText(
    'Reader text could not be loaded',
  );
  await expect(
    page.getByRole('combobox', { name: 'PDF page', exact: true }),
  ).toHaveValue('1');
  await expect(page.getByLabel('Source text')).toContainText('Café');
  await page.unroute('**/api/v1/workspaces/*/sources/*/text?**');
  await page.getByRole('button', { name: 'Next page', exact: true }).click();
  await expect(
    page.getByRole('combobox', { name: 'PDF page', exact: true }),
  ).toHaveValue('2');
  await expect(
    page.getByText(/No text was extracted on this page/),
  ).toBeVisible();
  const textRequests: URL[] = [];
  page.on('request', (request) => {
    if (request.url().includes('/text?'))
      textRequests.push(new URL(request.url()));
  });
  await page
    .getByRole('combobox', { name: 'PDF page', exact: true })
    .selectOption('3');
  await expect(page.getByLabel('Source text')).toContainText('Second reading');
  await expect(page.getByLabel('Source text')).toContainText(
    '<script>window.injected = true</script>',
  );
  expect(await page.locator('.source-text script').count()).toBe(0);
  await page
    .getByRole('button', { name: 'Previous page', exact: true })
    .click();
  await expect(
    page.getByRole('combobox', { name: 'PDF page', exact: true }),
  ).toHaveValue('2');
  expect(textRequests.length).toBeGreaterThanOrEqual(2);
  expect(
    new Set(textRequests.map((url) => url.searchParams.get('generation_id')))
      .size,
  ).toBe(1);
  expect(textRequests[0].searchParams.get('generation_id')).toBeTruthy();
  await page.setViewportSize({ width: 320, height: 800 });
  await page
    .getByRole('combobox', { name: 'PDF page', exact: true })
    .selectOption('3');
  await axe(page);
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBe(true);
  await page.screenshot({ path: testInfo.outputPath('pdf-reader-mobile.png') });
  await page.reload();
  await expect(
    page.getByRole('combobox', { name: 'PDF page', exact: true }),
  ).toHaveValue('1');
  await page
    .getByRole('button', { name: 'Delete source', exact: true })
    .click();
  await page.getByRole('button', { name: 'Delete permanently' }).click();
  worker();
  await expect(page.getByRole('status')).toContainText(
    'The stored original and reader text have been cleaned up',
    { timeout: 10000 },
  );
});

test('encrypted, scanned and corrupt PDFs show durable actionable failure states', async ({
  page,
}) => {
  await openSources(page);
  const cases = [
    {
      name: 'encrypted',
      body: pdfFixture('encrypted'),
      message: 'This PDF is encrypted.',
    },
    {
      name: 'scanned',
      body: pdfFixture('scanned'),
      message: 'This PDF may need OCR',
    },
    {
      name: 'corrupt',
      body: Buffer.from('%PDF-1.7\ninvalid synthetic body'),
      message: 'This PDF could not be read safely.',
    },
  ];
  for (const fixture of cases) {
    await page.getByLabel('Text, Markdown or PDF file').setInputFiles({
      name: `${fixture.name}.pdf`,
      mimeType: 'application/pdf',
      buffer: fixture.body,
    });
    await submit(page);
    worker();
    await expect(page.getByText(fixture.message, { exact: false })).toBeVisible(
      { timeout: 10000 },
    );
    await expect(
      page.getByRole('button', { name: 'Retry processing' }),
    ).toHaveCount(0);
    await expect(page.getByLabel('Source text')).toHaveCount(0);
    await page.reload();
    await expect(
      page.getByText(fixture.message, { exact: false }),
    ).toBeVisible();
    await page
      .getByRole('link', { name: 'Back to sources', exact: true })
      .click();
  }
});
