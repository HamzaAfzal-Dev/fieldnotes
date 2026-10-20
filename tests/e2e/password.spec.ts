import { test, expect, type Page } from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';
const password = 'Synthetic browser passphrase 42';
async function login(page: Page) {
  await page.goto('/library');
  await page
    .getByLabel('Email address', { exact: true })
    .fill('owner@fieldnotes.example');
  await page.getByLabel('Password', { exact: true }).fill(password);
  await page.getByRole('button', { name: 'Sign in', exact: true }).click();
  await expect(
    page.getByRole('heading', { name: 'Your library.' }),
  ).toBeVisible();
}
test('password home, private key settings, short sidebar, mobile and disabled cursor', async ({
  page,
}) => {
  await page.goto('/library');
  await expect(
    page.getByRole('link', { name: 'hamzaafzal.dev@gmail.com' }),
  ).toHaveAttribute('href', 'mailto:hamzaafzal.dev@gmail.com');
  expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
  await login(page);
  await page
    .getByRole('link', { name: 'Settings & privacy', exact: true })
    .click();
  await expect(
    page.getByRole('heading', { name: 'Your account & AI key' }),
  ).toBeVisible();
  const save = page.getByRole('button', { name: 'Save my key' });
  await expect(save).toBeDisabled();
  expect(await save.evaluate((el) => getComputedStyle(el).cursor)).toBe(
    'not-allowed',
  );
  for (const height of [600, 768, 1000]) {
    await page.setViewportSize({ width: 1440, height });
    const settings = await page
      .getByRole('link', { name: 'Settings & privacy', exact: true })
      .boundingBox();
    const logout = await page
      .getByRole('button', { name: 'Sign out', exact: true })
      .boundingBox();
    expect(settings!.y).toBeGreaterThanOrEqual(0);
    expect(logout!.y + logout!.height).toBeLessThanOrEqual(height);
  }
  await page
    .getByLabel('Groq API key', { exact: true })
    .fill('gsk_' + 'synthetic-browser-only'.repeat(2));
  await page
    .getByLabel('Save this key for my own opted-in Groq requests.')
    .check();
  await save.click();
  await expect(
    page.getByText('Your Groq key is saved privately.', { exact: false }),
  ).toBeVisible();
  await expect(page.locator('#personal-groq-key')).toHaveValue('');
  await page.getByRole('button', { name: 'Remove saved key' }).click();
  await expect(
    page.getByText('Your saved Groq key was removed.', { exact: false }),
  ).toBeVisible();
  await page.setViewportSize({ width: 320, height: 700 });
  await expect(page.locator('body')).toHaveJSProperty('scrollWidth', 320);
  expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
  await page.screenshot({
    path: '.data/password-settings-mobile.png',
    fullPage: true,
  });
  await page.setViewportSize({ width: 1440, height: 768 });
  await page.screenshot({
    path: '.data/password-settings-desktop.png',
    fullPage: true,
  });
});

test('owner invites an email; new account has isolated data and revoked sessions end', async ({
  page,
  browser,
}) => {
  await login(page);
  await page.goto('/settings');
  await page
    .getByText('Manage full-access invitations', { exact: true })
    .click();
  const email = 'invited-' + Date.now() + '@fieldnotes.example';
  await page.getByLabel('Email to invite').fill(email);
  await page.getByRole('button', { name: 'Create private invitation' }).click();
  const link = await page
    .getByLabel('Copy this link for your selected recipient')
    .inputValue();
  const other = await browser.newContext();
  try {
    const member = await other.newPage();
    await member.goto(link);
    await member
      .getByLabel('Choose a password', { exact: true })
      .fill(password);
    await member.getByLabel('Confirm password', { exact: true }).fill(password);
    await member.getByRole('button', { name: 'Set password & enter' }).click();
    await expect(
      member.getByRole('heading', { name: 'Your library.' }),
    ).toBeVisible();
    const me = await (await member.request.get('/api/v1/me')).json();
    const space = me.workspaces[0].id;
    expect(space).not.toBe('password-owner-workspace');
    expect(
      (
        await member.request.get(
          '/api/v1/workspaces/password-owner-workspace/notes',
        )
      ).status(),
    ).toBe(404);
    expect(
      (
        await page.request.get('/api/v1/workspaces/' + space + '/notes')
      ).status(),
    ).toBe(404);
    await member.goto('/settings');
    await expect(
      member.getByText('Manage full-access invitations', { exact: true }),
    ).toHaveCount(0);
    await expect(
      member.getByText('No key is saved.', { exact: false }),
    ).toBeVisible();
    await page.getByRole('button', { name: 'Refresh access list' }).click();
    page.once('dialog', (dialog) => dialog.accept());
    await page
      .locator('li')
      .filter({ hasText: email })
      .filter({
        has: page.getByRole('button', { name: 'Revoke access', exact: true }),
      })
      .getByRole('button', { name: 'Revoke access', exact: true })
      .click();
    await expect(
      page.getByText('Access revoked.', { exact: false }),
    ).toBeVisible();
    await member.reload();
    await expect(
      member.getByLabel('Email address', { exact: true }),
    ).toBeVisible();
    await page
      .locator('li')
      .filter({ hasText: email })
      .getByRole('button', { name: 'Restore access', exact: true })
      .click();
    await expect(
      page.getByText('Access restored.', { exact: false }),
    ).toBeVisible();
    await member.getByLabel('Email address', { exact: true }).fill(email);
    await member.getByLabel('Password', { exact: true }).fill(password);
    await member.getByRole('button', { name: 'Sign in', exact: true }).click();
    await expect(
      member.getByRole('heading', { name: 'Your library.' }),
    ).toBeVisible();
    expect(
      (
        await page.request.get('/api/v1/workspaces/' + space + '/notes')
      ).status(),
    ).toBe(404);
  } finally {
    await other.close();
  }
});

test('guest can try isolated notes without importing, AI or full account privileges', async ({
  page,
}) => {
  await page.goto('/library');
  await page.getByRole('button', { name: 'Try a private preview' }).click();
  await expect(
    page.getByRole('heading', { name: 'Your library.' }),
  ).toBeVisible();
  await expect(page.locator('.note-row')).toHaveCount(3);
  expect(
    (
      await page.request.get('/api/v1/workspaces/local-workspace/notes')
    ).status(),
  ).toBe(404);
  await page.goto('/settings');
  await expect(
    page.getByText('You are in a temporary, private preview.', {
      exact: false,
    }),
  ).toBeVisible();
  await expect(page.getByRole('button', { name: 'Save my key' })).toHaveCount(
    0,
  );
});
