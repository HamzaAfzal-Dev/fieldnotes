import { test, expect, type Page } from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';

async function login(page: Page) {
  await page.goto('/library');
  await page.getByRole('button', { name: 'Open local workspace' }).click();
  await expect(
    page.getByRole('heading', { name: 'Your library.' }),
  ).toBeVisible();
}
async function createNote(page: Page, title: string, body: string) {
  await page.getByRole('button', { name: 'New note', exact: true }).click();
  await page.getByLabel('Note title', { exact: true }).fill(title);
  await page.getByLabel('Note body in Markdown').fill(body);
  await expect(
    page.getByText('Saved to server', { exact: true }),
  ).toBeVisible();
  return page.url();
}
async function prepare(page: Page) {
  await login(page);
  const stamp = Date.now();
  const target = 'Another angle ' + stamp;
  const targetUrl = await createNote(
    page,
    target,
    'The target note has its own words.',
  );
  await page
    .getByRole('link', { name: 'Back to library', exact: true })
    .click();
  const source = 'A question to follow ' + stamp;
  const sourceUrl = await createNote(
    page,
    source,
    'The source note has its own words.',
  );
  await page.locator('.connection-form summary').click();
  await page
    .getByRole('combobox', { name: 'Note to connect', exact: true })
    .selectOption({ label: target });
  await page
    .getByRole('combobox', { name: 'Relation from this note', exact: true })
    .selectOption({ label: 'Supports' });
  return { source, target, sourceUrl, targetUrl };
}

test('authored connection survives reload, appears as a backlink, navigates to the right editor, and removes cleanly', async ({
  page,
}) => {
  const { source, target, sourceUrl } = await prepare(page);
  const explanation =
    'A shared question, viewed from different scales. <script>window.injected=true</script>';
  await page
    .getByRole('textbox', { name: 'Your explanation (optional)', exact: true })
    .fill(explanation);
  await page
    .getByRole('button', { name: 'Save connection', exact: true })
    .click();
  await expect(
    page.getByText('Connection saved.', { exact: true }),
  ).toBeVisible();
  await expect(page.locator('.connection-direction')).toHaveText(
    'Outgoing · This note supports',
  );
  await expect(page.locator('.connection-explanation')).toHaveText(explanation);
  expect(await page.locator('.connection-explanation script').count()).toBe(0);
  await page.reload();
  await expect(page.locator('.connection-title')).toHaveText(target);
  await page.locator('.connection-title').click();
  await expect(page.getByLabel('Note title', { exact: true })).toHaveValue(
    target,
  );
  await expect(page.getByLabel('Note body in Markdown')).toHaveValue(
    'The target note has its own words.',
  );
  await expect(page.locator('.connection-direction')).toHaveText(
    'Incoming · Supports this note',
  );
  await expect(page.locator('.connection-title')).toHaveText(source);
  await page.locator('.connection-title').click();
  await expect(page.getByLabel('Note title', { exact: true })).toHaveValue(
    source,
  );
  await page
    .getByRole('button', {
      name: 'Remove connection with ' + target,
      exact: true,
    })
    .click();
  await page
    .getByRole('button', { name: 'Confirm removal', exact: true })
    .click();
  await expect(
    page.getByText('Connection removed. Both notes are unchanged.', {
      exact: true,
    }),
  ).toBeVisible();
  await expect(
    page.getByRole('heading', { name: 'Connections', exact: true }),
  ).toBeFocused();
  await page.reload();
  await expect(page.locator('.connection-title')).toHaveCount(0);
  await expect(page.getByLabel('Note body in Markdown')).toHaveValue(
    'The source note has its own words.',
  );
  expect(page.url()).toBe(sourceUrl);
});

