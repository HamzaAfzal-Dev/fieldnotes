import { test, expect, type Page } from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';
import { execFileSync } from 'node:child_process';
const workspace = '/api/v1/workspaces/local-workspace';
const headers = { Origin: 'http://127.0.0.1:5181' };
test.beforeEach(async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'reduce' });
});
function work(answers = false, invalidFirst = false) {
  execFileSync(
    'uv',
    [
      'run',
      '--inexact',
      '--project',
      'services/api',
      'python',
      '-c',
      `
from sqlalchemy import create_engine
from fieldnotes.config import Settings
from fieldnotes.retrieval.indexing import index_one
from fieldnotes.domain.answers import process_one
from fieldnotes.domain.deletions import cleanup_one
from fieldnotes.ingestion.jobs import process_one as source_one
from fieldnotes.providers.blobs import LocalBlobStore
from pathlib import Path
from fieldnotes.providers.answers import fake_generate
calls=[]
def controlled(packet):
    calls.append(packet)
    return {"status":"complete","claims":[{"text":"Rejected synthetic prose","evidence_ids":["E99"]}],"limitations":[]} if len(calls)==1 else fake_generate(packet)
config=Settings(environment='test', database_url='postgresql+psycopg://fieldnotes:local-app-only@127.0.0.1:55432/fieldnotes_test', answer_backend='fake',blob_root=Path('.data/e2e-source-blobs'))
engine=create_engine(config.database_url,hide_parameters=True)
for attempt in range(100):
    worked=process_one(engine,config,generate=controlled if ${invalidFirst ? 'True' : 'False'} else None,workspace='local-workspace') if ${answers ? 'True' : 'False'} else index_one(engine,'note','local-workspace')
    if not ${answers ? 'True' : 'False'}:
        worked=source_one(engine,LocalBlobStore(config.blob_root),config,'local-workspace') or worked
        worked=index_one(engine,'source','local-workspace') or worked
    worked=cleanup_one(engine,'local-workspace') or worked
    if not worked: break
else: raise RuntimeError('Synthetic work did not drain')
engine.dispose()
`,
    ],
    { stdio: 'pipe' },
  );
}
async function prepare(page: Page) {
  await page.goto('/answers');
  await page.getByRole('button', { name: 'Open local workspace' }).click();
  await expect(
    page.getByRole('heading', { name: 'A question, with evidence.' }),
  ).toBeVisible();
  const word = 'answertrail' + Date.now();
  const body = `Café 学習. ${word}. Synthetic answer evidence. <script>window.injected=true</script>`;
  const response = await page.request.post(workspace + '/notes', {
    headers: { ...headers, 'Idempotency-Key': crypto.randomUUID() },
    data: { title: 'Synthetic answer trail ' + word, markdown_body: body },
  });
  expect(response.status()).toBe(201);
  const note = await response.json();
  work();
  await page.getByLabel('Find passages', { exact: true }).fill(word);
  await page
    .getByRole('button', { name: 'Find evidence', exact: true })
    .click();
  await expect(page.locator('.passage')).toHaveCount(1);
  await page.locator('.passage input[type=checkbox]').check();
  const question = 'What does ' + word + ' establish?';
  await page.getByLabel('Your question', { exact: true }).fill(question);
  await page.getByLabel('I choose to run the local deterministic test').check();
  return { note, body, question };
}

