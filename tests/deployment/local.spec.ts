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

test('built deployment processes an opt-in deterministic answer with its actual durable worker', async ({
  page,
}) => {
  await page.goto('/answers');
  await page.getByRole('button', { name: 'Open local workspace' }).click();
  await expect(
    page.getByRole('heading', { name: 'A question, with evidence.' }),
  ).toBeVisible();
  const word = 'builtanswertrail' + Date.now();
  const body = `Café 学習. ${word}. Synthetic built answer workflow.`;
  const created = await page.request.post(workspace + '/notes', {
    headers: { ...headers, 'Idempotency-Key': crypto.randomUUID() },
    data: { title: word, markdown_body: body },
  });
  expect(created.status()).toBe(201);
  const saved = await created.json();
  try {
    await expect
      .poll(
        async () => {
          const response = await page.request.post(workspace + '/search', {
            headers,
            data: { query: word },
          });
          return (await response.json()).items.some(
            (item: { target_id: string }) => item.target_id === saved.id,
          );
        },
        { timeout: 30_000 },
      )
      .toBe(true);
    await page.getByLabel('Find passages', { exact: true }).fill(word);
    await page
      .getByRole('button', { name: 'Find evidence', exact: true })
      .click();
    const passage = page.locator('.passage').filter({ hasText: word });
    await expect(passage).toHaveCount(1);
    await passage.locator('input[type=checkbox]').check();
    await page
      .getByLabel('Your question', { exact: true })
      .fill('What does this synthetic evidence establish?');
    await page
      .getByLabel('I choose to run the local deterministic test')
      .check();
    await page
      .getByRole('button', { name: 'Start test run', exact: true })
      .click();
    await expect(page.locator('#run-heading')).toHaveText(
      'Insufficient evidence',
      { timeout: 30_000 },
    );
    await expect(page.locator('.pinned-evidence blockquote')).toHaveText(body);
    await page.reload();
    await expect(page.locator('#run-heading')).toHaveText(
      'Insufficient evidence',
    );
    await expect(page.locator('.answer-result')).toContainText(
      'No research answer was generated',
    );
  } finally {
    const current = await page.request.get(workspace + '/notes/' + saved.id);
    if (current.status() === 200) {
      const revision = (await current.json()).revision_id;
      expect(
        (
          await page.request.delete(workspace + '/notes/' + saved.id, {
            headers: { ...headers, 'If-Match': `"${revision}"` },
          })
        ).status(),
      ).toBe(202);
    }
    await page.request.post('/api/v1/auth/logout', { headers });
  }
});
