<script lang="ts">
  import { getContext, onMount, onDestroy } from 'svelte';
  import { beforeNavigate, goto } from '$app/navigation';
  import {
    api,
    ApiError,
    sourceSchema,
    sourcesPageSchema,
    capabilitiesSchema,
    type Source,
    loadLabels,
    type Label,
  } from '#lib/api.ts';
  import { SESSION, type Session } from '#lib/session.ts';
  const session = getContext<Session>(SESSION);
  const workspace = $derived($session.workspaces[0]?.id);
  let collection = $state(''),
    tag = $state('');
  let collections = $state<Label[]>([]),
    tags = $state<Label[]>([]);
  let labelsError = $state('');
  let requestVersion = 0;
  async function labels() {
    try {
      [collections, tags] = await Promise.all([
        loadLabels(workspace, 'collections'),
        loadLabels(workspace, 'tags'),
      ]);
      labelsError = '';
    } catch {
      labelsError = 'Filter choices could not be loaded.';
    }
  }
  function listUrl(cursor: string | null = null) {
    const params = new URLSearchParams();
    if (collection) params.set('collection_id', collection);
    if (tag) params.set('tag_id', tag);
    if (cursor) params.set('cursor', cursor);
    return `/workspaces/${workspace}/sources?${params}`;
  }
  async function filterChanged() {
    requestVersion++;
    sources = [];
    next = null;
    refreshing = false;
    loading = true;
    await load();
  }
  let sources = $state<Source[]>([]);
  let capabilities = $state<Awaited<ReturnType<typeof loadCapabilities>>>();
  let loading = $state(true);
  let listError = $state('');
  let error = $state('');
  let uploading = $state(false);
  let refreshing = $state(false);
  let file = $state<File>();
  let title = $state('');
  let key = '';
  let next = $state<string | null>(null);
  let leaving = $state<string | null>(null);
  let stopped = false;
  let timer: ReturnType<typeof setTimeout>;
  const draft = $derived(!!file || !!title);
  function loadCapabilities() {
    return api(
      `/workspaces/${workspace}/imports/capabilities`,
      capabilitiesSchema,
    );
  }
  async function load(more = false) {
    if (refreshing) return;
    refreshing = true;
    const version = requestVersion;
    clearTimeout(timer);
    listError = '';
    try {
      const result = await api(listUrl(more ? next : null), sourcesPageSchema);
      if (stopped || version !== requestVersion) return;
      // Refresh each loaded page so polling never removes a previously loaded source.
      if (more) sources = [...sources, ...result.items];
      else {
        const refreshed = [...result.items];
        let cursor = result.next_cursor;
        while (cursor && refreshed.length < sources.length) {
          const page = await api(listUrl(cursor), sourcesPageSchema);
          if (stopped || version !== requestVersion) return;
          refreshed.push(...page.items);
          cursor = page.next_cursor;
        }
        sources = refreshed;
        result.next_cursor = cursor;
      }
      next = result.next_cursor;
      if (sources.some((source) => source.processing))
        timer = setTimeout(() => void load(), 3000);
    } catch {
      if (!stopped && version === requestVersion)
        listError =
          'Sources could not be loaded. Check your connection and retry.';
    } finally {
      if (version === requestVersion) {
        loading = false;
        refreshing = false;
      }
    }
  }
  async function initialize() {
    try {
      capabilities = await loadCapabilities();
    } catch {
      error = 'Upload settings are unavailable. Retry to enable capture.';
    }
    await load();
  }
  onMount(() => {
    void initialize();
    void labels();
  });
  onDestroy(() => {
    stopped = true;
    clearTimeout(timer);
  });
  beforeNavigate((navigation) => {
    if (!draft) return;
    navigation.cancel();
    if (!navigation.willUnload && navigation.to)
      leaving = navigation.to.url.href;
  });
  async function discard() {
    const destination = leaving;
    file = undefined;
    title = '';
    leaving = null;
    if (destination) await goto(destination);
  }
  function changed() {
    key = '';
    error = '';
  }
  async function upload(event: SubmitEvent) {
    event.preventDefault();
    if (!file || !capabilities || uploading) return;
    if (file.size > capabilities.max_upload_bytes) {
      error = 'This file exceeds the upload limit.';
      return;
    }
    uploading = true;
    error = '';
    key ||= crypto.randomUUID();
    const body = new FormData();
    body.set('file', file);
    body.set('title', title.trim() || file.name);
    try {
      const result = await api(
        `/workspaces/${workspace}/imports`,
        sourceSchema,
        { method: 'POST', headers: { 'Idempotency-Key': key }, body },
      );
      file = undefined;
      title = '';
      key = '';
      await goto(`/sources/${result.id}`);
    } catch (e) {
      const messages: Record<string, string> = {
        unsupported_type:
          'Choose a UTF-8 .txt/.md file or a PDF with a valid PDF header.',
        invalid_utf8:
          'This file must contain non-empty UTF-8 text without binary controls.',
        empty_text: 'This file contains no readable text.',
        text_too_large: 'This file exceeds the reader text limit.',
        request_too_large: 'This file exceeds the upload request limit.',
        upload_too_large: 'This file exceeds the upload limit.',
        import_queue_full:
          'The processing queue is full. Wait for a source to finish or cancel one, then retry.',
        source_storage_limit:
          'Source storage is full. Delete an old source and wait for cleanup before retrying.',
      };
      error =
        e instanceof ApiError && messages[e.code]
          ? messages[e.code]
          : 'Upload was not confirmed. Your selection is kept; retry uses the same request to avoid duplicates.';
    } finally {
      uploading = false;
    }
  }
