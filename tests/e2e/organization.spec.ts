import { test, expect, type Page } from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';

async function login(page: Page) {
  await page.goto('/library');
  await page.getByRole('button', { name: 'Open local workspace' }).click();
  await expect(
    page.getByRole('heading', { name: 'Your library.' }),
  ).toBeVisible();
}
async function createCollection(page: Page, name: string) {
  await page
    .getByRole('link', { name: 'Collections & tags', exact: true })
    .click();
  await page.getByLabel('New collection', { exact: true }).fill(name);
  await page
    .getByRole('button', { name: 'Create collection', exact: true })
    .click();
  await expect(
    page
      .getByRole('region', { name: 'Collections', exact: true })
      .getByRole('status'),
  ).toHaveText('Collection created.');
}
async function newNote(page: Page, title: string) {
  await page
    .getByRole('link', { name: 'Back to library', exact: true })
    .click();
  await page.getByRole('button', { name: 'New note', exact: true }).click();
  await page.getByLabel('Note title', { exact: true }).fill(title);
  await page
    .getByLabel('Note body in Markdown')
    .fill('My authored words stay intact.');
  await expect(
    page.getByText('Saved to server', { exact: true }),
  ).toBeVisible();
}
async function openOrganization(page: Page) {
  await page.locator('.note-organization summary').click();
  await expect(
    page.getByRole('button', { name: 'Save organization', exact: true }),
  ).toBeVisible();
}

test('create, assign, filter, rename and remove organization without losing a note', async ({
  page,
}) => {
  await login(page);
  const stamp = Date.now();
  const collection = 'Reading ' + stamp,
    tag = 'Evidence ' + stamp,
    title = 'Organized note ' + stamp;
  await createCollection(page, collection);
  await page.getByLabel('New tag', { exact: true }).fill(tag);
  await page.getByRole('button', { name: 'Create tag', exact: true }).click();
  await expect(
    page.getByRole('region', { name: 'Tags', exact: true }).getByRole('status'),
  ).toHaveText('Tag created.');
  await newNote(page, title);
  const noteUrl = page.url();
  await openOrganization(page);
  await page.getByRole('checkbox', { name: collection, exact: true }).check();
  await page.getByRole('checkbox', { name: tag, exact: true }).check();
  await page
    .getByRole('button', { name: 'Save organization', exact: true })
    .click();
  await expect(
    page.getByText('Organization saved.', { exact: true }),
  ).toBeVisible();
  await page.reload();
  await expect(page.getByLabel('Note title', { exact: true })).toHaveValue(
    title,
  );
  await openOrganization(page);
  await expect(
    page.getByRole('checkbox', { name: collection, exact: true }),
  ).toBeChecked();
  await page
    .getByRole('link', { name: 'Back to library', exact: true })
    .click();
  await page
    .getByRole('combobox', { name: 'Collection', exact: true })
    .selectOption({ label: collection });
  await page
    .getByRole('combobox', { name: 'Tag', exact: true })
    .selectOption({ label: tag });
  await expect(page.locator('.note-row')).toHaveCount(1);
  await expect(page.locator('.note-row h3')).toHaveText(title);
  await page.locator('.note-row').click();
  await page
    .getByRole('link', { name: 'Back to library', exact: true })
    .click();
  await expect(
    page.getByRole('combobox', { name: 'Collection', exact: true }),
  ).toHaveValue(/.+/);
  await expect(
    page.getByRole('combobox', { name: 'Tag', exact: true }),
  ).toHaveValue(/.+/);
  await expect(page.locator('.note-row h3')).toHaveText(title);
  await page
    .getByRole('link', { name: 'Collections & tags', exact: true })
    .click();
  await page
    .getByRole('button', {
      name: 'Rename collection ' + collection,
      exact: true,
    })
    .click();
  await page
    .getByRole('textbox', { name: 'New name for ' + collection, exact: true })
    .fill(collection + ' revised');
  await page.getByRole('button', { name: 'Save name', exact: true }).click();
  await expect(
    page.getByRole('button', {
      name: 'Remove collection ' + collection + ' revised',
      exact: true,
    }),
  ).toBeVisible();
  await page
    .getByRole('button', {
      name: 'Remove collection ' + collection + ' revised',
      exact: true,
    })
    .click();
  await page
    .getByRole('button', { name: 'Confirm removal', exact: true })
    .click();
  await expect(
    page
      .getByRole('region', { name: 'Collections', exact: true })
      .getByRole('status'),
  ).toHaveText('Collection removed. Your notes and sources are unchanged.');
  await page.goto(noteUrl);
  await expect(page.getByLabel('Note body in Markdown')).toHaveValue(
    'My authored words stay intact.',
  );
  await openOrganization(page);
  await expect(
    page.getByRole('checkbox', { name: collection + ' revised', exact: true }),
  ).toHaveCount(0);
  await expect(
    page.getByRole('checkbox', { name: tag, exact: true }),
  ).toBeChecked();
});

