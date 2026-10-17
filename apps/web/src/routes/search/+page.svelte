<script lang="ts">
  import { getContext, onMount, onDestroy } from 'svelte';
  import IndexingStatus from '#lib/IndexingStatus.svelte';
  import { MagnifyingGlass, ArrowUpRight } from 'phosphor-svelte';
  import {
    api,
    ApiError,
    searchPageSchema,
    loadLabels,
    type Label,
    type SearchHit,
  } from '#lib/api.ts';
  import { SESSION, type Session } from '#lib/session.ts';
  import { SEARCH, type SearchDraft } from '#lib/search-session.ts';
  const session = getContext<Session>(SESSION);
  const remembered = getContext<SearchDraft>(SEARCH);
  const workspace = $derived($session.workspaces[0]?.id);
  let mode = $state(remembered.mode);
  let query = $state(remembered.query);
  let type = $state(remembered.type);
  let collection = $state(remembered.collection);
  let tag = $state(remembered.tag);
  let collections = $state<Label[]>([]);
  let tags = $state<Label[]>([]);
  let labelError = $state('');
  let items = $state<SearchHit[]>([]);
  let busy = $state(false);
  let error = $state('');
  let searched = $state(false);
  let next = $state<string | null>(null);
  let truncated = $state(false);
  let pending = $state(0);
  let effectiveMode = $state('keyword');
  let degradedReason = $state<string | null>(null);
  let semanticPending = $state(0);
  let semanticFailed = $state(0);
  let submitted = $state('');
  let active: {
    query: string;
    mode: string;
    filters: { types: string[]; collection_ids: string[]; tag_ids: string[] };
  };
  let stopped = false;
  const controller = new AbortController();
  function remember() {
    Object.assign(remembered, { query, mode, type, collection, tag });
  }
  function changeType() {
    remember();
  }
  async function labels() {
    labelError = '';
    try {
      [collections, tags] = await Promise.all([
        loadLabels(workspace, 'collections'),
        loadLabels(workspace, 'tags'),
      ]);
    } catch {
      if (!stopped)
        labelError = 'Collection and tag choices could not be loaded.';
    }
  }
  async function search(more = false) {
    if (busy || (!more && !query.trim())) return;
    remember();
    error = '';
    busy = true;
    if (!more) {
      active = {
        query,
        mode,
        filters: {
          types: type === 'all' ? ['source', 'note'] : [type],
          collection_ids: collection ? [collection] : [],
          tag_ids: tag ? [tag] : [],
        },
      };
      submitted = query;
      items = [];
      next = null;
    }
    try {
      const result = await api(
        `/workspaces/${workspace}/search`,
        searchPageSchema,
        {
          method: 'POST',
          body: JSON.stringify({
            ...active,
            limit: 20,
            cursor: more ? next : null,
          }),
          signal: controller.signal,
        },
      );
      if (stopped) return;
      items = more ? [...items, ...result.items] : result.items;
      next = result.next_cursor;
      truncated = result.truncated;
      pending = result.pending_notes + result.pending_sources;
      effectiveMode = result.effective_mode;
      degradedReason = result.degraded_reason;
      semanticPending = result.pending_embeddings;
      semanticFailed = result.failed_embeddings;
      searched = true;
    } catch (e) {
      if (stopped) return;
      items = [];
      next = null;
      searched = false;
      error =
        e instanceof ApiError && e.status === 410
          ? 'These results expired. Search again for a fresh result set.'
          : e instanceof ApiError && e.status === 404
            ? 'The workspace or selected filter is unavailable. Refresh your choices and try again.'
            : 'Search could not be completed. Your query is kept; try again when connected.';
    } finally {
      busy = false;
    }
  }
  onMount(() => {
    void labels();
    if (query.trim()) void search();
  });
  onDestroy(() => {
    stopped = true;
    controller.abort();
  });
</script>