</script>

<svelte:head><title>Sources · Fieldnotes</title></svelte:head>
<div class="sources-page">
  <div class="page-heading">
    <div>
      <span class="eyebrow">THE MATERIAL YOU THINK WITH</span>
      <h1>Your sources.</h1>
      <p>Keep the original. Read with a clear trail back to it.</p>
    </div>
  </div>
  <section class="capture-section" aria-labelledby="capture-heading">
    <div>
      <h2 id="capture-heading">Bring in a source</h2>
      <p class="muted">
        Imported material stays separate from your authored notes.
      </p>
      {#if capabilities}<p id="upload-limits" class="muted">
          {capabilities.description} Maximum {new Intl.NumberFormat().format(
            capabilities.max_upload_bytes,
          )} bytes per file.
        </p>{/if}
    </div>
    <form onsubmit={upload} aria-label="Import source">
      <label for="source-file">Text, Markdown or PDF file</label>
      <input
        id="source-file"
        type="file"
        accept={capabilities?.formats.join(',') ?? '.txt,.md,.pdf'}
        aria-describedby="upload-limits"
        disabled={uploading || !capabilities}
        required
        onchange={(event) => {
          file = event.currentTarget.files?.[0];
          changed();
        }}
      />
      <label for="source-title"
        >Source title <span class="muted">(optional)</span></label
      >
      <input
        id="source-title"
        type="text"
        maxlength="300"
        bind:value={title}
        oninput={changed}
        disabled={uploading}
        placeholder="Use the file name"
      />
      <button
        class="primary"
        type="submit"
        disabled={uploading || !file || !capabilities}
        >{uploading ? 'Uploading…' : 'Import source'}</button
      >
      {#if error}<p role="alert">{error}</p>
        {#if !capabilities}<button
            type="button"
            class="secondary"
            onclick={initialize}>Retry upload settings</button
          >{/if}{/if}
    </form>
  </section>
  {#if leaving}<div class="notice" role="alert">
      <p>
        Your import has not been submitted. Leave and discard your selection?
      </p>
      <div class="source-actions">
        <button class="secondary" onclick={() => (leaving = null)}
          >Keep selection</button
        ><button class="text-button" onclick={discard}>Discard and leave</button
        >
      </div>
    </div>{/if}
  <section aria-labelledby="sources-heading" class="source-list">
    <div class="source-section-heading">
      <h2 id="sources-heading">Imported sources</h2>
      <a class="quiet-link" href="/library">Your authored notes ↗</a>
    </div>
    <section aria-label="Filter source organization" class="keyword-filters">
      <label
        >Collection<select bind:value={collection} onchange={filterChanged}
          ><option value="">All collections</option
          >{#each collections as label}<option value={label.id}
              >{label.name}</option
            >{/each}</select
        ></label
      ><label
        >Tag<select bind:value={tag} onchange={filterChanged}
          ><option value="">All tags</option>{#each tags as label}<option
              value={label.id}>{label.name}</option
            >{/each}</select
        ></label
      ><button
        class="text-button"
        onclick={() => {
          collection = '';
          tag = '';
          void filterChanged();
        }}>Clear source filters</button
      >
    </section>
    {#if labelsError}<p role="alert">
        {labelsError}<button class="text-button" onclick={labels}
          >Refresh filter choices</button
        >
      </p>{/if}
    {#if listError}<div class="notice" role="alert">
        {listError}<button class="text-button" onclick={() => load()}
          >Retry sources</button
        >
      </div>{/if}
    {#if loading}<p role="status">
        Loading sources…
      </p>{:else if sources.length === 0 && !listError}<div class="empty-state">
        <h3>
          {collection || tag
            ? 'No sources match these filters.'
            : 'A place for your reading.'}
        </h3>
        <p>
          Import a text above to keep its original and prepare a private reader.
        </p>
      </div>{:else}
      {#each sources as source (source.id)}<a
          class="source-row"
          href={`/sources/${source.id}`}
          ><div>
            <h3>{source.title}</h3>
            <p class="muted">
              {source.filename} · {new Intl.NumberFormat().format(
                source.byte_count,
              )} bytes
            </p>
          </div>
          <span
            >{source.state_label}{#if source.embedding_profile_id && source.active_generation_id}
              · Meaning {source.semantic_ready ? 'ready' : 'pending'}{/if}</span
          ></a
        >{/each}
      {#if next}<button
          class="secondary"
          disabled={refreshing}
          onclick={() => load(true)}>Load more sources</button
        >{/if}
    {/if}
  </section>
</div>
