import { test, expect, type Page } from '@playwright/test';

async function login(page: Page) {
  await page.goto('/library');
  await page.getByRole('button', { name: 'Open local workspace' }).click();
  await expect(
    page.getByRole('heading', { name: 'Your library.' }),
  ).toBeVisible();
}
async function newNote(page: Page) {
  await page.getByRole('button', { name: 'New note', exact: true }).click();
  await expect(page.getByLabel('Note title', { exact: true })).toHaveValue(
    'Untitled note',
  );
}

test('create, autosave, reload, filter and safe Markdown preview', async ({
  page,
}) => {
  const errors: string[] = [];
  page.on('pageerror', (error) => errors.push(error.message));
  await login(page);
  await newNote(page);
  const title = 'Browser research ' + Date.now();
  await page.getByLabel('Note title', { exact: true }).fill(title);
  await page
    .getByLabel('Note body in Markdown')
    .fill(
      '## A question\n\nMy own words.\n\n<script>window.injected = true</script>\n\n[Unsafe](javascript:alert(1))',
    );
  await expect(
    page.getByText('Saved to server', { exact: true }),
  ).toBeVisible();
  await page.reload();
  await expect(page.getByLabel('Note title', { exact: true })).toHaveValue(
    title,
  );
  await page.getByRole('button', { name: 'Preview', exact: true }).click();
  await expect(
    page.getByRole('heading', { name: 'A question', exact: true }),
  ).toBeVisible();
  expect(await page.locator('.markdown-preview script').count()).toBe(0);
  expect(
    await page.locator('.markdown-preview a[href^="javascript:"]').count(),
  ).toBe(0);
  await page
    .getByRole('link', { name: 'Back to library', exact: true })
    .click();
  await page.getByRole('searchbox').fill(title);
  await expect(page.locator('.note-row')).toHaveCount(1);
  expect(errors).toEqual([]);
});

test('two-tab conflict retains the losing draft and exposes the server version', async ({
  page,
  context,
}) => {
  await login(page);
  await newNote(page);
  const second = await context.newPage();
  await second.goto(page.url());
  await expect(second.getByLabel('Note title', { exact: true })).toHaveValue(
    'Untitled note',
  );
  await page
    .getByLabel('Note body in Markdown')
    .fill('First tab, accepted revision.');
  await expect(
    page.getByText('Saved to server', { exact: true }),
  ).toBeVisible();
  await second
    .getByLabel('Note body in Markdown')
    .fill('Second tab, keep this local draft.');
  await expect(
    second.getByText('Conflict — draft preserved', { exact: true }),
  ).toBeVisible();
  await expect(second.getByLabel('Note body in Markdown')).toHaveValue(
    'Second tab, keep this local draft.',
  );
  await expect(second.locator('.conflict-comparison pre')).toHaveText(
    'First tab, accepted revision.',
  );
  await second
    .getByRole('link', { name: 'Back to library', exact: true })
    .click();
  await expect(
    second.getByText('Your draft has unsaved changes.', { exact: true }),
  ).toBeVisible();
  await second
    .getByRole('button', { name: 'Keep writing', exact: true })
    .click();
  await expect(second.getByLabel('Note body in Markdown')).toHaveValue(
    'Second tab, keep this local draft.',
  );
});

test('offline state never claims saved; recovery persists the draft', async ({
  page,
}) => {
  await login(page);
  await newNote(page);
  await page.route('**/api/v1/workspaces/*/notes/*', (route) =>
    route.abort('internetdisconnected'),
  );
  await page
    .getByLabel('Note body in Markdown')
    .fill('A draft during an outage.');
  await expect(
    page.getByText('Not saved to server', { exact: true }),
  ).toBeVisible();
  await expect(page.getByLabel('Note body in Markdown')).toHaveValue(
    'A draft during an outage.',
  );
  await page.unroute('**/api/v1/workspaces/*/notes/*');
  await page.getByRole('button', { name: 'Retry save', exact: true }).click();
  await expect(
    page.getByText('Saved to server', { exact: true }),
  ).toBeVisible();
  await page.reload();
  await expect(page.getByLabel('Note body in Markdown')).toHaveValue(
    'A draft during an outage.',
  );
});

test('empty filter, mobile reflow, keyboard and sign out', async ({ page }) => {
  await login(page);
  await page.getByRole('searchbox').fill('no-note-will-have-this-title-948673');
  await expect(
    page.getByRole('heading', { name: /No titles match/ }),
  ).toBeVisible();
  await page
    .locator('.empty-state')
    .getByRole('button', { name: 'Clear filter', exact: true })
    .click();
  await page.setViewportSize({ width: 320, height: 800 });
  await expect(
    page.getByRole('button', { name: 'Open navigation', exact: true }),
  ).toBeVisible();
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
  ).toBe(true);
  await page
    .getByRole('button', { name: 'Open navigation', exact: true })
    .click();
  await page.getByRole('link', { name: 'Settings & privacy' }).click();
  await expect(
    page.getByRole('heading', { name: 'Deterministic test mode' }),
  ).toBeVisible();
  await page
    .getByRole('button', { name: 'Open navigation', exact: true })
    .click();
  await page.getByRole('button', { name: 'Sign out', exact: true }).click();
  await expect(
    page.getByRole('button', { name: 'Open local workspace' }),
  ).toBeVisible();
  await page.keyboard.press('Tab');
  await page.keyboard.press('Tab');
  expect(await page.locator(':focus').count()).toBe(1);
});

test('library and editor pass automated accessibility checks; drawer traps and restores focus', async ({
  page,
}) => {
  const { default: AxeBuilder } = await import('@axe-core/playwright');
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await login(page);
  let scan = await new AxeBuilder({ page })
    .withTags(['wcag2a', 'wcag2aa', 'wcag21aa', 'wcag22aa'])
    .analyze();
  expect(scan.violations).toEqual([]);
  await page.setViewportSize({ width: 360, height: 800 });
  await page
    .getByRole('button', { name: 'Open navigation', exact: true })
    .click();
  await expect(
    page.getByRole('dialog', { name: 'Workspace navigation' }),
  ).toBeVisible();
  await page.keyboard.press('Shift+Tab');
  await expect(
    page.getByRole('button', { name: 'Sign out', exact: true }),
  ).toBeFocused();
  await page.keyboard.press('Tab');
  await expect(
    page
      .getByRole('dialog', { name: 'Workspace navigation' })
      .getByRole('button', { name: 'Close navigation', exact: true }),
  ).toBeFocused();
  await page.keyboard.press('Escape');
  await expect(
    page.getByRole('button', { name: 'Open navigation', exact: true }),
  ).toBeFocused();
  await newNote(page);
  scan = await new AxeBuilder({ page })
    .withTags(['wcag2a', 'wcag2aa', 'wcag21aa', 'wcag22aa'])
    .analyze();
  expect(scan.violations).toEqual([]);
});
