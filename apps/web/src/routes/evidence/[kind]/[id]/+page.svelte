<script lang="ts">
  import { getContext, onMount, onDestroy } from 'svelte';
  import { page } from '$app/state';
  import { api, ApiError, evidenceSchema, type Evidence } from '#lib/api.ts';
  import AnnotationPanel from '#lib/AnnotationPanel.svelte';
  import { SESSION, type Session } from '#lib/session.ts';
  const session = getContext<Session>(SESSION);
  const workspace = $derived($session.workspaces[0]?.id);
  let reader = $state<HTMLElement>();
  let evidence = $state<Evidence>();
  let error = $state('');
  let busy = $state(true);
  let stopped = false;
  async function load() {
    error = '';
    busy = true;
    evidence = undefined;
    try {
      const result = await api(
        `/workspaces/${workspace}/evidence/${encodeURIComponent(page.params.kind ?? '')}/${encodeURIComponent(page.params.id ?? '')}`,
        evidenceSchema,
      );
      if (!stopped) evidence = result;
    } catch (e) {
      if (!stopped)
        error =
          e instanceof ApiError && e.status === 404
            ? 'This evidence is unavailable or has been deleted. Return to search for current results.'
            : 'Evidence could not be loaded. Try again when connected.';
    } finally {
      busy = false;
    }
  }
  onMount(() => {
    void load();
  });
  onDestroy(() => {
    stopped = true;
  });
</script>

<svelte:head
  ><title>{evidence?.title ?? 'Evidence'} · Fieldnotes</title></svelte:head
>
<div class="evidence-page">
  <a class="quiet-link" href="/search">← Back to search</a>
  {#if busy}<p role="status">Opening the exact passage…</p>{/if}
  {#if error}<div class="notice" role="alert">
      {error}<button class="text-button" onclick={load}>Retry evidence</button>
    </div>{/if}
  {#if evidence}
    <div class="page-heading">
      <div>
        <span class="eyebrow"
          >{evidence.origin === 'authored'
            ? 'AUTHORED NOTE · SAVED REVISION'
            : 'IMPORTED SOURCE · EXTRACTED TEXT'}</span
        >
        <h1>{evidence.title}</h1>
        <p>
          {evidence.page_number
            ? `Original PDF page ${evidence.page_number} · `
            : ''}Characters {evidence.start_char}–{evidence.end_char}
        </p>
      </div>
    </div>
    {#if !evidence.is_current}<p class="notice">
        This passage belongs to an earlier saved version. Its text has not been
        replaced with the current version.
      </p>{/if}
    <section aria-label="Exact evidence">
      <h2 class="sr-only">Exact passage</h2>
      <pre bind:this={reader} class="evidence-text">{evidence.text}</pre>
      {#if !evidence.text}<p>
          This saved note has an empty body. Its title matched the search.
        </p>{/if}
    </section>
    <p class="muted evidence-explanation">
      {evidence.origin === 'authored'
        ? 'These are your words from this saved revision. Opening the editor shows the current note.'
        : 'This is the exact stored extraction, including its spacing. Check the original for PDF layout and table relationships.'}
    </p>
    <a class="secondary" href={evidence.reader_url}
      >{evidence.target_type === 'source'
        ? 'Read this source version'
        : 'Open current note'}</a
    >
    <details class="source-provenance">
      <summary>Passage provenance</summary>
      <dl>
        <dt>Revision</dt>
        <dd>{evidence.revision_id}</dd>
        {#if evidence.generation_id}<dt>Generation</dt>
          <dd>{evidence.generation_id}</dd>{/if}
        <dt>Passage SHA-256</dt>
        <dd>{evidence.text_sha256}</dd>
        <dt>Chunker version</dt>
        <dd>{evidence.chunker_version}</dd>
      </dl>
      <p class="muted">
        Exact provenance identifies the text used. It does not establish that a
        claim is true or supported.
      </p>
    </details>
    {#if evidence.target_type === 'source' && evidence.generation_id}<AnnotationPanel
        {workspace}
        sourceId={evidence.target_id}
        generationId={evidence.generation_id}
        text={evidence.text}
        startChar={evidence.start_char}
        {reader}
      />{/if}
  {/if}
</div>
