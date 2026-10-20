<script lang="ts">
  import { getContext, onMount, onDestroy, tick } from 'svelte';
  import {
    api,
    ApiError,
    answerRunSchema,
    answerHistorySchema,
    searchPageSchema,
    sourcesPageSchema,
    type Source,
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
  let selectedProvider = $state('');
  const selectedModel = $derived(
    history?.model_choices.find(
      (choice) => choice.provider_id === selectedProvider,
    ),
  );
  const quoted = $derived(selectedModel?.answer_style === 'evidence_quotes');
  function changeModel() {
    consent = false;
    recoveryConsent = false;
  }
  let current = $state<AnswerRun | null>(null);
  let query = $state('');
  let question = $state('');
  let hits = $state<SearchHit[]>([]);
  let selected = $state<string[]>([]);
  let consent = $state(false);
  let allowRepair = $state(false);
  let recoveryConsent = $state(false);
  let recoveryRepair = $state(false);
  let recovering = $state(false);
  let pendingRecovery = $state<{
    id: string;
    key: string;
    body: string;
  } | null>(null);
  let scope = $state<'passages' | 'sources' | 'workspace'>('passages');
  let sourceChoices = $state<Source[]>([]);
  let sourceIds = $state<string[]>([]);
  let sourceCursor = $state<string | null>(null);
  let sourcesLoaded = $state(false);
  let sourcesLoading = $state(false);
  let sourcesError = $state('');
  async function loadSources(more = false) {
    if (sourcesLoading) return;
    sourcesLoading = true;
    sourcesError = '';
    if (!more) {
      sourceIds = [];
      consent = false;
    }
    try {
      const params = new URLSearchParams();
      if (more && sourceCursor) params.set('cursor', sourceCursor);
      const data = await api(
        `/workspaces/${workspace}/sources?${params}`,
        sourcesPageSchema,
        { signal: controller.signal },
      );
      if (stopped) return;
      sourceChoices = more ? [...sourceChoices, ...data.items] : data.items;
      sourceCursor = data.next_cursor;
      sourcesLoaded = true;
    } catch {
      if (!stopped)
        sourcesError =
          'Source choices could not be loaded. Retry to choose sources.';
    } finally {
      sourcesLoading = false;
    }
  }
  function changeScope() {
    consent = false;
    if (scope === 'sources' && !sourcesLoaded) void loadSources();
  }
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
  const locked = $derived(!!pendingRequest || !!pendingRecovery);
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
        search_temporarily_unavailable:
          'Evidence search is busy. Your question is kept; retry this run.',
        invalid_query:
          'Use a nonblank, single-line question for source or workspace retrieval.',
        answer_retrieval_changed:
          'The evidence changed during retrieval. Retry to find current passages.',
        answer_recovery_unavailable:
          'This run cannot be recovered. Start a new explicit question with evidence.',
        answer_recovery_exists:
          'A recovery run already exists. Refresh recent runs to open it.',
        workspace_generation_disabled:
          'Answer generation is paused for this workspace. Enable it in Settings & privacy before starting another run.',
        answer_provider_disabled:
          'Answer processing is disabled. Reading and search remain available.',
        answer_already_active:
          'A run is already active. Refresh recent runs to open or cancel it.',
        answer_budget_exhausted:
          'The remaining daily budget cannot cover this run. Choose fewer passages, disable optional repair, or try after midnight UTC.',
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
      if (history && history.provider_id !== data.provider_id) {
        consent = false;
        recoveryConsent = false;
      }
      if (
        !data.model_choices.some(
          (choice) => choice.provider_id === selectedProvider,
        )
      ) {
        const fallback = data.provider_id ?? '';
        if (selectedProvider !== fallback) {
          selectedProvider = fallback;
          consent = false;
          recoveryConsent = false;
        }
      }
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
      if (current?.id !== run.id) {
        recoveryConsent = false;
        recoveryRepair = false;
      }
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
    if (searching || locked) return;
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
    if (submitting || pendingRecovery) return;
    if (!pendingRequest && scope !== 'passages' && question.length > 1000) {
      error =
        'Shorten the question to 1,000 characters for source or workspace retrieval.';
      await tick();
      document.getElementById('answer-error')?.focus();
      return;
    }
    if (!pendingRequest) {
      pendingRequest = {
        key: crypto.randomUUID(),
        body: JSON.stringify({
          question,
          ...(scope === 'passages'
            ? {
                evidence: hits
                  .filter((hit) => selected.includes(hit.evidence_id))
                  .map(({ target_type, evidence_id }) => ({
                    target_type,
                    evidence_id,
                  })),
              }
            : {
                scope: {
                  kind: scope,
                  source_ids: scope === 'sources' ? sourceIds : [],
                },
              }),
          consent,
          allow_repair: allowRepair,
          provider_id: selectedProvider || history?.provider_id,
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
  async function recover() {
    if (!current || recovering || pendingRequest) return;
    if (!pendingRecovery)
      pendingRecovery = {
        id: current.id,
        key: crypto.randomUUID(),
        body: JSON.stringify({
          consent: recoveryConsent,
          allow_repair: recoveryRepair,
          provider_id: selectedProvider || history?.provider_id,
        }),
      };
    recovering = true;
    error = '';
    try {
      const run = await api(
        base + '/' + encodeURIComponent(pendingRecovery.id) + '/retry',
        answerRunSchema,
        {
          method: 'POST',
          headers: { 'Idempotency-Key': pendingRecovery.key },
          body: pendingRecovery.body,
          signal: controller.signal,
        },
      );
      if (stopped) return;
      ++loadingId;
      current = run;
      refreshing = false;
      pendingRecovery = null;
      recoveryConsent = false;
      recoveryRepair = false;
      void recent();
      await focusRun();
    } catch (e) {
      if (stopped) return;
      error = message(e);
      if (e instanceof ApiError && e.status > 0 && e.status < 500)
        pendingRecovery = null;
      if (e instanceof ApiError && e.code === 'answer_provider_changed') {
        recoveryConsent = false;
        await recent();
      }
      await tick();
      document.getElementById('answer-error')?.focus();
    } finally {
      recovering = false;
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
      if (current && !refreshing && !cancelling && !submitting && !recovering)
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
        Choose passages, selected sources, or your workspace. Your authored
        notes stay separate.
      </p>
    </div>
  </div>
  {#if history?.model_choices.length}
    <div class="model-choice">
      <label for="answer-model">Answer model</label>
      <select
        id="answer-model"
        bind:value={selectedProvider}
        onchange={changeModel}
        disabled={locked || submitting || recovering}
        aria-describedby="model-notice"
      >
        {#each history.model_choices as choice}
          <option value={choice.provider_id}
            >{choice.model_name} · {choice.answer_style === 'evidence_quotes'
              ? 'quotations'
              : 'draft'}</option
          >
        {/each}
      </select>
      <p id="model-notice" class="muted">
        Experimental models. Quality acceptance is pending. You can cancel or
        leave and reopen the saved run. The stalled-run guard is {Math.round(
          (selectedModel?.timeout_seconds ?? 3600) / 60,
        )}
        {Math.round((selectedModel?.timeout_seconds ?? 3600) / 60) === 1
          ? 'minute'
          : 'minutes'}. Changing models requires fresh consent. Existing runs
        keep their original model.
      </p>
    </div>
  {/if}
  {#if history?.backend === 'ollama'}
    <div class="notice">
      <strong
        >{quoted
          ? 'AI-selected quotations · experimental'
          : 'Local AI · experimental'}</strong
      >
      <p>
        {selectedModel?.model_name ?? history.model_name} runs on this machine.
        {#if quoted}
          It selects passages and preserves their exact wording. This mode
          returns source quotations, not a rewritten synthesis. Selection may be
          incomplete or irrelevant; inspect the cited evidence.
        {:else}
          Your question and selected passages stay here. It produces a draft,
          which may contain mistakes. Review each claim against its cited
          evidence.
        {/if}
      </p>
    </div>
  {:else if history?.backend === 'groq'}
    <div class="notice">
      <strong>Groq · external AI · experimental</strong>
      <p>
        Your question, passage titles, and selected evidence text will be sent
        to Groq for {history.model_name}. This produces a draft that may contain
        mistakes. Groq may retain inputs and outputs for up to 30 days for
        reliability or abuse monitoring unless your organization enables Zero
        Data Retention. Fieldnotes cannot verify that account setting. Retained
        customer data is stored in the US. Local deletion cannot retract a
        completed provider request.
        <a
          href="https://console.groq.com/docs/your-data"
          target="_blank"
          rel="noreferrer">Groq data policy</a
        >.
      </p>
      {#if !history.provider_id}<p>
          Groq is unavailable. Configure a replacement key on the server.
        </p>{/if}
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
    {#if history.backend === 'off' || !history.provider_id}<p class="notice">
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
    <label for="answer-scope">Look for evidence in</label>
    <select
      id="answer-scope"
      name="answer-scope"
      bind:value={scope}
      onchange={changeScope}
      disabled={locked}
    >
      <option value="passages">Passages I select</option>
      <option value="sources">Selected sources</option>
      <option value="workspace">My workspace · sources and notes</option>
    </select>
    {#if scope === 'sources'}
      <p class="muted">
        Choose up to twenty sources. Retrieval stays within this selection;
        indexing may still be pending.
      </p>
      {#if sourcesError}<p role="alert">{sourcesError}</p>
        <button
          class="secondary"
          onclick={() => loadSources()}
          disabled={sourcesLoading || locked}>Retry source choices</button
        >{/if}
      {#each sourceChoices as source (source.id)}
        <label class="choice"
          ><input
            type="checkbox"
            bind:group={sourceIds}
            value={source.id}
            onchange={() => {
              consent = false;
            }}
            disabled={locked ||
              (!sourceIds.includes(source.id) && sourceIds.length >= 20)}
          />
          <span>{source.title}<small>{source.state_label}</small></span></label
        >
      {/each}
      {#if sourcesLoading}<p role="status">Loading sources…</p>{/if}
      {#if sourcesLoaded}<button
          class="text-button"
          onclick={() => loadSources()}
          disabled={sourcesLoading || locked}>Refresh source choices</button
        >{/if}
      {#if sourcesLoaded && !sourceChoices.length}<p>
          No sources saved yet. <a href="/sources">Import a source</a> to use this
          scope.
        </p>{/if}
      {#if sourceCursor}<button
          class="secondary"
          onclick={() => loadSources(true)}
          disabled={sourcesLoading || locked}>More sources</button
        >{/if}
    {:else if scope === 'workspace'}
      <p class="muted">
        Find relevant passages across saved sources and authored notes. This
        searches the current index; it does not read every document.
      </p>
    {/if}
    {#if scope === 'passages'}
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
            disabled={locked}
          /><button class="secondary" disabled={searching || locked}
            >{searching ? 'Finding…' : 'Find evidence'}</button
          >
        </div>
      </form>
      <p class="muted" aria-live="polite">
        {searchNotice ||
          'Find wording or ideas in saved sources and notes, then choose up to eight passages.'}
      </p>
      {#if searched && !hits.length}<p>
          No matching passages. Try a narrower phrase or index your saved
          material first.
        </p>{/if}
      <div class="passages">
        {#each hits as hit (hit.evidence_id)}
          <article class="passage">
            <label class="choice"
              ><input
                type="checkbox"
                bind:group={selected}
                value={hit.evidence_id}
                disabled={locked ||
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
    {/if}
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
        maxlength={scope === 'passages' ? 4000 : 1000}
        required
        bind:value={question}
        disabled={locked}
        autocomplete="off"></textarea>
      <p class="muted">
        {scope === 'passages'
          ? `${selected.length}/8 passages selected.`
          : scope === 'sources'
            ? `${sourceIds.length}/20 sources selected.`
            : 'Workspace scope selected.'}
        {scope !== 'passages'
          ? 'The question is also the search query (up to 1,000 characters). Up to eight whole passages are pinned within the context limit.'
          : ''}
        Your question is saved only when the server accepts the run.
      </p>
      <label class="choice"
        ><input type="checkbox" bind:checked={allowRepair} disabled={locked} />
        <span
          >Allow one repair if output validation fails.<small
            >Reserves budget for up to two calls within one deadline. Uses the
            same evidence; it does not verify claim support.</small
          ></span
        ></label
      >
      <label class="choice"
        ><input
          type="checkbox"
          bind:checked={consent}
          required
          disabled={locked}
        /><span
          >I choose to {history?.backend === 'groq'
            ? `send this question, passage titles, and selected evidence to Groq (${history.model_name}) to generate a draft`
            : history?.backend === 'ollama'
              ? quoted
                ? `select cited quotations with ${selectedModel?.model_name ?? history.model_name} from this question and selected evidence`
                : `generate a local AI draft with ${selectedModel?.model_name ?? history.model_name} from this question and selected evidence`
              : 'run the local deterministic test with this question and evidence'}.</span
        ></label
      >
      <button
        class="primary"
        disabled={submitting ||
          !!pendingRecovery ||
          (!pendingRequest &&
            ((scope === 'passages' && !selected.length) ||
              (scope === 'sources' && !sourceIds.length) ||
              !question.trim() ||
              !consent)) ||
          !history ||
          history.backend === 'off' ||
          !history.provider_id}
        >{submitting
          ? 'Submitting…'
          : pendingRequest
            ? 'Retry same run'
            : history?.backend === 'groq'
              ? 'Generate with Groq'
              : history?.backend === 'ollama'
                ? quoted
                  ? 'Find evidence answer'
                  : 'Generate draft'
                : 'Start test run'}</button
      >
    </form>
  </section>
  {#if current}
    <section class="answer-result" aria-labelledby="run-heading">
      <span class="eyebrow"
        >{!current.is_fake && current.retrieval?.candidate_count === 0
          ? 'RETRIEVAL RESULT · NO DRAFT GENERATED'
          : current.is_fake
            ? 'STORED TEST RUN · NO RESEARCH ANSWER'
            : current.answer_style === 'evidence_quotes'
              ? 'AI-SELECTED QUOTATIONS · REVIEW CITED EVIDENCE'
              : 'AI DRAFT · REVIEW CITED EVIDENCE'}</span
      >
      <h2 id="run-heading" aria-live="polite" tabindex="-1">
        {current.status === 'running' && current.attempts === 2
          ? 'Repairing response'
          : current.status === 'complete' &&
              current.answer_style === 'evidence_quotes'
            ? 'Evidence answer ready'
            : labels[current.status]}
      </h2>
      {#if current.question}<p class="run-question">{current.question}</p>{/if}
      {#if current.retrieval}<div class="notice">
          <strong
            >{current.retrieval.kind === 'workspace'
              ? 'Workspace retrieval'
              : `Retrieval within ${current.retrieval.source_ids.length} selected source${current.retrieval.source_ids.length === 1 ? '' : 's'}`}</strong
          >
          <p>
            {current.evidence.length} passages pinned from {current.retrieval
              .candidate_count} ranked candidates.
            {current.retrieval.degraded_reason === 'deterministic_fake'
              ? 'Deterministic test ranking; this does not measure meaning-search quality.'
              : current.retrieval.effective_mode === 'keyword'
                ? 'Word matches only; meaning search was unavailable or not ready.'
                : 'Wording and meaning retrieval.'}
            {current.retrieval.limited
              ? 'The candidate or context limit excluded some passages.'
              : ''}
            This bounded selection may miss relevant or conflicting evidence. Inspect
            the passages below.
          </p>
        </div>{/if}
      {#if active}<p>
          The run is saved and {current.status}{current.model_name
            ? ` with ${current.model_name}`
            : ''}. Keep the worker running to process it.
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
          The run could not complete safely. No output was published. The pinned
          evidence remains available below.
        </p>{/if}
      {#if current.status === 'cancelled'}<p>
          This run was cancelled. A late worker cannot publish output.
        </p>{/if}
      {#if current.retry_of}<p class="muted">
          Recovery run using the original question and pinned evidence versions.
          Previous usage remains charged.
        </p>{/if}
      {#if current.processing_location === 'external'}<p class="muted">
          This run used external processing by Groq. Its question and selected
          evidence were sent off this machine. Account retention settings apply.
        </p>{/if}
      {#if current.repair_code}<p class="muted">
          One response repair was attempted after output validation failed.
          Rejected prose was discarded.
        </p>{/if}
      {#if current.can_recover || pendingRecovery}
        <form
          class="question-form"
          onsubmit={(event) => {
            event.preventDefault();
            void recover();
          }}
        >
          <h3>Recover this run</h3>
          <p>
            Create one new run from this question and the exact pinned evidence.
            It reserves a new budget and keeps the earlier usage charge.
            Recovery runs cannot create another recovery.
          </p>
          <label class="choice"
            ><input
              type="checkbox"
              bind:checked={recoveryRepair}
              disabled={locked}
            />
            <span
              >Allow one repair in the recovery run.<small
                >Reserves up to two calls within one deadline.</small
              ></span
            ></label
          >
          <label class="choice"
            ><input
              type="checkbox"
              required
              bind:checked={recoveryConsent}
              disabled={locked}
            />
            <span>
              {#if history?.backend === 'groq'}
                I choose to send this question, passage titles, and pinned
                evidence to Groq ({history.model_name}) for a new draft run.
              {:else}
                I choose a new {history?.backend === 'ollama'
                  ? `local AI (${selectedModel?.model_name ?? history.model_name})`
                  : 'deterministic test'} run from this question and pinned evidence.
              {/if}
            </span></label
          >
          <button
            class="secondary"
            disabled={recovering ||
              !!pendingRequest ||
              !history ||
              history.backend === 'off' ||
              !history.provider_id ||
              (!pendingRecovery && !recoveryConsent)}
            >{recovering
              ? 'Submitting…'
              : pendingRecovery
                ? 'Retry same recovery'
                : 'Start recovery run'}</button
          >
        </form>
      {/if}
      {#if !current.is_fake && current.status === 'complete'}<p class="muted">
          {current.answer_style === 'evidence_quotes'
            ? 'These are exact quotations from the pinned passages. Source fidelity was checked; relevance and completeness still need your review.'
            : 'Citation references and quotations were checked. Claim support has not been evaluated.'}
        </p>{/if}
      {#if current.output}
        {#each current.output.limitations as limitation}<p>
            {limitation}
          </p>{/each}
        {#each current.output.claims as claim}<div>
            {#if current.answer_style !== 'evidence_quotes'}<p>
                {claim.text}
              </p>{/if}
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
        Recorded provider attempts: {current.attempts} · maximum {current.allow_repair
          ? 2
          : 1}.
      </p>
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
            <button
              class="text-button"
              disabled={locked}
              onclick={() => open(item.id, true)}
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
  select {
    display: block;
    max-width: 100%;
    margin: 12px 0 20px;
    padding: 10px;
    background: var(--surface, #fbfbfa);
    color: inherit;
    border: 1px solid #deded7;
    border-radius: 4px;
    font: inherit;
  }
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
    select {
      display: block;
      max-width: 100%;
      margin: 12px 0 20px;
      padding: 10px;
      background: var(--surface, #fbfbfa);
      color: inherit;
      border: 1px solid #deded7;
      border-radius: 4px;
      font: inherit;
    }
    .answers-page {
      padding: 28px 22px 50px;
    }
    .search-controls {
      flex-direction: column;
    }
  }
</style>
