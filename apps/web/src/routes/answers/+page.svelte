<script lang="ts">
  import { getContext, onMount, onDestroy, tick } from 'svelte';
  import {
    api,
    ApiError,
    answerRunSchema,
    answerHistorySchema,
    searchPageSchema,
    type AnswerRun,
    type SearchHit,
  } from '#lib/api.ts';
  import { SESSION, type Session } from '#lib/session.ts';
  const session = getContext<Session>(SESSION);
  const workspace = $derived($session.workspaces[0]?.id);
  const base = $derived(`/workspaces/${workspace}/answers`);
  let history = $state<ReturnType<typeof answerHistorySchema.parse> | null>(
    null,
  );
  let current = $state<AnswerRun | null>(null);
  let query = $state('');
  let question = $state('');
  let hits = $state<SearchHit[]>([]);
  let selected = $state<string[]>([]);
  let consent = $state(false);
  let searched = $state(false);
  let searching = $state(false);
  let submitting = $state(false);
  let refreshing = $state(false);
  let historyLoading = $state(true);
  let cancelling = $state(false);
  let error = $state('');
  let searchNotice = $state('');
  let stopped = false;
  let loadingId = 0;
  let historyId = 0;
  let pendingRequest = $state<{ key: string; body: string } | null>(null);
  const controller = new AbortController();
  const labels: Record<string, string> = {
    queued: 'Queued',
    running: 'Running',
    complete: 'Draft ready',
    insufficient_evidence: 'Insufficient evidence',
    cancelled: 'Cancelled',
    failed: 'Run failed',
    stale: 'Evidence unavailable',
  };
  const active = $derived(
    current && ['queued', 'running'].includes(current.status),
  );
  function message(e: unknown) {
    if (e instanceof ApiError) {
      const messages: Record<string, string> = {
        answer_provider_disabled:
          'Answer processing is disabled. Reading and search remain available.',
        answer_already_active:
          'A run is already active. Refresh recent runs to open or cancel it.',
        answer_budget_exhausted:
          'The daily answer budget is used. Try again after midnight UTC.',
        answer_provider_changed:
          'The answer provider changed. Review the provider notice and consent again.',
        answer_model_context_too_large:
          'This model needs a shorter question or fewer passages. The selection exceeds its token window.',
        answer_context_too_large:
          'Choose fewer or shorter passages; the limit is 12,000 characters.',
        not_found:
          'The run, selected evidence, or workspace is no longer available. Refresh your choices.',
        authentication_required:
          'Your session ended. Sign in again to continue.',
      };
      if (messages[e.code]) return messages[e.code];
    }
    return 'The request could not be confirmed. Your question is kept; retry when connected.';
  }
  async function recent(openLatest = false) {
    const attempt = ++historyId;
    historyLoading = true;
    try {
      const data = await api(base, answerHistorySchema, {
        signal: controller.signal,
      });
      if (stopped) return;
      if (attempt !== historyId) return;
      history = data;
      if (openLatest && data.items.length) await open(data.items[0].id);
    } catch (e) {
      if (!stopped) error = message(e);
    } finally {
      if (attempt === historyId) historyLoading = false;
    }
  }
  async function focusRun() {
    await tick();
    document.getElementById('run-heading')?.focus();
  }
  async function open(id: string, focus = false) {
    const attempt = ++loadingId;
    refreshing = true;
    try {
      const run = await api(
        base + '/' + encodeURIComponent(id),
        answerRunSchema,
        { signal: controller.signal },
      );
      if (stopped || attempt !== loadingId) return;
      const changed = current?.status !== run.status;
      current = run;
      if (changed && run.status === 'stale') {
        hits = [];
        selected = [];
        searched = false;
        searchNotice = '';
      }
      if (changed) void recent();
      if (focus) await focusRun();
    } catch (e) {
      if (stopped || attempt !== loadingId) return;
      if (e instanceof ApiError && [401, 404].includes(e.status)) {
        current = null;
        history = null;
        hits = [];
        selected = [];
      }
      error = message(e);
    } finally {
      if (attempt === loadingId) refreshing = false;
    }
  }
  async function find() {
    if (searching || pendingRequest) return;
    searching = true;
    error = '';
    selected = [];
    hits = [];
    searchNotice = '';
    try {
      const result = await api(
        `/workspaces/${workspace}/search`,
        searchPageSchema,
        {
          method: 'POST',
          signal: controller.signal,
          body: JSON.stringify({ query, mode: 'hybrid', limit: 20 }),
        },
      );
      if (stopped) return;
      hits = result.items;
      searched = true;
      searchNotice =
        result.effective_mode === 'keyword'
          ? 'Showing word matches. Meaning search is unavailable or still indexing.'
          : 'Showing wording and meaning matches.';
      if (result.has_more || result.truncated)
        searchNotice +=
          ' This is a bounded selection; narrow your search for other passages.';
    } catch (e) {
      if (!stopped) error = message(e);
    } finally {
      searching = false;
    }
  }
  async function start() {
    if (submitting) return;
    if (!pendingRequest) {
      pendingRequest = {
        key: crypto.randomUUID(),
        body: JSON.stringify({
          question,
          evidence: hits
            .filter((hit) => selected.includes(hit.evidence_id))
            .map(({ target_type, evidence_id }) => ({
              target_type,
              evidence_id,
            })),
          consent,
          provider_id: history?.provider_id,
        }),
      };
    }
    submitting = true;
    error = '';
    try {
      const run = await api(base, answerRunSchema, {
        method: 'POST',
        headers: { 'Idempotency-Key': pendingRequest.key },
        body: pendingRequest.body,
        signal: controller.signal,
      });
      if (stopped) return;
      ++loadingId;
      current = run;
      refreshing = false;
      pendingRequest = null;
      question = '';
      consent = false;
      selected = [];
      void recent();
      await focusRun();
    } catch (e) {
      if (!stopped) {
        error = message(e);
        if (e instanceof ApiError && e.status > 0 && e.status < 500)
          pendingRequest = null;
        if (e instanceof ApiError && e.code === 'answer_provider_changed') {
          consent = false;
          await recent();
        }
        await tick();
        document.getElementById('answer-error')?.focus();
      }
    } finally {
      submitting = false;
    }
  }
  async function cancel() {
    if (!current || cancelling) return;
    cancelling = true;
    error = '';
    try {
      const run = await api(
        base + '/' + current.id + '/cancel',
        answerRunSchema,
        { method: 'POST', signal: controller.signal },
      );
      if (!stopped) {
        ++loadingId;
        current = run;
        refreshing = false;
        void recent();
        await focusRun();
      }
    } catch (e) {
      if (!stopped) error = message(e);
    } finally {
      cancelling = false;
    }
  }
  onMount(() => {
    void recent(true);
    const timer = setInterval(() => {
      if (current && !refreshing && !cancelling && !submitting)
        void open(current.id);
    }, 2500);
    return () => clearInterval(timer);
  });
  onDestroy(() => {
    stopped = true;
    controller.abort();
  });
