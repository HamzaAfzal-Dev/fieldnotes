import { test, expect, type Page } from '@playwright/test';
import { execFileSync } from 'node:child_process';
import AxeBuilder from '@axe-core/playwright';
const base = '/api/v1/workspaces/local-workspace';
const headers = { Origin: 'http://127.0.0.1:5181' };
const body =
  '# Original\n\nBefore 𝄞. Café 𝄞 学習 exact evidence.\n\nAgain: Café 𝄞 学習 exact evidence.\n<script>window.injected = true</script>';
const quote = 'Café 𝄞 学習 exact evidence.';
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
  await expect(
    page.getByRole('heading', { name: 'Your sources.', exact: true }),
  ).toBeVisible();
  const note = await (
    await page.request.post(base + '/notes', {
      headers: { ...headers, 'Idempotency-Key': crypto.randomUUID() },
      data: {
        title: 'Annotation notebook ' + Date.now(),
        markdown_body: 'My independent authored words.',
      },
    })
  ).json();
  const imported = await page.request.post(base + '/imports', {
    headers: { ...headers, 'Idempotency-Key': crypto.randomUUID() },
    multipart: {
      title: 'Synthetic annotation reading',
      file: {
        name: 'annotation-reading.md',
        mimeType: 'text/markdown',
        buffer: Buffer.from(body),
      },
    },
  });
  expect(imported.status()).toBe(202);
  const source = await imported.json();
  worker();
  await page.goto('/sources/' + source.id);
  await expect(page.getByLabel('Source text', { exact: true })).toContainText(
    'Café 𝄞 学習',
  );
  await expect(
    page.getByRole('button', { name: 'Add annotation', exact: true }),
  ).toBeVisible();
  return { note, source };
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
test.beforeEach(async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'reduce' });
});

test('keyboard annotation chooses an exact Unicode occurrence, attaches evidence and reopens its highlight', async ({
  page,
}, testInfo) => {
  const { note, source } = await setup(page);
  await page
    .getByRole('button', { name: 'Add annotation', exact: true })
    .focus();
  await page.keyboard.press('Enter');
  await expect(page.getByLabel('Exact quote from this passage')).toBeFocused();
  await page.getByLabel('Exact quote from this passage').fill(quote);
  await expect(
    page.getByRole('button', { name: 'Save annotation', exact: true }),
  ).toBeDisabled();
  const start = Array.from(body.slice(0, body.lastIndexOf(quote))).length;
  await page.getByLabel('Quote occurrence').selectOption(String(start));
  await page
    .getByLabel('Your commentary', { exact: true })
    .fill('My interpretation <script>unsafe()</script> stays authored.');
  await page.getByLabel('Attach to a note (optional)').selectOption(note.id);
  await accessible(page);
  await page.screenshot({
    path: testInfo.outputPath('annotation-form-desktop.png'),
  });
  await page
    .getByRole('button', { name: 'Save annotation', exact: true })
    .click();
  await expect(
    page.getByText('Annotation saved to server.', { exact: true }),
  ).toBeVisible();
  const listing = await (
    await page.request.get(base + '/annotations?source_id=' + source.id)
  ).json();
  expect(listing.items).toHaveLength(1);
  expect(listing.items[0].start_char).toBe(start);
  expect(listing.items[0].exact_quote).toBe(quote);
  expect(
    (await (await page.request.get(base + '/notes/' + note.id)).json())
      .revision_id,
  ).toBe(note.revision_id);
  await page.getByRole('link', { name: note.title, exact: true }).click();
  await expect(page.getByLabel('Note body in Markdown')).toHaveValue(
    'My independent authored words.',
  );
  const evidence = page.getByRole('region', {
    name: 'Attached source evidence',
    exact: true,
  });
  await expect(evidence).toContainText(quote);
  expect(await evidence.locator('script').count()).toBe(0);
  await evidence
    .getByRole('link', { name: 'Open quoted passage', exact: true })
    .click();
  await expect(page.locator('.source-text mark')).toHaveText(quote);
  expect(new URL(page.url()).searchParams.get('start_char')).toBe(
    String(start),
  );
  await page.setViewportSize({ width: 320, height: 800 });
  await accessible(page);
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBe(true);
  await page.locator('.saved-annotation').scrollIntoViewIfNeeded();
  await page.screenshot({ path: testInfo.outputPath('annotation-mobile.png') });
  await page.goto('/notes/' + note.id);
  expect(
    (
      await page.request.delete(base + '/sources/' + source.id, {
        headers: { ...headers, 'If-Match': `"${source.current_revision_id}"` },
      })
    ).status(),
  ).toBe(202);
  await page
    .getByRole('button', { name: 'Refresh evidence', exact: true })
    .click();
  await expect(evidence).toContainText('Source unavailable.');
  await expect(evidence).not.toContainText(quote);
  await expect(page.getByLabel('Note body in Markdown')).toHaveValue(
    'My independent authored words.',
  );
  worker();
});

