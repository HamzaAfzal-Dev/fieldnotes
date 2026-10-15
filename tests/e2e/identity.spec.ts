import { test, expect, type Page } from '@playwright/test';
import { execFileSync } from 'node:child_process';

async function signIn(page: Page) {
  await page.getByRole('button', { name: 'Sign in to your workspace' }).click();
  await expect(
    page.getByRole('heading', { name: 'Synthetic identity provider' }),
  ).toBeVisible();
  await page
    .getByRole('button', {
      name: 'Continue as synthetic researcher',
      exact: true,
    })
    .click();
  await expect(
    page.getByRole('heading', { name: 'Your library.' }),
  ).toBeVisible();
}
function access(command: 'revoke' | 'restore') {
  execFileSync(
    'uv',
    [
      'run',
      '--project',
      'services/api',
      'python',
      '-m',
      'fieldnotes.accounts',
      command,
      '--user-id',
      'oidc-researcher',
    ],
    {
      env: {
        ...process.env,
        FIELDNOTES_ENVIRONMENT: 'test',
        FIELDNOTES_ORIGIN: 'http://127.0.0.1:5182',
        FIELDNOTES_DATABASE_URL:
          'postgresql+psycopg://fieldnotes:local-app-only@127.0.0.1:55432/fieldnotes_test',
        FIELDNOTES_OIDC_ISSUER: 'http://127.0.0.1:9191',
        FIELDNOTES_OIDC_METADATA_URL:
          'http://127.0.0.1:9191/.well-known/openid-configuration',
        FIELDNOTES_OIDC_CLIENT_ID: 'fieldnotes-synthetic',
        FIELDNOTES_OIDC_CLIENT_SECRET: 'synthetic-client-secret',
      },
      stdio: 'pipe',
    },
  );
}

test('OIDC sign-in, private workspace, durable save and logout use the real callback', async ({
  page,
  context,
}) => {
  const errors: string[] = [];
  page.on('pageerror', (error) => errors.push(error.message));
  await page.goto('/library');
  await expect(
    page.getByRole('button', { name: 'Open local workspace' }),
  ).toHaveCount(0);
  await signIn(page);
  const me = await (await page.request.get('/api/v1/me')).json();
  expect(me.id).toBe('oidc-researcher');
  expect(me.local).toBe(false);
  expect(
    (
      await page.request.get('/api/v1/workspaces/other-workspace/notes')
    ).status(),
  ).toBe(404);
  await page.getByRole('button', { name: 'New note', exact: true }).click();
  await page
    .getByLabel('Note title', { exact: true })
    .fill('An OIDC-authenticated synthetic note');
  await page
    .getByLabel('Note body in Markdown')
    .fill('This revision belongs only to the provisioned workspace.');
  await expect(
    page.getByText('Saved to server', { exact: true }),
  ).toBeVisible();
  await page.reload();
  await expect(page.getByLabel('Note body in Markdown')).toHaveValue(
    'This revision belongs only to the provisioned workspace.',
  );
  const cookies = await context.cookies();
  const cookie = cookies.find((item) => item.name === 'fieldnotes_session');
  expect(cookie?.httpOnly).toBe(true);
  expect(cookie?.sameSite).toBe('Lax');
  await page.getByRole('button', { name: 'Sign out', exact: true }).click();
  await expect(
    page.getByRole('button', { name: 'Sign in to your workspace' }),
  ).toBeVisible();
  await expect(page.getByLabel('Note body in Markdown')).toHaveCount(0);
  await context.addCookies(cookies);
  expect((await page.request.get('/api/v1/me')).status()).toBe(401);
  expect(errors).toEqual([]);
});

test('provider denial and unprovisioned identities return accessible retry states', async ({
  page,
}, testInfo) => {
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await page.goto('/library');
  await page.getByRole('button', { name: 'Sign in to your workspace' }).click();
  await page
    .getByRole('button', { name: 'Cancel sign-in', exact: true })
    .click();
  await expect(page.getByRole('alert')).toContainText(
    'Sign-in could not be verified',
  );
  await expect(page.getByText('synthetic-private-provider-detail')).toHaveCount(
    0,
  );
  await page.getByRole('button', { name: 'Sign in to your workspace' }).click();
  await page
    .getByRole('button', { name: 'Continue as unprovisioned identity' })
    .click();
  await expect(page.getByRole('alert')).toContainText(
    'Workspace access is not enabled for this identity',
  );
  expect((await page.request.get('/api/v1/me')).status()).toBe(401);
  await page.setViewportSize({ width: 320, height: 800 });
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBe(true);
  const { default: AxeBuilder } = await import('@axe-core/playwright');
  expect(
    (
      await new AxeBuilder({ page })
        .withTags(['wcag2a', 'wcag2aa', 'wcag21aa', 'wcag22aa'])
        .analyze()
    ).violations,
  ).toEqual([]);
  await page.screenshot({
    path: testInfo.outputPath('identity-access-mobile.png'),
  });
  await signIn(page);
});

test('operator revocation ends existing sessions; restoration requires fresh sign-in', async ({
  page,
}) => {
  await page.goto('/library');
  await signIn(page);
  try {
    access('revoke');
    expect((await page.request.get('/api/v1/me')).status()).toBe(401);
    expect(
      (
        await page.request.get('/api/v1/workspaces/oidc-workspace/notes')
      ).status(),
    ).toBe(401);
    await page.reload();
    await expect(
      page.getByRole('button', { name: 'Sign in to your workspace' }),
    ).toBeVisible();
    await page
      .getByRole('button', { name: 'Sign in to your workspace' })
      .click();
    await page
      .getByRole('button', {
        name: 'Continue as synthetic researcher',
        exact: true,
      })
      .click();
    await expect(page.getByRole('alert')).toContainText(
      'Workspace access is not enabled',
    );
  } finally {
    access('restore');
  }
  expect((await page.request.get('/api/v1/me')).status()).toBe(401);
  await signIn(page);
});