test('two-tab organization conflict preserves selections and authored text; offline retry succeeds', async ({
  page,
  context,
}) => {
  await login(page);
  const collection = 'Conflict ' + Date.now();
  const tag = 'Draft tag ' + Date.now();
  await createCollection(page, collection);
  await page.getByLabel('New tag', { exact: true }).fill(tag);
  await page.getByRole('button', { name: 'Create tag', exact: true }).click();
  await expect(
    page.getByRole('region', { name: 'Tags', exact: true }).getByRole('status'),
  ).toHaveText('Tag created.');
  await newNote(page, 'Organization conflict ' + Date.now());
  const second = await context.newPage();
  await second.goto(page.url());
  await expect(second.getByLabel('Note body in Markdown')).toHaveValue(
    'My authored words stay intact.',
  );
  await openOrganization(page);
  await openOrganization(second);
  await page.getByRole('checkbox', { name: collection, exact: true }).check();
  await page
    .getByRole('button', { name: 'Save organization', exact: true })
    .click();
  await expect(
    page.getByText('Organization saved.', { exact: true }),
  ).toBeVisible();
  // The second tab deliberately edits a tag selection so it holds a distinct, stale draft.
  const secondTag = second.getByRole('checkbox', { name: tag, exact: true });
  await secondTag.check();
  await second
    .getByRole('button', { name: 'Save organization', exact: true })
    .click();
  await expect(
    second.getByText(
      'Organization changed in another tab, or an item was removed.',
      { exact: false },
    ),
  ).toBeVisible();
  await expect(secondTag).toBeChecked();
  await second
    .getByRole('link', { name: 'Back to library', exact: true })
    .click();
  await expect(
    second.getByText('Your draft has unsaved changes.', { exact: true }),
  ).toBeVisible();
  await second
    .getByRole('button', { name: 'Keep writing', exact: true })
    .click();
  await second
    .getByRole('button', {
      name: 'Reload organization (discard selection)',
      exact: true,
    })
    .click();
  await expect(
    second.getByRole('checkbox', { name: collection, exact: true }),
  ).toBeChecked();
  await second.route('**/notes/*/organization', (route) =>
    route.request().method() === 'PUT'
      ? route.abort('internetdisconnected')
      : route.continue(),
  );
  await second
    .getByRole('checkbox', { name: collection, exact: true })
    .uncheck();
  await second
    .getByRole('button', { name: 'Save organization', exact: true })
    .click();
  await expect(
    second.getByText('Organization was not confirmed.', { exact: false }),
  ).toBeVisible();
  await second.unroute('**/notes/*/organization');
  await second
    .getByRole('button', { name: 'Save organization', exact: true })
    .click();
  await expect(
    second.getByText('Organization saved.', { exact: true }),
  ).toBeVisible();
  await expect(second.getByLabel('Note body in Markdown')).toHaveValue(
    'My authored words stay intact.',
  );
});

test('organization has mobile reflow, keyboard controls, duplicate-name feedback and accessible forms', async ({
  page,
}) => {
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await login(page);
  const name = 'Mobile ' + Date.now();
  await createCollection(page, name);
  await page
    .getByLabel('New collection', { exact: true })
    .fill(name.toUpperCase());
  await page
    .getByRole('button', { name: 'Create collection', exact: true })
    .click();
  await expect(
    page.getByText('That name already exists in this workspace.', {
      exact: false,
    }),
  ).toBeVisible();
  await page.screenshot({
    path: test.info().outputPath('organization-desktop.png'),
    fullPage: true,
  });
  await page.setViewportSize({ width: 320, height: 800 });
  await page.screenshot({
    path: test.info().outputPath('organization-mobile.png'),
    fullPage: true,
  });
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBe(true);
  const results = await new AxeBuilder({ page })
    .withTags(['wcag2a', 'wcag2aa', 'wcag21aa', 'wcag22aa'])
    .analyze();
  expect(results.violations).toEqual([]);
  await page
    .getByLabel('New tag', { exact: true })
    .fill('Keyboard ' + Date.now());
  await page.getByLabel('New tag', { exact: true }).press('Enter');
  await expect(
    page.getByRole('region', { name: 'Tags', exact: true }).getByRole('status'),
  ).toHaveText('Tag created.');
});