test('opt-in run persists, honestly abstains, opens pinned evidence and clears deleted content', async ({
  page,
}, testInfo) => {
  const { note, body } = await prepare(page);
  await page
    .getByRole('button', { name: 'Start test run', exact: true })
    .click();
  await expect(page.locator('#run-heading')).toHaveText('Queued');
  await page.reload();
  await expect(page.locator('#run-heading')).toHaveText('Queued');
  work(true);
  await page.getByRole('button', { name: 'Refresh run', exact: true }).click();
  await expect(page.locator('#run-heading')).toHaveText(
    'Insufficient evidence',
  );
  await expect(page.locator('.answer-result')).toContainText(
    'No research answer was generated',
  );
  await expect(page.locator('.pinned-evidence blockquote')).toHaveText(body);
  expect(await page.locator('.pinned-evidence script').count()).toBe(0);
  expect(
    (
      await new AxeBuilder({ page })
        .withTags(['wcag2a', 'wcag2aa', 'wcag21aa', 'wcag22aa'])
        .analyze()
    ).violations,
  ).toEqual([]);
  await page.evaluate(() => {
    (document.activeElement as HTMLElement)?.blur();
    window.scrollTo(0, 0);
  });
  await page.screenshot({
    path: testInfo.outputPath('answers-desktop.png'),
    fullPage: true,
  });
  await page.locator('.pinned-evidence a').click();
  await expect(page.locator('.evidence-text')).toHaveText(body);
  await page.getByRole('link', { name: 'Answers', exact: true }).click();
  await expect(page.locator('#run-heading')).toHaveText(
    'Insufficient evidence',
  );
  const deleted = await page.request.delete(workspace + '/notes/' + note.id, {
    headers: { ...headers, 'If-Match': `"${note.revision_id}"` },
  });
  expect(deleted.status()).toBe(202);
  await page.getByRole('button', { name: 'Refresh run', exact: true }).click();
  await expect(page.locator('#run-heading')).toHaveText('Evidence unavailable');
  await expect(page.locator('.pinned-evidence')).toHaveCount(0);
  await expect(page.locator('.run-question')).toHaveCount(0);
  work(true); // Finish the scoped synthetic deletion; do not leave global worker backlog.
  await page.setViewportSize({ width: 320, height: 780 });
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
  ).toBe(true);
  expect(
    (
      await new AxeBuilder({ page })
        .withTags(['wcag2a', 'wcag2aa', 'wcag21aa', 'wcag22aa'])
        .analyze()
    ).violations,
  ).toEqual([]);
  await page.evaluate(() => {
    (document.activeElement as HTMLElement)?.blur();
    window.scrollTo(0, 0);
  });
  await page.screenshot({
    path: testInfo.outputPath('answers-mobile.png'),
    fullPage: true,
  });
  // A recurring poll of the same stale run must not erase a new evidence selection.
  const word = 'continuetrail' + Date.now();
  await page.request.post(workspace + '/notes', {
    headers: { ...headers, 'Idempotency-Key': crypto.randomUUID() },
    data: { title: word, markdown_body: word },
  });
  work();
  await page.getByLabel('Find passages', { exact: true }).fill(word);
  await page
    .getByRole('button', { name: 'Find evidence', exact: true })
    .click();
  await page.locator('.passage input[type=checkbox]').check();
  await page.waitForResponse(
    (response) =>
      response.request().method() === 'GET' &&
      /\/answers\/[^/]+$/.test(new URL(response.url()).pathname),
  );
  await expect(page.locator('.passage input[type=checkbox]')).toBeChecked();
});

test('lost acceptance response retries the same durable run, then cancellation prevents output', async ({
  page,
}) => {
  await prepare(page);
  let intercepted = false;
  await page.route(
    '**/api/v1/workspaces/local-workspace/answers',
    async (route) => {
      if (route.request().method() === 'POST' && !intercepted) {
        intercepted = true;
        expect((await route.fetch()).status()).toBe(202);
        await route.abort('failed');
      } else await route.continue();
    },
  );
  await page
    .getByRole('button', { name: 'Start test run', exact: true })
    .click();
  await expect(
    page.getByRole('button', { name: 'Retry same run', exact: true }),
  ).toBeVisible();
  const before = await (await page.request.get(workspace + '/answers')).json();
  await page
    .getByRole('button', { name: 'Retry same run', exact: true })
    .click();
  await expect(page.locator('#run-heading')).toHaveText('Queued');
  const after = await (await page.request.get(workspace + '/answers')).json();
  expect(after.daily_requests).toBe(before.daily_requests);
  expect(after.items[0].id).toBe(before.items[0].id);
  await page.getByRole('button', { name: 'Cancel run', exact: true }).click();
  await expect(page.locator('#run-heading')).toHaveText('Cancelled');
  work(true);
  await page.reload();
  await expect(page.locator('#run-heading')).toHaveText('Cancelled');
});

test('provider changes require fresh consent before creating a run', async ({
  page,
}) => {
  await prepare(page);
  const previous = await (
    await page.request.get(workspace + '/answers')
  ).json();
  let changed = false;
  await page.route(
    '**/api/v1/workspaces/local-workspace/answers',
    async (route) => {
      if (route.request().method() === 'GET' && !changed) {
        changed = true;
        const response = await route.fetch();
        const data = await response.json();
        await route.fulfill({
          response,
          json: {
            ...data,
            backend: 'ollama',
            provider_id: 'synthetic-changed-model',
            model_name: 'Synthetic local model',
          },
        });
      } else await route.continue();
    },
  );
  await page
    .getByRole('button', { name: 'Refresh recent runs', exact: true })
    .click();
  await expect(
    page.getByRole('button', { name: 'Generate draft', exact: true }),
  ).toBeVisible();
  await expect(
    page.getByLabel('I choose to generate a local AI draft'),
  ).not.toBeChecked();
  await page.getByLabel('I choose to generate a local AI draft').check();
  await page
    .getByRole('button', { name: 'Generate draft', exact: true })
    .click();
  await expect(page.getByRole('alert')).toContainText('provider changed');
  await expect(
    page.getByLabel('I choose to run the local deterministic test'),
  ).not.toBeChecked();
  const after = await (await page.request.get(workspace + '/answers')).json();
  expect(after.daily_requests).toBe(previous.daily_requests);
});