test('selected text uses code-point offsets and an unconfirmed create retries its original key', async ({
  page,
}) => {
  const { source } = await setup(page);
  await page
    .getByLabel('Source text', { exact: true })
    .evaluate((element, selected) => {
      const text = element.firstChild!;
      const offset = text.textContent!.indexOf(selected);
      const range = document.createRange();
      range.setStart(text, offset);
      range.setEnd(text, offset + selected.length);
      const selection = window.getSelection()!;
      selection.removeAllRanges();
      selection.addRange(range);
    }, quote);
  await page
    .getByRole('button', { name: 'Use selected text', exact: true })
    .click();
  await expect(page.getByLabel('Exact quote from this passage')).toHaveValue(
    quote,
  );
  await page
    .getByLabel('Your commentary', { exact: true })
    .fill('My retained draft.');
  const keys: string[] = [],
    payloads: string[] = [];
  let first = true;
  await page.route('**/api/v1/workspaces/*/annotations', async (route) => {
    if (route.request().method() !== 'POST') return route.continue();
    keys.push(route.request().headers()['idempotency-key']);
    payloads.push(route.request().postData()!);
    if (first) {
      first = false;
      await route.fetch();
      await route.abort();
    } else await route.continue();
  });
  await page
    .getByRole('button', { name: 'Save annotation', exact: true })
    .click();
  await expect(page.getByRole('alert')).toContainText(
    'Save was not confirmed.',
  );
  await expect(page.getByLabel('Your commentary', { exact: true })).toHaveValue(
    'My retained draft.',
  );
  await expect(
    page.getByLabel('Your commentary', { exact: true }),
  ).toBeDisabled();
  await page
    .getByRole('button', { name: 'Retry annotation save', exact: true })
    .click();
  await expect(
    page.getByText('Annotation saved to server.', { exact: true }),
  ).toBeVisible();
  expect(new Set(keys).size).toBe(1);
  expect(new Set(payloads).size).toBe(1);
  const saved = await (
    await page.request.get(base + '/annotations?source_id=' + source.id)
  ).json();
  expect(saved.items).toHaveLength(1);
  expect(saved.items[0].start_char).toBe(
    Array.from(body.slice(0, body.indexOf(quote))).length,
  );
});

test('conflicting commentary preserves the draft and removal requires explicit confirmation', async ({
  page,
}) => {
  const { source } = await setup(page);
  await page
    .getByRole('button', { name: 'Add annotation', exact: true })
    .click();
  await page.getByLabel('Exact quote from this passage').fill('Before 𝄞.');
  await page
    .getByLabel('Your commentary', { exact: true })
    .fill('First commentary.');
  await page
    .getByRole('button', { name: 'Save annotation', exact: true })
    .click();
  await expect(
    page.getByText('Annotation saved to server.', { exact: true }),
  ).toBeVisible();
  const saved = (
    await (
      await page.request.get(base + '/annotations?source_id=' + source.id)
    ).json()
  ).items[0];
  await page
    .getByRole('button', { name: 'Edit annotation', exact: true })
    .click();
  await page
    .getByLabel('Your commentary', { exact: true })
    .fill('My losing commentary draft.');
  expect(
    (
      await page.request.put(base + '/annotations/' + saved.id, {
        headers: { ...headers, 'If-Match': `"${saved.revision_id}"` },
        data: { commentary: 'Saved from another tab.' },
      })
    ).status(),
  ).toBe(200);
  await page
    .getByRole('button', { name: 'Save annotation', exact: true })
    .click();
  await expect(page.getByRole('alert')).toContainText(
    'Your commentary draft is preserved.',
  );
  await expect(page.getByLabel('Your commentary', { exact: true })).toHaveValue(
    'My losing commentary draft.',
  );
  page.once('dialog', (dialog) => dialog.accept());
  await page
    .getByRole('button', {
      name: 'Load saved annotation (discard draft)',
      exact: true,
    })
    .click();
  await expect(page.getByLabel('Your commentary', { exact: true })).toHaveValue(
    'Saved from another tab.',
  );
  await page
    .getByRole('button', { name: 'Discard annotation draft', exact: true })
    .click();
  await page
    .getByRole('button', { name: 'Refresh annotations', exact: true })
    .click();
  await expect(page.locator('.annotation-commentary')).toHaveText(
    'Saved from another tab.',
  );
  await page
    .getByRole('button', { name: 'Remove annotation', exact: true })
    .click();
  await page
    .getByRole('button', { name: 'Remove permanently', exact: true })
    .click();
  await expect(
    page.getByText('Annotation removed.', { exact: true }),
  ).toBeVisible();
  await expect(page.locator('.saved-annotation')).toHaveCount(0);
});
