import { test, expect } from '@playwright/test';

test('built password gate has no local bypass and guests cannot read the owner library', async ({
  page,
}) => {
  const origin = 'http://localhost:5183';
  const config = await (await page.request.get('/api/v1/auth/config')).json();
  test.skip(
    !config.password_login,
    'This check requires the password-protected built deployment.',
  );
  try {
    expect(
      (
        await page.request.get('/api/v1/workspaces/local-workspace/notes')
      ).status(),
    ).toBe(401);
    expect(
      (
        await page.request.post('/api/v1/auth/local', {
          headers: { Origin: origin },
        })
      ).status(),
    ).toBe(404);
    await page.goto('/library');
    await expect(
      page.getByLabel('Email address', { exact: true }),
    ).toBeVisible();
    await expect(
      page.getByRole('link', { name: 'hamzaafzal.dev@gmail.com' }),
    ).toBeVisible();
    await page.getByRole('button', { name: 'Try a private preview' }).click();
    await expect(page.locator('.note-row')).toHaveCount(3);
    const me = await (await page.request.get('/api/v1/me')).json();
    expect(me.id).not.toBe('local-researcher');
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
    await expect(
      page.getByRole('button', { name: 'Request workspace export' }),
    ).toHaveCount(0);
    await page.setViewportSize({ width: 1440, height: 600 });
    const settings = await page
      .getByRole('link', { name: 'Settings & privacy', exact: true })
      .boundingBox();
    expect(settings!.y + settings!.height).toBeLessThanOrEqual(600);
    await page.getByRole('button', { name: 'Sign out', exact: true }).click();
    await expect(
      page.getByLabel('Email address', { exact: true }),
    ).toBeVisible();
    expect((await page.request.get('/api/v1/me')).status()).toBe(401);
  } finally {
    await page.request.post('/api/v1/auth/logout', {
      headers: { Origin: origin },
    });
  }
});