test('workspace question retrieves and pins evidence without selecting passages', async ({
  page,
}, testInfo) => {
  const { note, body } = await prepare(page);
  const word = body.match(/answertrail\d+/)![0];
  await page.getByLabel('Look for evidence in').selectOption('workspace');
  await expect(
    page.getByLabel('I choose to run the local deterministic test'),
  ).not.toBeChecked();
  await expect(page.getByLabel('Find passages', { exact: true })).toHaveCount(
    0,
  );
  await page.getByLabel('Your question', { exact: true }).fill(word);
  await page.getByLabel('I choose to run the local deterministic test').check();
  await page
    .getByRole('button', { name: 'Start test run', exact: true })
    .click();
  await expect(page.locator('#run-heading')).toHaveText('Queued');
  await expect(page.locator('.answer-result')).toContainText(
    'Workspace retrieval',
  );
  await expect(page.locator('.pinned-evidence blockquote')).toHaveText(body);
  await page.reload();
  await expect(page.locator('.answer-result')).toContainText(
    'Workspace retrieval',
  );
  work(true);
  await page.getByRole('button', { name: 'Refresh run', exact: true }).click();
  await expect(page.locator('#run-heading')).toHaveText(
    'Insufficient evidence',
  );
  await page.setViewportSize({ width: 320, height: 780 });
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBe(true);
  expect(
    (
      await new AxeBuilder({ page })
        .withTags(['wcag2a', 'wcag2aa', 'wcag21aa', 'wcag22aa'])
        .analyze()
    ).violations,
  ).toEqual([]);
  await page.evaluate(() => {
    (document.activeElement as HTMLElement)?.blur();
  });
  await page.screenshot({
    path: testInfo.outputPath('workspace-answers-mobile.png'),
    fullPage: true,
  });
  await page.request.delete(workspace + '/notes/' + note.id, {
    headers: { ...headers, 'If-Match': `"${note.revision_id}"` },
  });
  work();
});

test('source selection excludes matching notes and empty scope results never call the worker', async ({
  page,
}) => {
  const { body } = await prepare(page);
  const word = body.match(/answertrail\d+/)![0];
  const imported = await page.request.post(workspace + '/imports', {
    headers: { ...headers, 'Idempotency-Key': crypto.randomUUID() },
    multipart: {
      title: 'Scoped source ' + word,
      file: {
        name: 'scope.md',
        mimeType: 'text/markdown',
        buffer: Buffer.from(word + ' imported evidence only.'),
      },
    },
  });
  expect(imported.status()).toBe(202);
  const source = await imported.json();
  work();
  await page.getByLabel('Look for evidence in').selectOption('sources');
  await page.getByLabel('Scoped source ' + word).check();
  await page.getByLabel('Your question', { exact: true }).fill(word);
  await page.getByLabel('I choose to run the local deterministic test').check();
  await page
    .getByRole('button', { name: 'Start test run', exact: true })
    .click();
  await expect(page.locator('#run-heading')).toHaveText('Queued');
  await expect(page.locator('.answer-result')).toContainText(
    'Retrieval within 1 selected source',
  );
  await expect(page.locator('.pinned-evidence blockquote')).toHaveText(
    word + ' imported evidence only.',
  );
  await page.getByRole('button', { name: 'Cancel run', exact: true }).click();
  await expect(page.locator('#run-heading')).toHaveText('Cancelled');
  await page
    .getByLabel('Your question', { exact: true })
    .fill('nomatchingphrase' + Date.now());
  await page.getByLabel('I choose to run the local deterministic test').check();
  await page
    .getByRole('button', { name: 'Start test run', exact: true })
    .click();
  await expect(page.locator('#run-heading')).toHaveText(
    'Insufficient evidence',
  );
  await expect(page.locator('.answer-result')).toContainText(
    'No matching indexed evidence',
  );
  await expect(page.locator('.pinned-evidence')).toHaveCount(0);
  await page.request.delete(workspace + '/sources/' + source.id, {
    headers: { ...headers, 'If-Match': `"${source.current_revision_id}"` },
  });
  work();
});

