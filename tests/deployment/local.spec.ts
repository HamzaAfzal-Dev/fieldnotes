import { test, expect } from '@playwright/test';
import { writeFile } from 'node:fs/promises';

const workspace = '/api/v1/workspaces/local-workspace';
const headers = { Origin: 'http://localhost:5183' };

// Full-library deployment exercises require an explicitly unprotected local fixture.
// Never bypass the owner's password or consume their provider key during a smoke run.
test.beforeEach(async ({ page }) => {
  const config = await (await page.request.get('/api/v1/auth/config')).json();
  test.skip(
    config.password_login === true,
    'Protected deployment: run password-chromium against isolated test accounts; no owner credentials are supplied.',
  );
});

// Dynamic quota skips must also revoke the session created by this test.
test.afterEach(async ({ page }) => {
  await page.request.post('/api/v1/auth/logout', { headers });
});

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

test('built deployment processes an opt-in answer with its actual durable worker', async ({
  page,
}, testInfo) => {
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await page.goto('/answers');
  await page.getByRole('button', { name: 'Open local workspace' }).click();
  await expect(
    page.getByRole('heading', { name: 'A question, with evidence.' }),
  ).toBeVisible();
  const word = 'builtanswertrail' + Date.now();
  const body = `The Cedar trial retains its logs for seven days. Café 学習. ${word}.`;
  const provider = await (
    await page.request.get(workspace + '/answers')
  ).json();
  const real = ['ollama', 'groq'].includes(provider.backend);
  const external = provider.backend === 'groq';
  const quoteMode =
    provider.model_choices?.[0]?.answer_style === 'evidence_quotes';
  const readyLabel = real
    ? quoteMode
      ? 'Evidence answer ready'
      : 'Draft ready'
    : 'Insufficient evidence';
  if (provider.model_choices?.length) {
    const selector = page.getByRole('combobox', {
      name: 'Answer model',
      exact: true,
    });
    await expect(selector.locator('option')).toHaveText(
      provider.model_choices.map(
        (choice: { model_name: string; answer_style: string }) =>
          choice.model_name +
          (choice.answer_style === 'evidence_quotes'
            ? ' · quotations'
            : ' · draft'),
      ),
    );
    if (provider.model_choices.length > 1)
      await selector.selectOption(provider.model_choices[1].provider_id);
    await selector.selectOption(provider.model_choices[0].provider_id);
  }
  const generationWait =
    ((provider.model_choices?.[0]?.timeout_seconds ?? 90) + 10) * 1000;
  test.setTimeout(2 * generationWait + 120_000);
  test.skip(
    provider.daily_requests + (real ? 2 : 1) > provider.daily_request_limit ||
      (real && provider.daily_units + 2 * 8192 > provider.daily_unit_limit),
    'Persistent daily request/token capacity is insufficient; usage is preserved.',
  );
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
      .fill('How many days does the Cedar trial retain its logs?');
    await page
      .getByLabel(
        real
          ? quoteMode
            ? 'I choose to select cited quotations'
            : external
              ? 'I choose to send this question, passage titles, and selected evidence to Groq'
              : 'I choose to generate a local AI draft'
          : 'I choose to run the local deterministic test',
      )
      .check();
    const admission = page.waitForResponse(
      (r) =>
        r.request().method() === 'POST' &&
        new URL(r.url()).pathname === workspace + '/answers',
    );
    const started = Date.now();
    await page
      .getByRole('button', {
        name: real
          ? quoteMode
            ? 'Find evidence answer'
            : external
              ? 'Generate with Groq'
              : 'Generate draft'
          : 'Start test run',
        exact: true,
      })
      .click();
    expect((await admission).status()).toBe(202);
    await expect(page.locator('#run-heading')).toHaveText(readyLabel, {
      timeout: generationWait,
    });
    await expect(page.locator('.pinned-evidence blockquote')).toHaveText(body);
    await page.reload();
    await expect(page.locator('#run-heading')).toHaveText(readyLabel);
    await expect(page.locator('.answer-result')).toContainText(
      real
        ? quoteMode
          ? 'AI-SELECTED QUOTATIONS'
          : 'AI DRAFT'
        : 'No research answer was generated',
    );
    if (real) {
      const history = await (
        await page.request.get(workspace + '/answers')
      ).json();
      const run = await (
        await page.request.get(workspace + '/answers/' + history.items[0].id)
      ).json();
      await writeFile(
        testInfo.outputPath('direct-observation.json'),
        JSON.stringify(
          {
            scope: 'Synthetic built UI/worker smoke; not M4 quality acceptance',
            elapsed_seconds: (Date.now() - started) / 1000,
            model_name: run.model_name,
            model_digest: run.model_digest,
            provider: run.provider,
            prompt_version: run.prompt_version,
            question: run.question,
            evidence: run.evidence.map(
              (item: { citation_id: string; text: string }) => ({
                citation_id: item.citation_id,
                text: item.text,
              }),
            ),
            output: run.output,
            input_tokens: run.input_tokens,
            output_tokens: run.output_tokens,
            usage_estimated: run.usage_estimated,
          },
          null,
          2,
        ),
      );
      expect(run.is_fake).toBe(false);
      expect(run.input_tokens).toBeGreaterThan(0);
      expect(run.output_tokens).toBeGreaterThan(0);
      expect(run.used_units).toBe(run.input_tokens + run.output_tokens);
      expect(run.support_state).toBe('not_evaluated');
      expect(
        run.output.claims.some((claim: { text: string }) =>
          /seven days|7 days/i.test(claim.text),
        ),
      ).toBe(true);
      await page
        .locator('.answer-result')
        .screenshot({ path: testInfo.outputPath('local-ai-draft.png') });

      // The same real evidence must produce a durable abstention for an absent fact.
      await page.getByLabel('Find passages', { exact: true }).fill(word);
      await page
        .getByRole('button', { name: 'Find evidence', exact: true })
        .click();
      await passage.locator('input[type=checkbox]').check();
      await page
        .getByLabel('Your question', { exact: true })
        .fill('How many credits does storing the Cedar trial logs cost?');
      await page
        .getByLabel(
          quoteMode
            ? 'I choose to select cited quotations'
            : external
              ? 'I choose to send this question, passage titles, and selected evidence to Groq'
              : 'I choose to generate a local AI draft',
        )
        .check();
      const absentResponse = page.waitForResponse(
        (r) =>
          r.request().method() === 'POST' &&
          new URL(r.url()).pathname === workspace + '/answers',
      );
      const absentStarted = Date.now();
      await page
        .getByRole('button', {
          name: quoteMode
            ? 'Find evidence answer'
            : external
              ? 'Generate with Groq'
              : 'Generate draft',
          exact: true,
        })
        .click();
      const absentAdmission = await absentResponse;
      expect(absentAdmission.status()).toBe(202);
      const absent = await absentAdmission.json();
      await expect(page.locator('#run-heading')).toHaveText(
        'Insufficient evidence',
        {
          timeout: generationWait,
        },
      );
      const abstention = await (
        await page.request.get(workspace + '/answers/' + absent.id)
      ).json();
      expect(abstention.prompt_version).toBe(
        provider.model_choices?.length
          ? provider.model_choices[0].prompt_version
          : 'qwen3-raw-evidence-v2',
      );
      await writeFile(
        testInfo.outputPath('absent-observation.json'),
        JSON.stringify(
          {
            scope: 'Synthetic built UI/worker smoke; not M4 quality acceptance',
            elapsed_seconds: (Date.now() - absentStarted) / 1000,
            model_name: abstention.model_name,
            model_digest: abstention.model_digest,
            provider: abstention.provider,
            prompt_version: abstention.prompt_version,
            question: abstention.question,
            evidence: abstention.evidence.map(
              (item: { citation_id: string; text: string }) => ({
                citation_id: item.citation_id,
                text: item.text,
              }),
            ),
            output: abstention.output,
            input_tokens: abstention.input_tokens,
            output_tokens: abstention.output_tokens,
            usage_estimated: abstention.usage_estimated,
          },
          null,
          2,
        ),
      );
      expect(abstention.output.status).toBe('insufficient_evidence');
      expect(abstention.output.claims).toEqual([]);
      expect(abstention.output.limitations).toHaveLength(1);
      expect(abstention.input_tokens).toBeGreaterThan(0);
      expect(abstention.output_tokens).toBeGreaterThan(0);
      expect(abstention.used_units).toBe(
        abstention.input_tokens + abstention.output_tokens,
      );
      expect(abstention.support_state).toBe('not_evaluated');
      await page.reload();
      await expect(page.locator('#run-heading')).toHaveText(
        'Insufficient evidence',
      );
      await expect(page.locator('.pinned-evidence blockquote')).toHaveText(
        body,
      );
    }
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

test('built source-scope run retrieves through the real index and durable worker', async ({
  page,
}) => {
  // Includes separately bounded real indexing and generation stages.
  test.setTimeout(210_000);
  await page.goto('/answers');
  await page.getByRole('button', { name: 'Open local workspace' }).click();
  await expect(
    page.getByRole('heading', { name: 'A question, with evidence.' }),
  ).toBeVisible();
  const providerResponse = await page.request.get(workspace + '/answers');
  expect(providerResponse.status()).toBe(200);
  const mode = await providerResponse.json();
  expect(['fake', 'ollama', 'groq']).toContain(mode.backend);
  const real = ['ollama', 'groq'].includes(mode.backend);
  const external = mode.backend === 'groq';
  const quoteMode = mode.model_choices?.[0]?.answer_style === 'evidence_quotes';
  const readyLabel = real
    ? quoteMode
      ? 'Evidence answer ready'
      : 'Draft ready'
    : 'Insufficient evidence';
  const generationWait =
    ((mode.model_choices?.[0]?.timeout_seconds ?? 90) + 10) * 1000;
  test.setTimeout(generationWait + 150_000);
  test.skip(
    mode.daily_requests + 1 > mode.daily_request_limit ||
      (real && mode.daily_units + 8192 > mode.daily_unit_limit),
    'Persistent daily request/token capacity is insufficient; usage is preserved.',
  );
  const word = 'scopedeploy' + Date.now();
  const title = 'Synthetic scoped deployment ' + word;
  const body =
    'The Cedar trial retains its logs for seven days. Café 学習. ' + word;
  const imported = await page.request.post(workspace + '/imports', {
    headers: { ...headers, 'Idempotency-Key': crypto.randomUUID() },
    multipart: {
      title,
      file: {
        name: 'scoped-proof.md',
        mimeType: 'text/markdown',
        buffer: Buffer.from(body),
      },
    },
  });
  expect(imported.status()).toBe(202);
  const source = await imported.json();
  try {
    await expect
      .poll(
        async () => {
          const row = await (
            await page.request.get(workspace + '/sources/' + source.id)
          ).json();
          return row.semantic_ready;
        },
        { timeout: 90_000 },
      )
      .toBe(true);
    await test.step('Choose source scope', async () => {
      await page.getByLabel('Look for evidence in').selectOption('sources');
    });
    await page.getByLabel(title).check();
    await page
      .getByLabel('Your question', { exact: true })
      .fill('How many days does the Cedar trial retain its logs?');
    await page
      .getByLabel(
        real
          ? quoteMode
            ? 'I choose to select cited quotations'
            : external
              ? 'I choose to send this question, passage titles, and selected evidence to Groq'
              : 'I choose to generate a local AI draft'
          : 'I choose to run the local deterministic test',
      )
      .check({ timeout: 10_000 });
    await expect(
      page.getByRole('button', {
        name: real
          ? quoteMode
            ? 'Find evidence answer'
            : external
              ? 'Generate with Groq'
              : 'Generate draft'
          : 'Start test run',
        exact: true,
      }),
    ).toBeEnabled({ timeout: 10_000 });
    const response = page.waitForResponse(
      (r) =>
        r.request().method() === 'POST' &&
        new URL(r.url()).pathname === workspace + '/answers',
    );
    await page
      .getByRole('button', {
        name: real
          ? quoteMode
            ? 'Find evidence answer'
            : external
              ? 'Generate with Groq'
              : 'Generate draft'
          : 'Start test run',
        exact: true,
      })
      .click({ timeout: 10_000 });
    const admission = await response;
    expect(admission.status()).toBe(202);
    const accepted = await admission.json();
    expect(accepted.retrieval.kind).toBe('sources');
    expect(accepted.retrieval.source_ids).toEqual([source.id]);
    expect(accepted.retrieval.effective_mode).toBe('hybrid');
    expect(accepted.retrieval.embedding_profile_id).toMatch(/^[a-f0-9]{64}$/);
    expect(
      accepted.evidence.map((item: { target_id: string }) => item.target_id),
    ).toEqual([source.id]);
    await expect(page.locator('#run-heading')).toHaveText(readyLabel, {
      timeout: generationWait,
    });
    await expect(page.locator('.pinned-evidence blockquote')).toHaveText(body);
    await expect(page.locator('.answer-result')).toContainText(
      'Retrieval within 1 selected source',
    );
    const final = await (
      await page.request.get(workspace + '/answers/' + accepted.id)
    ).json();
    expect(final.retrieval).toEqual(accepted.retrieval);
    if (real) {
      expect(final.input_tokens).toBeGreaterThan(0);
      expect(final.used_units).toBe(final.input_tokens + final.output_tokens);
      expect(
        final.output.claims.some((claim: { text: string }) =>
          /seven days|7 days/i.test(claim.text),
        ),
      ).toBe(true);
    }
    await page.reload();
    await expect(page.locator('.answer-result')).toContainText(
      'Retrieval within 1 selected source',
    );
    const current = await (
      await page.request.get(workspace + '/sources/' + source.id)
    ).json();
    expect(
      (
        await page.request.delete(workspace + '/sources/' + source.id, {
          headers: {
            ...headers,
            'If-Match': `"${current.current_revision_id}"`,
          },
        })
      ).status(),
    ).toBe(202);
    const stale = await (
      await page.request.get(workspace + '/answers/' + accepted.id)
    ).json();
    expect(stale.status).toBe('stale');
    expect(stale.retrieval).toBeNull();
    expect(stale.evidence).toEqual([]);
  } finally {
    const current = await page.request.get(
      workspace + '/sources/' + source.id,
      { timeout: 5000 },
    );
    if (current.status() === 200) {
      const row = await current.json();
      await page.request.delete(workspace + '/sources/' + source.id, {
        headers: { ...headers, 'If-Match': `"${row.current_revision_id}"` },
      });
    }
    await page.request.post('/api/v1/auth/logout', { headers });
  }
});

test('built recovery creates one real run from the original pinned evidence', async ({
  page,
}) => {
  test.setTimeout(180_000);
  await page.goto('/answers');
  await page.getByRole('button', { name: 'Open local workspace' }).click();
  await expect(
    page.getByRole('heading', { name: 'A question, with evidence.' }),
  ).toBeVisible();
  const providerResponse = await page.request.get(workspace + '/answers');
  expect(providerResponse.status()).toBe(200);
  const provider = await providerResponse.json();
  expect(['fake', 'ollama', 'groq']).toContain(provider.backend);
  const real = ['ollama', 'groq'].includes(provider.backend);
  const external = provider.backend === 'groq';
  const quoteMode =
    provider.model_choices?.[0]?.answer_style === 'evidence_quotes';
  const readyLabel = real
    ? quoteMode
      ? 'Evidence answer ready'
      : 'Draft ready'
    : 'Insufficient evidence';
  const generationWait =
    ((provider.model_choices?.[0]?.timeout_seconds ?? 90) + 10) * 1000;
  test.setTimeout(2 * generationWait + 120_000);
  test.skip(
    provider.daily_requests + 2 > provider.daily_request_limit ||
      (real && provider.daily_units + 2 * 8192 > provider.daily_unit_limit),
    'Recovery needs two request slots and bounded token capacity; usage is preserved.',
  );
  const word = 'recoverydeploy' + Date.now();
  const body = 'The Cedar trial retains its logs for seven days. ' + word;
  const created = await page.request.post(workspace + '/notes', {
    headers: { ...headers, 'Idempotency-Key': crypto.randomUUID() },
    data: { title: 'Synthetic recovery ' + word, markdown_body: body },
  });
  expect(created.status()).toBe(201);
  const note = await created.json();
  try {
    await expect
      .poll(
        async () => {
          const result = await page.request.post(workspace + '/search', {
            headers,
            data: { query: word },
          });
          return (await result.json()).items.some(
            (item: { target_id: string }) => item.target_id === note.id,
          );
        },
        { timeout: 30_000 },
      )
      .toBe(true);
    const result = await (
      await page.request.post(workspace + '/search', {
        headers,
        data: { query: word },
      })
    ).json();
    const hit = result.items.find(
      (item: { target_id: string }) => item.target_id === note.id,
    );
    const accepted = await page.request.post(workspace + '/answers', {
      headers: { ...headers, 'Idempotency-Key': crypto.randomUUID() },
      data: {
        question: 'How many days does the Cedar trial retain its logs?',
        evidence: [
          { target_type: hit.target_type, evidence_id: hit.evidence_id },
        ],
        consent: true,
        provider_id: provider.provider_id,
      },
    });
    expect(accepted.status()).toBe(202);
    const original = await accepted.json();
    const cancelled = await page.request.post(
      workspace + '/answers/' + original.id + '/cancel',
      { headers },
    );
    expect(cancelled.status()).toBe(200);
    expect((await cancelled.json()).status).toBe('cancelled');
    await page.reload();
    await expect(
      page.getByRole('heading', { name: 'Recover this run' }),
    ).toBeVisible();
    await page
      .getByLabel(
        real
          ? external
            ? 'I choose to send this question, passage titles, and pinned evidence to Groq'
            : 'I choose a new local AI'
          : 'I choose a new deterministic test run',
      )
      .check();
    const response = page.waitForResponse(
      (r) =>
        r.request().method() === 'POST' &&
        new URL(r.url()).pathname.endsWith('/' + original.id + '/retry'),
    );
    await page
      .getByRole('button', { name: 'Start recovery run', exact: true })
      .click();
    const child = await (await response).json();
    expect(child.retry_of).toBe(original.id);
    expect(child.evidence[0].evidence_id).toBe(
      original.evidence[0].evidence_id,
    );
    await expect(page.locator('#run-heading')).toHaveText(readyLabel, {
      timeout: generationWait,
    });
    await expect(page.locator('.pinned-evidence blockquote')).toHaveText(body);
    await expect(page.locator('.answer-result')).toContainText(
      'Recovery run using the original question',
    );
    const final = await (
      await page.request.get(workspace + '/answers/' + child.id)
    ).json();
    expect(final.attempts).toBe(1);
    expect(final.can_recover).toBe(false);
    if (real)
      expect(final.used_units).toBe(final.input_tokens + final.output_tokens);
    expect(
      (
        await (
          await page.request.get(workspace + '/answers/' + original.id)
        ).json()
      ).can_recover,
    ).toBe(false);
    expect(
      (
        await page.request.delete(workspace + '/notes/' + note.id, {
          headers: { ...headers, 'If-Match': `"${note.revision_id}"` },
        })
      ).status(),
    ).toBe(202);
    const stale = await (
      await page.request.get(workspace + '/answers/' + child.id)
    ).json();
    expect(stale.status).toBe('stale');
    expect(stale.output).toBeNull();
    expect(stale.evidence).toEqual([]);
  } finally {
    const current = await page.request.get(workspace + '/notes/' + note.id, {
      timeout: 5000,
    });
    if (current.status() === 200) {
      const row = await current.json();
      await page.request.delete(workspace + '/notes/' + note.id, {
        headers: { ...headers, 'If-Match': `"${row.revision_id}"` },
      });
    }
    await page.request.post('/api/v1/auth/logout', { headers });
  }
});