</script>

<svelte:head><title>Answers · Fieldnotes</title></svelte:head>
<div class="answers-page">
  <div class="page-heading">
    <div>
      <span class="eyebrow">ASK FROM WHAT YOU SAVED</span>
      <h1>A question, with evidence.</h1>
      <p>
        Choose exact passages before starting a run. Your authored notes stay
        separate.
      </p>
    </div>
  </div>
  {#if history?.backend === 'ollama'}
    <div class="notice">
      <strong>Local AI · experimental</strong>
      <p>
        {history.model_name} runs on this machine. Your question and selected passages
        stay here. It produces a draft, which may contain mistakes. Review each claim
        against its cited evidence.
      </p>
    </div>
  {:else if history?.backend === 'fake'}
    <div class="notice">
      <strong>Local test provider</strong>
      <p>
        This tests the answer workflow and always returns insufficient evidence.
        It does not generate a research answer or send content to an external
        service.
      </p>
    </div>
  {/if}
  {#if error}<div
      id="answer-error"
      class="notice error"
      role="alert"
      tabindex="-1"
    >
      {error}
    </div>{/if}
  {#if history}
    <p class="muted usage">
      Today (UTC): {history.daily_requests}/{history.daily_request_limit} runs · {history.daily_units.toLocaleString()}/{history.daily_unit_limit.toLocaleString()}
      reserved or used {history.unit === 'tokens' ? 'tokens' : 'test bytes'}.
    </p>
    {#if history.backend === 'off'}<p class="notice">
        Answer processing is disabled. Search and reading are available.
      </p>{/if}
  {:else}<p role="status">
      {historyLoading
        ? 'Loading answer history…'
        : 'Answer history is unavailable.'}
    </p>
    <button class="text-button" onclick={() => recent(true)}
      >Retry history</button
    >{/if}
  <section aria-labelledby="choose-heading">
    <h2 id="choose-heading">1. Choose evidence</h2>
    <form
      onsubmit={(event) => {
        event.preventDefault();
        void find();
      }}
      class="passage-search"
    >
      <label for="passage-query">Find passages</label>
      <div class="search-controls">
        <input
          id="passage-query"
          name="passage-query"
          bind:value={query}
          required
          maxlength="1000"
          autocomplete="off"
          disabled={!!pendingRequest}
        /><button class="secondary" disabled={searching || !!pendingRequest}
          >{searching ? 'Finding…' : 'Find evidence'}</button
        >
      </div>
    </form>
    <p class="muted" aria-live="polite">
      {searchNotice ||
        'Find wording or ideas in saved sources and notes, then choose up to eight passages.'}
    </p>
    {#if searched && !hits.length}<p>
        No matching passages. Try a narrower phrase or index your saved material
        first.
      </p>{/if}
    <div class="passages">
      {#each hits as hit (hit.evidence_id)}
        <article class="passage">
          <label class="choice"
            ><input
              type="checkbox"
              bind:group={selected}
              value={hit.evidence_id}
              disabled={!!pendingRequest ||
                (!selected.includes(hit.evidence_id) && selected.length >= 8)}
            /><span
              ><strong>{hit.title}</strong><small
                >{hit.origin === 'authored'
                  ? 'Authored note'
                  : 'Imported source'} · characters {hit.start_char}–{hit.end_char}</small
              ></span
            ></label
          >
          <p>{hit.excerpt}</p>
          <a href={hit.evidence_url}>Inspect exact passage</a>
        </article>
      {/each}
    </div>
  </section>
  <section aria-labelledby="ask-heading">
    <h2 id="ask-heading">2. Ask within this evidence</h2>
    <form
      onsubmit={(event) => {
        event.preventDefault();
        void start();
      }}
      class="question-form"
    >
      <label for="question">Your question</label><textarea
        id="question"
        name="question"
        rows="4"
        maxlength="4000"
        required
        bind:value={question}
        disabled={!!pendingRequest}
        autocomplete="off"></textarea>
      <p class="muted">
        {selected.length}/8 passages selected. Your question is saved only when
        the server accepts the run.
      </p>
      <label class="choice"
        ><input
          type="checkbox"
          bind:checked={consent}
          required
          disabled={!!pendingRequest}
        /><span
          >I choose to {history?.backend === 'ollama'
            ? 'generate a local AI draft from this question and selected evidence'
            : 'run the local deterministic test with this question and evidence'}.</span
        ></label
      >
      <button
        class="primary"
        disabled={submitting ||
          (!pendingRequest &&
            (!selected.length || !question.trim() || !consent)) ||
          !history ||
          history.backend === 'off'}
        >{submitting
          ? 'Submitting…'
          : pendingRequest
            ? 'Retry same run'
            : history?.backend === 'ollama'
              ? 'Generate draft'
              : 'Start test run'}</button
      >
    </form>
  </section>
  {#if current}
    <section class="answer-result" aria-labelledby="run-heading">
      <span class="eyebrow"
        >{current.is_fake
          ? 'STORED TEST RUN · NO RESEARCH ANSWER'
          : 'AI DRAFT · REVIEW CITED EVIDENCE'}</span
      >
      <h2 id="run-heading" aria-live="polite" tabindex="-1">
        {labels[current.status]}
      </h2>
      {#if current.question}<p class="run-question">{current.question}</p>{/if}
      {#if active}<p>
          The run is saved and {current.status}. Keep the worker running to
          process it.
        </p>
        <button class="secondary" onclick={cancel} disabled={cancelling}
          >{cancelling ? 'Cancelling…' : 'Cancel run'}</button
        >{/if}
      {#if current.status === 'stale'}<p>
          Contributing evidence or access was removed. Stored question, output
          and evidence references were cleared. A new run requires a new
          selection.
        </p>{/if}
      {#if current.status === 'failed'}<p>
          The run could not complete safely. No output was published. Start a
          new explicit run to try again.
        </p>{/if}
      {#if current.status === 'cancelled'}<p>
          This run was cancelled. A late worker cannot publish output.
        </p>{/if}
      {#if !current.is_fake && current.status === 'complete'}<p class="muted">
          Citation references and quotations were checked. Claim support has not
          been evaluated.
        </p>{/if}
      {#if current.output}
        {#each current.output.limitations as limitation}<p>
            {limitation}
          </p>{/each}
        {#each current.output.claims as claim}<div>
            <p>{claim.text}</p>
            {#if claim.exact_quote}<blockquote>
                {claim.exact_quote}
              </blockquote>{/if}{#each claim.evidence_ids as citation}{@const item =
                current.evidence.find(
                  (e) => e.citation_id === citation,
                )}{#if item}<a href={item.evidence_url}
                  >{citation} · {item.title}</a
                >{/if}{/each}
          </div>{/each}
      {/if}
      {#if current.evidence.length}<h3>Selected evidence</h3>
        {#each current.evidence as item}<div class="pinned-evidence">
            <a href={item.evidence_url}>{item.citation_id} · {item.title}</a
            ><small
              >{item.origin === 'authored'
                ? 'Authored note'
                : 'Imported source'} · {item.is_current
                ? 'Current version'
                : 'Pinned earlier version'}</small
            >
            <blockquote>{item.text}</blockquote>
          </div>{/each}{/if}
      <p class="muted">
        {current.is_fake ? 'Deterministic test provider' : current.model_name} · {current.reserved_units}
        reserved / {current.used_units}
        used {current.usage_unit === 'tokens'
          ? 'tokens'
          : 'test bytes'}{current.usage_estimated
          ? ' (upper-bound charge; actual usage unavailable)'
          : ''}
        {#if current.input_tokens !== null}
          · {current.input_tokens} input / {current.output_tokens} output tokens{/if}
      </p>
      <button
        class="text-button"
        onclick={() => current && open(current.id)}
        disabled={refreshing}
        >{refreshing ? 'Refreshing…' : 'Refresh run'}</button
      >
    </section>
  {/if}
  <section aria-labelledby="history-heading">
    <h2 id="history-heading">Recent runs</h2>
    <p class="muted">
      Your latest twenty runs. Questions are kept in the workspace, never in
      browser storage or URLs.
    </p>
    <button class="text-button" onclick={() => recent()}
      >Refresh recent runs</button
    >{#if history?.items.length}<ul class="run-history">
        {#each history.items as item}<li>
            <button class="text-button" onclick={() => open(item.id, true)}
              >{item.question || 'Unavailable evidence'} · {labels[
                item.status
              ]}</button
            >
          </li>{/each}
      </ul>{:else if history}<p>
        No answer runs yet. Choose evidence above to start.
      </p>{/if}
  </section>
</div>

<style>
  .answers-page {
    max-width: 1080px;
    margin: 0 auto;
    padding: 42px 54px 80px;
    overflow-wrap: anywhere;
  }
  section {
    padding: 28px 0;
    border-bottom: 1px solid #eaeaea;
  }
  h2 {
    font-family: Georgia, serif;
    font-size: 26px;
    font-weight: 400;
    margin: 0 0 18px;
  }
  h3 {
    font-size: 16px;
    margin-top: 28px;
  }
  .passage-search,
  .question-form {
    display: grid;
    gap: 12px;
  }
  .search-controls {
    display: flex;
    gap: 12px;
  }
  input:not([type='checkbox']),
  textarea {
    width: 100%;
    min-width: 0;
    border: 1px solid #cbc9c2;
    border-radius: 4px;
    padding: 12px;
    background: #fff;
    color: inherit;
  }
  textarea {
    resize: vertical;
    line-height: 1.6;
  }
  .choice {
    display: flex;
    align-items: flex-start;
    gap: 12px;
    cursor: pointer;
    padding: 8px 0;
  }
  input[type='checkbox'] {
    width: 18px;
    height: 18px;
    margin-top: 3px;
    flex-shrink: 0;
  }
  small {
    display: block;
    color: #656860;
    font-size: 12px;
    margin-top: 6px;
  }
  .passages {
    display: grid;
    gap: 0;
  }
  .passage {
    padding: 18px 0;
    border-top: 1px solid #eaeaea;
  }
  .passage p {
    color: #656860;
    line-height: 1.7;
    white-space: pre-wrap;
  }
  .passage a,
  .answer-result a {
    color: #435b48;
    text-decoration: underline;
    text-underline-offset: 3px;
  }
  .question-form .primary {
    justify-self: start;
  }
  .run-question {
    font-family: Georgia, serif;
    font-size: 23px;
  }
  blockquote {
    margin: 16px 0;
    padding: 4px 0 4px 18px;
    border-left: 2px solid #c1c9b9;
    white-space: pre-wrap;
    line-height: 1.7;
  }
  .pinned-evidence {
    padding: 18px 0;
    border-top: 1px solid #eaeaea;
  }
  .run-history {
    list-style: none;
    padding: 0;
  }
  .run-history li {
    padding: 10px 0;
    border-bottom: 1px solid #eaeaea;
  }
  .run-history button {
    text-align: left;
  }
  .answers-page .eyebrow,
  .answers-page .page-heading p {
    color: #656860;
  }
  .answers-page .page-heading p {
    font-size: 14px;
  }
  .answers-page .eyebrow {
    font-size: 11px;
  }
  .usage {
    font-variant-numeric: tabular-nums;
  }
  @media (max-width: 760px) {
    .answers-page {
      padding: 28px 22px 50px;
    }
    .search-controls {
      flex-direction: column;
    }
  }
</style>