test('opted-in invalid response gets one bounded repair and visible attempt accounting', async ({
  page,
}, testInfo) => {
  const { note } = await prepare(page);
  await page.getByLabel('Allow one repair if output validation fails.').check();
  await page
    .getByRole('button', { name: 'Start test run', exact: true })
    .click();
  await expect(page.locator('#run-heading')).toHaveText('Queued');
  work(true, true);
  await page.getByRole('button', { name: 'Refresh run', exact: true }).click();
  await expect(page.locator('#run-heading')).toHaveText(
    'Insufficient evidence',
  );
  await expect(page.locator('.answer-result')).toContainText(
    'One response repair was attempted',
  );
  await expect(page.locator('.answer-result')).toContainText(
    'Recorded provider attempts: 2 · maximum 2',
  );
  await expect(page.locator('.answer-result')).not.toContainText(
    'Rejected synthetic prose',
  );
  await page.setViewportSize({ width: 320, height: 780 });
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBe(true);
  expect(
    (
      await new AxeBuilder({ page })
        .withTags(['wcag2a', 'wcag2aa', 'wcag21aa', 'wcag22aa'])
        .analyze()
    ).violations,
  ).toEqual([]);
  await page.evaluate(() => {
    (document.activeElement as HTMLElement)?.blur();
    window.scrollTo(0, 0);
  });
  await page.screenshot({
    path: testInfo.outputPath('bounded-repair-mobile.png'),
    fullPage: true,
  });
  await page.request.delete(workspace + '/notes/' + note.id, {
    headers: { ...headers, 'If-Match': `"${note.revision_id}"` },
  });
  work();
});

test('explicit recovery keeps its key after a lost response and cannot chain another recovery', async ({
  page,
}) => {
  const { note } = await prepare(page);
  await page
    .getByRole('button', { name: 'Start test run', exact: true })
    .click();
  await expect(page.locator('#run-heading')).toHaveText('Queued');
  const before = await (await page.request.get(workspace + '/answers')).json();
  const original = before.items[0].id;
  await page.getByRole('button', { name: 'Cancel run', exact: true }).click();
  await expect(
    page.getByRole('heading', { name: 'Recover this run' }),
  ).toBeVisible();
  await page.getByLabel('I choose a new deterministic test run').check();
  const requests: string[] = [];
  await page.route('**/answers/' + original + '/retry', async (route) => {
    requests.push(route.request().headers()['idempotency-key']);
    if (requests.length === 1) {
      await route.fetch();
      await route.abort();
    } else await route.continue();
  });
  await page
    .getByRole('button', { name: 'Start recovery run', exact: true })
    .click();
  await expect(
    page.getByRole('button', { name: 'Retry same recovery' }),
  ).toBeVisible();
  await expect(
    page.getByLabel('Your question', { exact: true }),
  ).toBeDisabled();
  await page.getByRole('button', { name: 'Retry same recovery' }).click();
  await expect(page.locator('#run-heading')).toHaveText('Queued');
  expect(requests).toHaveLength(2);
  expect(requests[0]).toBe(requests[1]);
  const after = await (await page.request.get(workspace + '/answers')).json();
  expect(after.daily_requests).toBe(before.daily_requests + 1);
  const run = await (
    await page.request.get(workspace + '/answers/' + after.items[0].id)
  ).json();
  expect(run.retry_of).toBe(original);
  work(true);
  await page.getByRole('button', { name: 'Refresh run', exact: true }).click();
  await expect(page.locator('#run-heading')).toHaveText(
    'Insufficient evidence',
  );
  await page.reload();
  await expect(page.locator('.answer-result')).toContainText(
    'Recovery run using the original question',
  );
  await expect(
    page.getByRole('heading', { name: 'Recover this run' }),
  ).toHaveCount(0);
  await page.request.delete(workspace + '/notes/' + note.id, {
    headers: { ...headers, 'If-Match': `"${note.revision_id}"` },
  });
  work();
});

