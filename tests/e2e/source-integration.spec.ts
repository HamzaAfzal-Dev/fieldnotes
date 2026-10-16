import { test, expect, type Page } from '@playwright/test';
import { execFileSync } from 'node:child_process';
import AxeBuilder from '@axe-core/playwright';
const base = '/api/v1/workspaces/local-workspace';
const headers = { Origin: 'http://127.0.0.1:5181' };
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
  const word = 'integrationtrail' + Date.now();
  const response = await page.request.post(base + '/imports', {
    headers: { ...headers, 'Idempotency-Key': crypto.randomUUID() },
    multipart: {
      title: 'Organized source ' + word,
      file: {
        name: 'source.md',
        mimeType: 'text/markdown',
        buffer: Buffer.from('A ' + word + ' passage. Café 𝄞'),
      },
    },
  });
  expect(response.status()).toBe(202);
  const source = await response.json();
  worker();
  const note = await (
    await page.request.post(base + '/notes', {
      headers: { ...headers, 'Idempotency-Key': crypto.randomUUID() },
      data: {
        title: 'Connected note ' + word,
        markdown_body: 'My independent authored words.',
      },
    })
  ).json();
  await page.goto('/sources/' + source.id);
  await expect(page.getByLabel('Source text', { exact: true })).toContainText(
    word,
  );
  return { source, note, word };
}
async function chooseTarget(
  section: ReturnType<Page['getByRole']>,
  id: string,
) {
  const picker = section.getByRole('combobox', {
    name: 'Item to connect',
    exact: true,
  });
  for (let pageNumber = 0; pageNumber < 10; pageNumber++) {
    await expect(picker).toBeEnabled();
    if (await picker.locator(`option[value="${id}"]`).count()) {
      await picker.selectOption(id);
      return;
    }
    await section
      .getByRole('button', { name: 'Load more item choices', exact: true })
      .click();
  }
  throw new Error(
    'Expected synthetic target was not found in bounded candidate pages.',
  );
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

test('source labels survive reload, filter the source list and search, and label removal preserves reading', async ({
  page,
}, testInfo) => {
  const { source, word } = await setup(page);
  const collection = await (
    await page.request.post(base + '/collections', {
      headers,
      data: { name: 'Reading ' + word },
    })
  ).json();
  const tag = await (
    await page.request.post(base + '/tags', {
      headers,
      data: { name: 'Reference ' + word },
    })
  ).json();
  await page.reload();
  await page.locator('.note-organization summary').click();
  await page
    .getByRole('checkbox', { name: collection.name, exact: true })
    .check();
  await page.getByRole('checkbox', { name: tag.name, exact: true }).check();
  await page
    .getByRole('button', { name: 'Save organization', exact: true })
    .click();
  await expect(
    page.getByText('Organization saved.', { exact: true }),
  ).toBeVisible();
  await accessible(page);
  await page.screenshot({
    path: testInfo.outputPath('source-organization-desktop.png'),
  });
  await page
    .getByRole('link', { name: 'Back to sources', exact: true })
    .click();
  await page
    .getByRole('combobox', { name: 'Collection', exact: true })
    .selectOption(collection.id);
  await page
    .getByRole('combobox', { name: 'Tag', exact: true })
    .selectOption(tag.id);
  await expect(page.locator('.source-row')).toHaveCount(1);
  await expect(page.locator('.source-row')).toContainText(source.title);
  await page.getByRole('link', { name: 'Search', exact: true }).click();
  await page.getByLabel('Words or phrase', { exact: true }).fill(word);
  await page
    .getByRole('combobox', { name: 'Search in', exact: true })
    .selectOption('source');
  await page
    .getByRole('combobox', { name: 'Collection', exact: true })
    .selectOption(collection.id);
  await page
    .getByRole('combobox', { name: 'Tag', exact: true })
    .selectOption(tag.id);
  await page.getByRole('button', { name: 'Search', exact: true }).click();
  await expect(page.locator('.search-result')).toHaveCount(1);
  expect(
    (
      await page.request.delete(base + '/tags/' + tag.id, {
        headers: { ...headers, 'If-Match': `"${tag.revision_id}"` },
      })
    ).status(),
  ).toBe(204);
  await page.goto('/sources/' + source.id);
  await expect(page.getByLabel('Source text', { exact: true })).toContainText(
    word,
  );
  const organization = await (
    await page.request.get(base + '/sources/' + source.id + '/organization')
  ).json();
  expect(organization.tag_ids).toEqual([]);
});

test('authored source-to-note connection has a backlink, safe explanation and explicit removal', async ({
  page,
}, testInfo) => {
  const { source, note } = await setup(page);
  const section = page.getByRole('region', {
    name: 'Source connections',
    exact: true,
  });
  await section.locator('summary').click();
  await chooseTarget(section, note.id);
  await section
    .getByRole('combobox', { name: 'Relation from this item', exact: true })
    .selectOption('supports');
  await section
    .getByLabel('Your explanation (optional)', { exact: true })
    .fill('My reading <script>unsafe()</script> connects these ideas.');
  await section
    .getByRole('button', { name: 'Save connection', exact: true })
    .click();
  await expect(section.getByRole('status')).toContainText('Connection saved.');
  await expect(section.locator('.connection-direction')).toContainText(
    'Outgoing',
  );
  expect(await section.locator('.connection-explanation script').count()).toBe(
    0,
  );
  await section.getByRole('link', { name: note.title, exact: true }).click();
  await expect(page.getByLabel('Note body in Markdown')).toHaveValue(
    'My independent authored words.',
  );
  await expect(section.locator('.connection-direction')).toContainText(
    'Incoming',
  );
  await expect(
    section.getByRole('link', { name: source.title, exact: true }),
  ).toBeVisible();
  await page.setViewportSize({ width: 320, height: 800 });
  await accessible(page);
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBe(true);
  await section.scrollIntoViewIfNeeded();
  await page.screenshot({
    path: testInfo.outputPath('source-connection-mobile.png'),
  });
  await section
    .getByRole('button', {
      name: 'Remove connection with ' + source.title,
      exact: true,
    })
    .click();
  await section
    .getByRole('button', { name: 'Confirm removal', exact: true })
    .click();
  await expect(section.locator('.connection-title')).toHaveCount(0);
  expect(
    (await (await page.request.get(base + '/notes/' + note.id)).json())
      .revision_id,
  ).toBe(note.revision_id);
});

test('stale source labels retain selections and source-to-source links retry after a lost response', async ({
  page,
}) => {
  const { source, word } = await setup(page);
  const collection = await (
    await page.request.post(base + '/collections', {
      headers,
      data: { name: 'Conflict ' + word },
    })
  ).json();
  await page.reload();
  await page.locator('.note-organization summary').click();
  await page
    .getByRole('checkbox', { name: collection.name, exact: true })
    .check();
  const current = await (
    await page.request.get(base + '/sources/' + source.id + '/organization')
  ).json();
  expect(
    (
      await page.request.put(base + '/sources/' + source.id + '/organization', {
        headers: { ...headers, 'If-Match': `"${current.metadata_revision}"` },
        data: { collection_ids: [], tag_ids: [] },
      })
    ).status(),
  ).toBe(200);
  await page
    .getByRole('button', { name: 'Save organization', exact: true })
    .click();
  await expect(page.getByRole('alert')).toContainText(
    'Your selection is still here.',
  );
  await expect(
    page.getByRole('checkbox', { name: collection.name, exact: true }),
  ).toBeChecked();
  await page
    .getByRole('button', {
      name: 'Reload organization (discard selection)',
      exact: true,
    })
    .click();
  await expect(
    page.getByRole('checkbox', { name: collection.name, exact: true }),
  ).not.toBeChecked();
  const other = await (
    await page.request.post(base + '/imports', {
      headers: { ...headers, 'Idempotency-Key': crypto.randomUUID() },
      multipart: {
        title: 'Second source ' + word,
        file: {
          name: 'second.md',
          mimeType: 'text/markdown',
          buffer: Buffer.from('Separate source context.'),
        },
      },
    })
  ).json();
  worker();
  const section = page.getByRole('region', {
    name: 'Source connections',
    exact: true,
  });
  await section.locator('summary').click();
  await section
    .getByRole('combobox', { name: 'Connect to', exact: true })
    .selectOption('source');
  await chooseTarget(section, other.id);
  await section
    .getByLabel('Your explanation (optional)', { exact: true })
    .fill('A related source.');
  let first = true;
  const keys: string[] = [];
  await page.route('**/api/v1/workspaces/*/source-links', async (route) => {
    if (route.request().method() !== 'POST') return route.continue();
    keys.push(route.request().headers()['idempotency-key']);
    if (first) {
      first = false;
      await route.fetch();
      await route.abort();
    } else await route.continue();
  });
  await section
    .getByRole('button', { name: 'Save connection', exact: true })
    .click();
  await expect(section.getByRole('alert')).toContainText(
    'Your draft is still here.',
  );
  await section
    .getByRole('button', { name: 'Save connection', exact: true })
    .click();
  await expect(section.getByRole('status')).toContainText('Connection saved.');
  expect(new Set(keys).size).toBe(1);
  await section.getByRole('link', { name: other.title, exact: true }).click();
  await expect(
    section.getByRole('link', { name: source.title, exact: true }),
  ).toBeVisible();
});