<svelte:head><title>Search · Fieldnotes</title></svelte:head>
<div class="search-page">
  <div class="page-heading">
    <div>
      <span class="eyebrow">RETURN TO SOMETHING YOU READ</span>
      <h1>Find the passage.</h1>
      <p>Search your sources and authored notes by wording or meaning.</p>
    </div>
  </div>
  <IndexingStatus {workspace} />
  <form
    class="keyword-form"
    aria-label="Workspace search"
    onsubmit={(event) => {
      event.preventDefault();
      void search();
    }}
  >
    <label for="keyword-query">Words or phrase</label>
    <div class="keyword-input">
      <MagnifyingGlass aria-hidden="true" size={22} /><input
        id="keyword-query"
        type="search"
        maxlength="1000"
        required
        bind:value={query}
        oninput={remember}
        placeholder={'Try a name, identifier, or "exact phrase"'}
      /><button class="primary" disabled={busy || !query.trim()} type="submit"
        >{busy ? 'Searching…' : 'Search'}</button
      >
    </div>
    <div class="keyword-filters">
      <label for="search-mode"
        >Match by<select id="search-mode" bind:value={mode} onchange={remember}>
          <option value="keyword">Words & phrases</option>
          <option value="hybrid">Words & meaning</option>
          <option value="semantic">Meaning</option>
        </select></label
      >
      <label for="search-type"
        >Search in<select
          id="search-type"
          bind:value={type}
          onchange={changeType}
          ><option value="all">Sources & notes</option><option value="source"
            >Imported sources</option
          ><option value="note">Authored notes</option></select
        ></label
      >
      <label for="search-collection"
        >Collection<select
          id="search-collection"
          bind:value={collection}
          onchange={remember}
          ><option value="">All collections</option
          >{#each collections as label}<option value={label.id}
              >{label.name}</option
            >{/each}</select
        ></label
      >
      <label for="search-tag"
        >Tag<select id="search-tag" bind:value={tag} onchange={remember}
          ><option value="">All tags</option>{#each tags as label}<option
              value={label.id}>{label.name}</option
            >{/each}</select
        ></label
      >
    </div>
    <p class="muted search-help">
      Quote a phrase for exact keyword matching. Meaning search uses a local
      model when enabled. Collection and tag filters apply to every search mode.
    </p>
    {#if labelError}<p role="alert">
        {labelError}
        <button type="button" class="text-button" onclick={labels}
          >Refresh filter choices</button
        >
      </p>{/if}
  </form>
  {#if error}<div class="notice" role="alert">
      {error}<button class="text-button" onclick={() => search()}
        >Retry search</button
      >
    </div>{/if}
  {#if busy}<p role="status" class="search-feedback">
      Searching your workspace…
    </p>{:else if searched}
    <div class="search-results-heading">
      <h2>Results for “{submitted}”</h2>
      <p role="status">
        {items.length} passage{items.length === 1 ? '' : 's'} loaded · {effectiveMode}
        search
      </p>
    </div>
    {#if degradedReason && degradedReason !== 'deterministic_fake'}<p
        class="notice"
        role="status"
      >
        {degradedReason === 'semantic_disabled'
          ? 'Meaning search is not enabled. Showing keyword results.'
          : degradedReason === 'semantic_index_not_ready'
            ? 'No complete meaning index is ready for this scope. Showing keyword results.'
            : 'The local meaning model is unavailable. Showing keyword results.'}
      </p>{/if}
    {#if degradedReason === 'deterministic_fake'}<p
        class="notice"
        role="status"
      >
        Test embeddings: these results do not demonstrate meaning matching.
      </p>{/if}
    {#if semanticPending > 0}<p class="notice" role="status">
        {semanticPending} passage{semanticPending === 1 ? '' : 's'} waiting for meaning
        indexing. Keyword search remains available.{semanticFailed > 0
          ? ` ${semanticFailed} require an indexing retry.`
          : ''}
      </p>{/if}
    {#if effectiveMode !== 'keyword'}<p class="muted search-help">
        Meaning matches are candidate passages. Open the evidence to judge
        relevance.
      </p>{/if}
    {#if pending > 0}<p class="notice" role="status">
        {pending} readable source or note revision{pending === 1
          ? ' is'
          : 's are'} waiting for keyword indexing. Search again after the worker finishes.
      </p>{/if}
    {#if items.length === 0}<section class="empty-state">
        <h2>No matching passages.</h2>
        <p>
          Try fewer words or a different phrase. Processing sources and
          unindexed revisions do not appear yet.
        </p>
      </section>{/if}
  {:else if !error}<section class="empty-state">
      <h2>A word can bring it back.</h2>
      <p>
        Search runs inside your private workspace. Open a result to inspect its
        exact text and provenance.
      </p>
      <a href="/sources" class="quiet-link"
        >Bring in a source <ArrowUpRight aria-hidden="true" size={16} /></a
      >
    </section>{/if}
  <section aria-label="Search results" class="search-results" aria-busy={busy}>
    {#each items as hit (hit.evidence_id)}<article class="search-result">
        <div class="search-result-meta">
          <span
            >{hit.origin === 'authored'
              ? 'AUTHORED NOTE'
              : 'IMPORTED SOURCE'}</span
          >{#if hit.page_number}<span>Original page {hit.page_number}</span
            >{/if}
        </div>
        <h2><a href={hit.evidence_url}>{hit.title}</a></h2>
        <p class="search-excerpt">{hit.excerpt}</p>
        {#if hit.excerpt_has_more}<p class="muted">
            Preview of a longer passage
          </p>{/if}<a class="quiet-link" href={hit.evidence_url}
          >Open exact passage <ArrowUpRight aria-hidden="true" size={16} /></a
        >
      </article>{/each}
  </section>
  {#if next}<button
      class="secondary"
      disabled={busy}
      onclick={() => search(true)}>Load more results</button
    >{/if}
  {#if searched && truncated}<p class="search-help muted">
      This search reached a result or candidate limit. It keeps up to three
      passages per document. Narrow your query or filters to explore more.
    </p>{/if}
</div>