test('model choices name consent and clear it on every switch', async ({
  page,
}, testInfo) => {
  const choices = [
    {
      provider_id: 'synthetic-choice-4b',
      model_name: 'qwen3.5:4b',
      timeout_seconds: 3600,
      answer_style: 'evidence_quotes',
    },
    {
      provider_id: 'synthetic-choice-8b',
      model_name: 'qwen3:8b',
      timeout_seconds: 3600,
      answer_style: 'generated',
    },
  ];
  await page.route(
    '**/api/v1/workspaces/local-workspace/answers',
    async (route) => {
      if (route.request().method() === 'GET') {
        const response = await route.fetch();
        const body = await response.json();
        await route.fulfill({
          response,
          json: {
            ...body,
            backend: 'ollama',
            provider_id: choices[0].provider_id,
            model_name: choices[0].model_name,
            model_choices: choices,
          },
        });
      } else {
        expect(route.request().postDataJSON().provider_id).toBe(
          choices[1].provider_id,
        );
        await route.fulfill({
          status: 409,
          json: { error: { code: 'answer_provider_changed' } },
        });
      }
    },
  );
  await page.goto('/answers');
  await page.getByRole('button', { name: 'Open local workspace' }).click();
  const selector = page.getByRole('combobox', {
    name: 'Answer model',
    exact: true,
  });
  await expect(selector).toHaveValue(choices[0].provider_id);
  await page.getByLabel('Look for evidence in').selectOption('workspace');
  await page
    .getByLabel('Your question', { exact: true })
    .fill('What does the synthetic policy say?');
  await page.getByLabel('I choose to select cited quotations').check();
  await selector.selectOption(choices[1].provider_id);
  const consent = page.getByLabel('I choose to generate a local AI draft');
  await expect(consent).not.toBeChecked();
  await expect(consent).toHaveAccessibleName(/qwen3:8b/);
  await expect(
    page.getByRole('button', { name: 'Generate draft', exact: true }),
  ).toBeDisabled();
  await consent.check();
  await expect(
    page.getByRole('button', { name: 'Generate draft', exact: true }),
  ).toBeEnabled();
  expect(
    (
      await new AxeBuilder({ page })
        .withTags(['wcag2a', 'wcag2aa', 'wcag21aa', 'wcag22aa'])
        .analyze()
    ).violations,
  ).toEqual([]);
  await page.screenshot({
    path: testInfo.outputPath('model-choices-desktop.png'),
    fullPage: true,
  });
  await page.setViewportSize({ width: 390, height: 844 });
  await expect(selector).toBeVisible();
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
  ).toBe(true);
  await page.screenshot({
    path: testInfo.outputPath('model-choices-mobile.png'),
    fullPage: true,
  });
  await page
    .getByRole('button', { name: 'Generate draft', exact: true })
    .click();
  await expect(page.getByRole('alert')).toContainText(
    'answer provider changed',
  );
  await page.unrouteAll({ behavior: 'wait' });
});

test('stored quotation answers preserve source wording without duplicate prose or script execution', async ({
  page,
}, testInfo) => {
  const { note, body } = await prepare(page);
  const admitted = page.waitForResponse(
    (r) =>
      r.request().method() === 'POST' &&
      new URL(r.url()).pathname === workspace + '/answers',
  );
  await page
    .getByRole('button', { name: 'Start test run', exact: true })
    .click();
  const run = await (await admitted).json();
  try {
    await page.route(
      '**/api/v1/workspaces/local-workspace/answers/' + run.id,
      async (route) => {
        const response = await route.fetch();
        const value = await response.json();
        await route.fulfill({
          response,
          json: {
            ...value,
            status: 'complete',
            is_fake: false,
            answer_style: 'evidence_quotes',
            prompt_version: 'qwen35-evidence-quotes-v4',
            model_name: 'qwen3.5:4b',
            output: {
              status: 'complete',
              claims: [{ text: body, exact_quote: body, evidence_ids: ['E1'] }],
              limitations: [],
            },
          },
        });
      },
    );
    await page
      .getByRole('button', { name: 'Refresh run', exact: true })
      .click();
    await expect(page.locator('#run-heading')).toHaveText(
      'Evidence answer ready',
    );
    await expect(page.locator('.answer-result')).toContainText(
      'AI-SELECTED QUOTATIONS',
    );
    await expect(
      page.locator('.answer-result > div:not(.pinned-evidence) > blockquote'),
    ).toHaveText(body);
    expect(await page.locator('.answer-result script').count()).toBe(0);
    expect(
      await page.evaluate(
        () => (window as Window & { injected?: boolean }).injected,
      ),
    ).toBeUndefined();
    expect(
      (
        await new AxeBuilder({ page })
          .withTags(['wcag2a', 'wcag2aa', 'wcag21aa', 'wcag22aa'])
          .analyze()
      ).violations,
    ).toEqual([]);
    await page.evaluate(() => {
      (document.activeElement as HTMLElement)?.blur();
      window.scrollTo(0, 0);
    });
    await page.screenshot({
      path: testInfo.outputPath('quotation-answer-desktop.png'),
      fullPage: true,
    });
    await page.setViewportSize({ width: 390, height: 844 });
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= window.innerWidth,
      ),
    ).toBe(true);
    await page.screenshot({
      path: testInfo.outputPath('quotation-answer-mobile.png'),
      fullPage: true,
    });
    await page.unrouteAll({ behavior: 'wait' });
  } finally {
    await page.request.post(workspace + '/answers/' + run.id + '/cancel', {
      headers,
    });
    await page.request.delete(workspace + '/notes/' + note.id, {
      headers: { ...headers, 'If-Match': `"${note.revision_id}"` },
    });
    work();
  }
});

