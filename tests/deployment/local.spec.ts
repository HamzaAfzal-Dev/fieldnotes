import { test, expect } from '@playwright/test';

const workspace = '/api/v1/workspaces/local-workspace';
const headers = { Origin: 'http://localhost:5183' };

test('built deployment preserves same-origin auth, saves, real indexing and exact evidence', async ({
  page,
}) => {
  const anonymous = await page.request.get(workspace + '/notes', {
    headers: { 'X-Forwarded-User': 'local-researcher' },
  });
  expect(anonymous.status()).toBe(401);
  const html = await page.goto('/library');
  expect(await html?.text()).not.toContain('@vite/client');
  await page.getByRole('button', { name: 'Open local workspace' }).click();
  await expect(
    page.getByRole('heading', { name: 'Your library.' }),
  ).toBeVisible();
  expect(
    (
      await page.request.get('/api/v1/workspaces/other-workspace/notes')
    ).status(),
  ).toBe(404);
  expect(
    (
      await page.request.post(workspace + '/search', {
        headers: { Origin: 'http://different.invalid' },
        data: { query: 'test' },
      })
    ).status(),
  ).toBe(403);
  await page.getByRole('button', { name: 'New note', exact: true }).click();
  await expect(page.getByLabel('Note title', { exact: true })).toHaveValue(
    'Untitled note',
  );
  const id = new URL(page.url()).pathname.split('/').at(-1)!;
  const word = 'deploymenttrail' + Date.now();
  const title = 'Synthetic deployment acceptance ' + word;
  const body = `# Local acceptance\n\n${word}. Café 学習. Exact authored evidence on this machine.`;
  try {
    await page.getByLabel('Note title', { exact: true }).fill(title);
    await page.getByLabel('Note body in Markdown').fill(body);
    await expect(
      page.getByText('Saved to server', { exact: true }),
    ).toBeVisible();
    await page.reload();
    await expect(page.getByLabel('Note body in Markdown')).toHaveValue(body);
    await expect
      .poll(
        async () => {
          const response = await page.request.post(workspace + '/search', {
            headers,
            data: { query: word, mode: 'hybrid', filters: { types: ['note'] } },
          });
          const data = await response.json();
          return (
            data.effective_mode === 'hybrid' &&
            data.semantic_is_fake === false &&
            data.items.some(
              (item: { target_id: string }) => item.target_id === id,
            )
          );
        },
        { timeout: 30_000, intervals: [500, 1000, 2000] },
      )
      .toBe(true);
    await page.goto('/search');
    await page
      .getByRole('combobox', { name: 'Match by', exact: true })
      .selectOption('hybrid');
    await page.getByLabel('Words or phrase', { exact: true }).fill(word);
    await page.getByRole('button', { name: 'Search', exact: true }).click();
    const result = page.locator('.search-result').filter({ hasText: title });
    await expect(result).toBeVisible();
    await result
      .getByRole('link', { name: 'Open exact passage', exact: false })
      .click();
    await expect(page.locator('.evidence-text')).toHaveText(body);
  } finally {
    const current = await page.request.get(workspace + '/notes/' + id);
    if (current.status() === 200) {
      const revision = (await current.json()).revision_id;
      expect(
        (
          await page.request.delete(workspace + '/notes/' + id, {
            headers: { ...headers, 'If-Match': `"${revision}"` },
          })
        ).status(),
      ).toBe(202);
    }
    await page.request.post('/api/v1/auth/logout', { headers });
  }
});