test('lost response retains the connection draft, reuses its key, and leaves an unsaved note body intact', async ({
  page,
}) => {
  await prepare(page);
  await page
    .getByRole('textbox', { name: 'Your explanation (optional)', exact: true })
    .fill('A connection worth keeping through an outage.');
  const keys: string[] = [];
  let loseResponse = true;
  await page.route('**/api/v1/workspaces/*/links', async (route) => {
    if (route.request().method() !== 'POST') {
      await route.continue();
      return;
    }
    keys.push(route.request().headers()['idempotency-key']);
    if (loseResponse) {
      await route.fetch();
      await route.abort('failed');
    } else await route.continue();
  });
  await page
    .getByRole('button', { name: 'Save connection', exact: true })
    .click();
  await expect(
    page.getByText('Connection was not confirmed.', { exact: false }),
  ).toBeVisible();
  await expect(
    page.getByText('Connection saved.', { exact: true }),
  ).toHaveCount(0);
  await page
    .getByRole('link', { name: 'Back to library', exact: true })
    .click();
  await expect(
    page.getByText('Your draft has unsaved changes.', { exact: true }),
  ).toBeVisible();
  await page.getByRole('button', { name: 'Keep writing', exact: true }).click();
  await expect(
    page.getByRole('textbox', {
      name: 'Your explanation (optional)',
      exact: true,
    }),
  ).toHaveValue('A connection worth keeping through an outage.');
  await page.route('**/api/v1/workspaces/*/notes/*', (route) =>
    route.request().method() === 'PUT'
      ? route.abort('internetdisconnected')
      : route.continue(),
  );
  await page
    .getByLabel('Note body in Markdown')
    .fill('This unsaved authored draft must survive a connection save.');
  await expect(
    page.getByText('Not saved to server', { exact: true }),
  ).toBeVisible();
  loseResponse = false;
  await page
    .getByRole('button', { name: 'Save connection', exact: true })
    .click();
  await expect(
    page.getByText('Connection saved.', { exact: true }),
  ).toBeVisible();
  expect(keys).toHaveLength(2);
  expect(keys[0]).toBe(keys[1]);
  await expect(page.locator('.connection-title')).toHaveCount(1);
  await expect(page.getByLabel('Note body in Markdown')).toHaveValue(
    'This unsaved authored draft must survive a connection save.',
  );
  await page.unroute('**/api/v1/workspaces/*/notes/*');
  await page.getByRole('button', { name: 'Retry save', exact: true }).click();
  await expect(
    page.getByText('Saved to server', { exact: true }),
  ).toBeVisible();
});

test('removed create retry requires an explicit new connection action', async ({
  page,
}) => {
  await prepare(page);
  const explanation = 'An interpretation to remove.';
  await page
    .getByRole('textbox', { name: 'Your explanation (optional)', exact: true })
    .fill(explanation);
  let removeUrl = '';
  await page.route('**/api/v1/workspaces/*/links', async (route) => {
    if (route.request().method() !== 'POST') {
      await route.continue();
      return;
    }
    const response = await route.fetch();
    const link = await response.json();
    removeUrl = route.request().url() + '/' + link.id;
    await route.abort('failed');
  });
  await page
    .getByRole('button', { name: 'Save connection', exact: true })
    .click();
  await expect(
    page.getByText('Connection was not confirmed.', { exact: false }),
  ).toBeVisible();
  const removed = await page.request.delete(removeUrl, {
    headers: { Origin: 'http://127.0.0.1:5181' },
  });
  expect(removed.status()).toBe(204);
  await page.unroute('**/api/v1/workspaces/*/links');
  await page
    .getByRole('button', { name: 'Save connection', exact: true })
    .click();
  await expect(
    page.getByText('That connection was removed after the earlier save.', {
      exact: false,
    }),
  ).toBeVisible();
  await expect(
    page.getByRole('button', { name: 'Save connection', exact: true }),
  ).toBeDisabled();
  await expect(
    page.getByRole('textbox', {
      name: 'Your explanation (optional)',
      exact: true,
    }),
  ).toHaveValue(explanation);
  await page
    .getByRole('button', { name: 'Start new connection', exact: true })
    .click();
  await page
    .getByRole('button', { name: 'Save connection', exact: true })
    .click();
  await expect(
    page.getByText('Connection saved.', { exact: true }),
  ).toBeVisible();
});