test('Groq requires explicit external consent and names the data transfer', async ({
  page,
}, testInfo) => {
  let enabled = true;
  let posts = 0;
  const provider = 'groq-synthetic-browser-profile';
  await page.route(
    '**/api/v1/workspaces/local-workspace/answers',
    async (route) => {
      if (route.request().method() === 'GET') {
        const response = await route.fetch();
        const data = await response.json();
        await route.fulfill({
          response,
          json: {
            ...data,
            backend: 'groq',
            provider_id: enabled ? provider : null,
            model_name: 'openai/gpt-oss-120b',
            unit: 'tokens',
            daily_units: data.daily_tokens,
            daily_unit_limit: 20000,
            model_choices: enabled
              ? [
                  {
                    provider_id: provider,
                    model_name: 'openai/gpt-oss-120b',
                    timeout_seconds: 60,
                    answer_style: 'generated',
                  },
                ]
              : [],
          },
        });
      } else {
        posts++;
        expect(route.request().postDataJSON()).toMatchObject({
          provider_id: provider,
          consent: true,
        });
        await route.fulfill({
          status: 409,
          json: { error: { code: 'answer_provider_changed' } },
        });
      }
    },
  );
  await page.goto('/answers');
  await page.getByRole('button', { name: 'Open local workspace' }).click();
  await expect(
    page.getByText('Groq · external AI · experimental', { exact: true }),
  ).toBeVisible();
  await expect(
    page.getByRole('link', { name: 'Groq data policy' }),
  ).toHaveAttribute('href', 'https://console.groq.com/docs/your-data');
  await expect(
    page.getByText(/Groq may retain inputs and outputs/),
  ).toBeVisible();
  await page.getByLabel('Look for evidence in').selectOption('workspace');
  await page
    .getByLabel('Your question', { exact: true })
    .fill('What does the synthetic source establish?');
  const submit = page.getByRole('button', {
    name: 'Generate with Groq',
    exact: true,
  });
  const consent = page.getByLabel(
    'I choose to send this question, passage titles, and selected evidence to Groq',
  );
  await expect(submit).toBeDisabled();
  expect(posts).toBe(0);
  await consent.check();
  await expect(submit).toBeEnabled();
  expect(
    (
      await new AxeBuilder({ page })
        .withTags(['wcag2a', 'wcag2aa', 'wcag21aa', 'wcag22aa'])
        .analyze()
    ).violations,
  ).toEqual([]);
  await page.evaluate(() => {
    (document.activeElement as HTMLElement)?.blur();
  });
  await page.screenshot({
    path: testInfo.outputPath('groq-consent-desktop.png'),
    fullPage: true,
  });
  await page.setViewportSize({ width: 390, height: 844 });
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
  ).toBe(true);
  await page.screenshot({
    path: testInfo.outputPath('groq-consent-mobile.png'),
    fullPage: true,
  });
  await submit.click();
  await expect(page.getByRole('alert')).toContainText(
    'answer provider changed',
  );
  expect(posts).toBe(1);
  await expect(consent).not.toBeChecked();
  enabled = false;
  await page
    .getByRole('button', { name: 'Refresh recent runs', exact: true })
    .click();
  await expect(
    page.getByText(
      'Groq is unavailable. Configure a replacement key on the server.',
    ),
  ).toBeVisible();
  await consent.check();
  await expect(submit).toBeDisabled();
  expect(posts).toBe(1);
  await page.unrouteAll({ behavior: 'wait' });
});
