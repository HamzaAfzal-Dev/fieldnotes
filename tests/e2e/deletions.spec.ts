import { test, expect, type Page } from '@playwright/test';
import { execFileSync } from 'node:child_process';

async function create(page: Page, title: string) {
  await page.goto('/library');
  await page.getByRole('button', { name: 'Open local workspace' }).click();
  await page.getByRole('button', { name: 'New note', exact: true }).click();
  await page.getByLabel('Note title', { exact: true }).fill(title);
  await page
    .getByLabel('Note body in Markdown')
    .fill('Synthetic authored deletion test.');
  await expect(
    page.getByText('Saved to server', { exact: true }),
  ).toBeVisible();
}

test('confirmed deletion hides immediately, survives reload, and reports durable cleanup', async ({
  page,
}, testInfo) => {
  await page.emulateMedia({ reducedMotion: 'reduce' });
  const title = 'Erase synthetic note ' + Date.now();
  await create(page, title);
  const noteUrl = page.url();
  await page.setViewportSize({ width: 320, height: 800 });
  await page.getByRole('button', { name: 'Delete note', exact: true }).click();
  const dialog = page.getByRole('dialog', { name: 'Delete this note?' });
  await expect(dialog).toBeVisible();
  await expect(
    page.getByRole('button', { name: 'Keep note', exact: true }),
  ).toBeFocused();
  await page.keyboard.press('Shift+Tab');
  await expect(
    page.getByRole('button', { name: 'Permanently delete note', exact: true }),
  ).toBeFocused();
  const { default: AxeBuilder } = await import('@axe-core/playwright');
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
  await page.screenshot({
    path: testInfo.outputPath('delete-confirmation-mobile.png'),
  });
  await page.keyboard.press('Escape');
  await expect(
    page.getByRole('button', { name: 'Delete note', exact: true }),
  ).toBeFocused();
  await expect(page.getByLabel('Note title', { exact: true })).toHaveValue(
    title,
  );
  await page.getByRole('button', { name: 'Delete note', exact: true }).click();
  await page
    .getByRole('button', { name: 'Permanently delete note', exact: true })
    .click();
  await expect(page).toHaveURL(/\/deletions\//);
  await expect(page.getByRole('status')).toContainText(
    'Stored content cleanup is pending',
  );
  await page.reload();
  await expect(
    page.getByRole('heading', { name: 'Note deleted.' }),
  ).toBeVisible();
  // Run the actual shared worker against only the dedicated synthetic test DB.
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
      },
      stdio: 'pipe',
    },
  );
  await expect(page.getByRole('status')).toContainText(
    'Stored note content and revision history have been cleaned up',
    { timeout: 10000 },
  );
  await page.screenshot({
    path: testInfo.outputPath('deletion-complete-mobile.png'),
  });
  await page
    .getByRole('link', { name: 'Back to library', exact: true })
    .click();
  await page.getByRole('searchbox').fill(title);
  await expect(page.locator('.note-row')).toHaveCount(0);
  await page.goto(noteUrl);
  await expect(page.getByText(/This note is unavailable/)).toBeVisible();
});

test('a lost deletion response preserves drafts and retry confirms the same deletion', async ({
  page,
}) => {
  await create(page, 'Lost response ' + Date.now());
  let first = true;
  await page.route('**/api/v1/workspaces/*/notes/*', async (route) => {
    if (route.request().method() === 'DELETE' && first) {
      first = false;
      await route.fetch();
      await route.abort('connectionreset');
    } else await route.continue();
  });
  await page
    .getByLabel('Note body in Markdown')
    .fill('Unsaved local text stays until acceptance.');
  await page.getByRole('button', { name: 'Delete note', exact: true }).click();
  await expect(page.getByText(/Unsaved changes in this editor/)).toBeVisible();
  await page
    .getByRole('button', { name: 'Permanently delete note', exact: true })
    .click();
  await expect(
    page
      .getByRole('alert')
      .filter({ hasText: 'Deletion could not be confirmed' }),
  ).toBeVisible();
  await expect(page.getByLabel('Note body in Markdown')).toHaveValue(
    'Unsaved local text stays until acceptance.',
  );
  await page
    .getByRole('button', { name: 'Permanently delete note', exact: true })
    .click();
  await expect(
    page.getByRole('heading', { name: 'Note deleted.' }),
  ).toBeVisible();
  await expect(page.getByLabel('Note body in Markdown')).toHaveCount(0);
});

test('stale deletion refuses a newer server revision and offers comparison', async ({
  page,
  context,
}) => {
  await create(page, 'Stale deletion ' + Date.now());
  const second = await context.newPage();
  await second.goto(page.url());
  await expect(second.getByLabel('Note body in Markdown')).toHaveValue(
    'Synthetic authored deletion test.',
  );
  await second
    .getByLabel('Note body in Markdown')
    .fill('A newer server revision must survive.');
  await expect(
    second.getByText('Saved to server', { exact: true }),
  ).toBeVisible();
  await page.getByRole('button', { name: 'Delete note', exact: true }).click();
  await page
    .getByRole('button', { name: 'Permanently delete note', exact: true })
    .click();
  await expect(
    page.getByText(/A newer revision exists. Keep this note/),
  ).toBeVisible();
  await page.getByRole('button', { name: 'Keep note', exact: true }).click();
  await expect(page.getByLabel('Note title', { exact: true })).toBeFocused();
  await expect(page.locator('.conflict-comparison pre')).toHaveText(
    'A newer server revision must survive.',
  );
  await expect(page.getByLabel('Note body in Markdown')).toHaveValue(
    'Synthetic authored deletion test.',
  );
  await page
    .getByRole('button', { name: 'Load server version (discard draft)' })
    .click();
  await expect(
    page.getByRole('button', { name: 'Delete note', exact: true }),
  ).toBeEnabled();
});

test('offline deletion retains the editor and can be cancelled', async ({
  page,
}) => {
  await create(page, 'Offline deletion ' + Date.now());
  await page.route('**/api/v1/workspaces/*/notes/*', (route) =>
    route.abort('internetdisconnected'),
  );
  await page.getByRole('button', { name: 'Delete note', exact: true }).click();
  await page
    .getByRole('button', { name: 'Permanently delete note', exact: true })
    .click();
  await expect(
    page
      .getByRole('alert')
      .filter({ hasText: 'Deletion could not be confirmed' }),
  ).toBeVisible();
  await page.getByRole('button', { name: 'Keep note', exact: true }).click();
  await expect(page.getByLabel('Note body in Markdown')).toHaveValue(
    'Synthetic authored deletion test.',
  );
  await page.unroute('**/api/v1/workspaces/*/notes/*');
  await page.reload();
  await expect(page.getByLabel('Note body in Markdown')).toHaveValue(
    'Synthetic authored deletion test.',
  );
});