test('connection form has mobile reflow, accessible controls, and keyboard operation', async ({
  page,
}) => {
  await page.emulateMedia({ reducedMotion: 'reduce' });
  const { target } = await prepare(page);
  await page
    .getByRole('textbox', { name: 'Your explanation (optional)', exact: true })
    .fill('A short personal explanation.');
  await page
    .getByRole('button', { name: 'Save connection', exact: true })
    .press('Enter');
  await expect(
    page.getByText('Connection saved.', { exact: true }),
  ).toBeVisible();
  await expect(page.locator('.connection-title')).toHaveText(target);
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.screenshot({
    path: test.info().outputPath('connections-desktop.png'),
    fullPage: true,
  });
  await page.setViewportSize({ width: 320, height: 800 });
  await page
    .getByRole('textbox', { name: 'Your explanation (optional)', exact: true })
    .fill('A local draft to discard.');
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBe(true);
  const result = await new AxeBuilder({ page })
    .withTags(['wcag2a', 'wcag2aa', 'wcag21aa', 'wcag22aa'])
    .analyze();
  expect(result.violations).toEqual([]);
  await page
    .getByRole('region', { name: 'Note connections', exact: true })
    .screenshot({ path: test.info().outputPath('connections-mobile.png') });
  await page
    .getByRole('button', { name: 'Discard connection draft', exact: true })
    .click();
  await expect(page.locator('.connection-form summary')).toBeFocused();
  await expect(
    page.getByRole('textbox', {
      name: 'Your explanation (optional)',
      exact: true,
    }),
  ).toHaveValue('');
});

test('refreshing note choices preserves a selection loaded on a later page', async ({
  page,
}) => {
  const { target, targetUrl } = await prepare(page);
  const targetId = new URL(targetUrl).pathname.split('/').at(-1)!;
  const me = await (await page.request.get('/api/v1/me')).json();
  const workspace = me.workspaces[0].id;
  const noteId = new URL(page.url()).pathname.split('/').at(-1)!;
  const actual = await (
    await page.request.get(
      `/api/v1/workspaces/${workspace}/links/candidates?note_id=${noteId}`,
    )
  ).json();
  const other = actual.items.find(
    (item: { id: string }) => item.id !== targetId,
  );
  // Only candidate pagination is simulated; the selected target and saved connection are real.
  await page.route('**/links/candidates?**', (route) => {
    const next = new URL(route.request().url()).searchParams.has('cursor');
    return route.fulfill({
      json: {
        items: next ? [{ id: targetId, title: target }] : [other],
        next_cursor: next ? null : 'next-page',
        has_more: !next,
      },
    });
  });
  await page
    .getByRole('combobox', { name: 'Note to connect', exact: true })
    .selectOption(other.id);
  await page
    .getByRole('button', { name: 'Refresh note choices', exact: true })
    .click();
  await page
    .getByRole('button', { name: 'Load more note choices', exact: true })
    .click();
  await page
    .getByRole('combobox', { name: 'Note to connect', exact: true })
    .selectOption(targetId);
  await page
    .getByRole('button', { name: 'Refresh note choices', exact: true })
    .click();
  await expect(
    page.getByRole('combobox', { name: 'Note to connect', exact: true }),
  ).toHaveValue(targetId);
  await page
    .getByRole('textbox', { name: 'Your explanation (optional)', exact: true })
    .fill('Keep the selected note after refreshing choices.');
  await page
    .getByRole('button', { name: 'Save connection', exact: true })
    .click();
  await expect(
    page.getByText('Connection saved.', { exact: true }),
  ).toBeVisible();
  await expect(page.locator('.connection-title')).toHaveText(target);
});
