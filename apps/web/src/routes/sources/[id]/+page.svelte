<script lang="ts">
  import { getContext, onMount, onDestroy, tick } from 'svelte';
  import { page } from '$app/state';
  import { beforeNavigate, goto } from '$app/navigation';
  import {
    api,
    ApiError,
    sourceSchema,
    sourceTextSchema,
    deletionSchema,
    type Source,
  } from '#lib/api.ts';
  import NoteOrganization from '#lib/NoteOrganization.svelte';
  import SourceUpdates from '#lib/SourceUpdates.svelte';
  import SourceConnections from '#lib/SourceConnections.svelte';
  import AnnotationPanel from '#lib/AnnotationPanel.svelte';
  import { SESSION, type Session } from '#lib/session.ts';
  const session = getContext<Session>(SESSION);
  const workspace = $derived($session.workspaces[0]?.id);
  const id = page.params.id;
  let reader = $state<HTMLElement>();
  let organizationDirty = $state(false);
  let linkDirty = $state(false);
  let updateDirty = $state(false);
  beforeNavigate((event) => {
    if (
      (organizationDirty || linkDirty || updateDirty) &&
      !window.confirm(
        'Discard unsaved source organization, connection or update changes?',
      )
    )
      event.cancel();
  });
  let annotationDirty = $state(false);
  const quotedEnd = Number(page.url.searchParams.get('end_char')) || 0;
  const pinnedGeneration = page.url.searchParams.get('generation_id');
  const initialStart = Math.max(
    0,
    Number(page.url.searchParams.get('start_char')) || 0,
  );
  const initialPage = Number(page.url.searchParams.get('page_number')) || null;
  const base = $derived(`/workspaces/${workspace}/sources/${id}`);
  let source = $state<Source>();
  let text = $state<Awaited<ReturnType<typeof fetchText>>>();
  let error = $state('');
  let loading = $state(true);
  let moving = $state(false);
  let busy = $state(false);
  let dialog: HTMLDialogElement;
  let keepButton: HTMLButtonElement;
  let deleteButton = $state<HTMLButtonElement>();
  let stopped = false;
  let timer: ReturnType<typeof setTimeout>;
  function fetchText(
    start = 0,
    generation = source?.active_generation_id,
    pageNumber: number | null = null,
  ) {
    return api(
      `${base}/text?generation_id=${encodeURIComponent(generation ?? '')}&start_char=${start}${pageNumber ? '&page_number=' + pageNumber : ''}`,
      sourceTextSchema,
    );
  }
  async function load() {
    clearTimeout(timer);
    try {
      const result = await api(base, sourceSchema);
      if (stopped) return false;
      source = result;
      error = '';
      if ((source.active_generation_id || pinnedGeneration) && !text)
        await move(initialStart, initialPage);
      if (source.processing) timer = setTimeout(() => void load(), 2000);
      return true;
    } catch (e) {
      if (e instanceof ApiError && e.status === 404) {
        source = undefined;
        text = undefined;
      }
      if (!stopped)
        error =
          e instanceof ApiError && e.status === 404
            ? 'This source is unavailable or has been deleted.'
            : 'Could not refresh this source. Check your connection and retry.';
      return false;
    } finally {
      loading = false;
    }
  }
  async function move(start: number, pageNumber = text?.page_number ?? null) {
    if (moving) return;
    if (
      annotationDirty &&
      !window.confirm('Discard your unsaved annotation draft?')
    )
      return;
    moving = true;
    try {
      const result = await fetchText(
        start,
        text?.generation_id ?? pinnedGeneration ?? source?.active_generation_id,
        pageNumber,
      );
      if (!stopped) {
        text = result;
        error = '';
      }
    } catch {
      if (!stopped)
        error = 'Reader text could not be loaded. Retry when connected.';
    } finally {
      moving = false;
    }
  }
  async function processing(retry: boolean) {
    if (!source || busy) return;
    busy = true;
    error = '';
    clearTimeout(timer);
    try {
      source = await api(
        retry
          ? `${base}/retry`
          : `/workspaces/${workspace}/jobs/${source.job_id}/cancel`,
        sourceSchema,
        { method: 'POST' },
      );
      await load();
    } catch {
      error =
        'This action was not confirmed. Refresh the source before trying again.';
    } finally {
      busy = false;
    }
  }
  async function confirmDelete() {
    dialog.showModal();
    await tick();
    keepButton.focus();
  }
  function closeDialog() {
    dialog.close();
    deleteButton?.focus();
  }
  function trap(event: KeyboardEvent) {
    if (event.key === 'Tab') {
      const controls = Array.from(
        dialog.querySelectorAll<HTMLButtonElement>('button:not([disabled])'),
      );
      const first = controls[0],
        last = controls[controls.length - 1];
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last?.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first?.focus();
      }
    }
  }
  async function remove() {
    if (!source || busy) return;
    busy = true;
    error = '';
    clearTimeout(timer);
    try {
      const result = await api(base, deletionSchema, {
        method: 'DELETE',
        headers: { 'If-Match': `"${source.current_revision_id}"` },
      });
      text = undefined;
      source = undefined;
      organizationDirty = false;
      linkDirty = false;
      updateDirty = false;
      await tick();
      await goto(`/deletions/${result.id}`);
    } catch (e) {
      error =
        e instanceof ApiError && e.status === 412
          ? 'This source changed. Refresh before deleting it.'
          : 'Deletion was not confirmed. Refresh or retry; the same request is safe to repeat.';
      closeDialog();
    } finally {
      busy = false;
    }
  }
  onMount(() => {
    void load();
  });
  onDestroy(() => {
    stopped = true;
    clearTimeout(timer);
  });
</script>

<svelte:head
  ><title>{source?.title ?? 'Source'} · Fieldnotes</title></svelte:head
>
<div class="source-reader-page">
  <a class="quiet-link" href="/sources"
    ><span aria-hidden="true">←</span> Back to sources</a
  >
  {#if loading}<p role="status">Opening source…</p>{/if}
  {#if source}
    <div class="page-heading">
      <div>
        <span class="eyebrow"
          >IMPORTED SOURCE · {source.kind === 'pdf'
            ? 'PDF'
            : source.kind === 'markdown'
              ? 'MARKDOWN'
              : 'TEXT'}</span
        >
        <h1>{source.title}</h1>
        <p>
          {source.filename} · Captured {new Date(
            source.captured_at,
          ).toLocaleDateString()}
        </p>
      </div>
    </div>
    <section class="source-status" aria-label="Source processing">
      <p role="status">{source.state_label}</p>
      {#if source.embedding_profile_id && source.active_generation_id}
        <p>
          Meaning index {source.semantic_ready ? 'ready' : 'pending'} ·
          <a href="/search#meaning-index-status">Check index status</a>
        </p>
      {/if}
      {#if source.error_message}<p>{source.error_message}</p>{/if}
      <div class="source-actions">
        {#if source.processing}<button
            class="secondary"
            disabled={busy}
            onclick={() => processing(false)}>Cancel processing</button
          >{/if}
        {#if source.can_retry}<button
            class="secondary"
            disabled={busy}
            onclick={() => processing(true)}>Retry processing</button
          >{/if}
        <a
          class="quiet-link"
          href={`/api/v1${base}/download`}
          download
          data-sveltekit-reload>Download original ↗</a
        >
      </div>
    </section>
    {#if text}
      {#if text.generation_id !== source.active_generation_id || text.revision_id !== source.current_revision_id || source.processing}
        <div class="notice">
          <p>
            You are reading a preserved reader version from {text.filename}.
            Saved quotations stay attached to this version.
          </p>
          {#if source.active_generation_id && text.generation_id !== source.active_generation_id}<a
              class="quiet-link"
              href={`/sources/${id}?generation_id=${source.active_generation_id}`}
              >Open current reader</a
            >{/if}
        </div>
      {/if}
      <section class="canonical-reader" aria-labelledby="reader-heading">
        <div class="source-section-heading">
          <h2 id="reader-heading">Reader text</h2>
          <span class="muted">Imported material</span>
        </div>
        <p class="muted">
          {text.media_type === 'application/pdf'
            ? 'Extracted text, separated by original PDF page. Page numbers refer to positions in the original, not printed labels.'
            : 'Normalized UTF-8 text. Markdown syntax is shown as written.'}
        </p>
        <a
          class="quiet-link"
          href={`/api/v1${base}/download?revision_id=${encodeURIComponent(text.revision_id)}`}
          download
          data-sveltekit-reload>Download reader original ↗</a
        >
        {#each text.warnings as warning}<p class="source-extraction-warning">
            {warning}
          </p>{/each}
        {#if text.page_number !== null}
          <nav class="pdf-pages" aria-label="PDF pages">
            <button
              class="secondary"
              disabled={moving || text.page_number === 1}
              onclick={() => move(0, text!.page_number! - 1)}
              >Previous page</button
            >
            <div class="pdf-page-picker">
              <label for="pdf-page">PDF page</label>
              <select
                id="pdf-page"
                value={text.page_number}
                disabled={moving}
                onchange={(event) => {
                  const requestedPage = Number(event.currentTarget.value);
                  event.currentTarget.value = String(text!.page_number);
                  void move(0, requestedPage);
                }}
              >
                {#each text.pages as pdfPage}<option value={pdfPage.page}
                    >{pdfPage.page} of {text.pages.length}{pdfPage.empty
                      ? ' · no text'
                      : ''}</option
                  >{/each}
              </select>
            </div>
            <button
              class="secondary"
              disabled={moving || text.page_number === text.pages.length}
              onclick={() => move(0, text!.page_number! + 1)}>Next page</button
            >
          </nav>
        {/if}
        {#if text.page_number !== null && !text.text}<p
            class="notice"
            role="status"
          >
            No text was extracted on this page. It may be blank or need OCR.
            Download the original to inspect it.
          </p>{/if}
        <pre
          bind:this={reader}
          class="source-text"
          aria-label="Source text"
          aria-busy={moving}>{#if initialStart >= text.start_char && quotedEnd > initialStart && quotedEnd <= text.end_char}{Array.from(
              text.text,
            )
              .slice(0, initialStart - text.start_char)
              .join('')}<mark
              >{Array.from(text.text)
                .slice(
                  initialStart - text.start_char,
                  quotedEnd - text.start_char,
                )
                .join('')}</mark
            >{Array.from(text.text)
              .slice(quotedEnd - text.start_char)
              .join('')}{:else}{text.text}{/if}</pre>
        <nav class="reader-pagination" aria-label="Reader segments">
          <button
            class="secondary"
            disabled={moving || text.start_char === text.page_start_char}
            onclick={() =>
              move(Math.max(text!.page_start_char, text!.start_char - 16000))}
            >Previous segment</button
          ><span
            >Characters {new Intl.NumberFormat().format(
              text.text ? text.start_char + 1 : text.start_char,
            )}–{new Intl.NumberFormat().format(text.end_char)} of {new Intl.NumberFormat().format(
              text.total_chars,
            )}</span
          ><button
            class="secondary"
            disabled={moving || !text.has_more}
            onclick={() => move(text!.end_char)}>Next segment</button
          >
        </nav>
      </section>
      {#key text.generation_id + ':' + text.start_char}<AnnotationPanel
          {workspace}
          sourceId={source.id}
          generationId={text.generation_id}
          text={text.text}
          startChar={text.start_char}
          {reader}
          onDirty={(dirty) => (annotationDirty = dirty)}
        />{/key}
    {:else if !source.processing && !error}<div class="empty-state">
        <h2>Reader text is not ready.</h2>
        <p>
          {source.can_retry
            ? 'Retry processing to prepare this source. Your original is kept.'
            : 'Download the original or refresh the source status.'}
        </p>
        <button class="secondary" onclick={load}>Refresh source</button>
      </div>{/if}
    <SourceUpdates
      {workspace}
      {source}
      onAccepted={load}
      onDraftChange={(dirty) => (updateDirty = dirty)}
    />
    <NoteOrganization
      {workspace}
      noteId={source.id}
      entityKind="source"
      metadataRevision={source.metadata_revision}
      onDraftChange={(dirty) => (organizationDirty = dirty)}
    />
    <SourceConnections
      {workspace}
      contentKind="source"
      contentId={source.id}
      onDraftChange={(dirty) => (linkDirty = dirty)}
    />
    <details class="source-provenance">
      <summary>Source provenance</summary>
      <dl>
        <dt>Original SHA-256</dt>
        <dd>{source.original_sha256}</dd>
        <dt>Current source revision</dt>
        <dd>{source.current_revision_id}</dd>
        {#if text}<dt>Reader source revision</dt>
          <dd>{text.revision_id}</dd>
          <dt>Reader generation</dt>
          <dd>{text.generation_id}</dd>
          <dt>Canonical SHA-256</dt>
          <dd>{text.canonical_sha256}</dd>
          <dt>Normalization</dt>
          <dd>{text.normalization_version}</dd>{/if}
      </dl>
      <p class="muted">
        Keyword search becomes available after background indexing. Annotations
        preserve the exact quotation separately from your commentary.
      </p>
    </details>
    <div class="source-delete">
      <button
        bind:this={deleteButton}
        class="text-button"
        onclick={confirmDelete}
        disabled={busy}>Delete source</button
      >
    </div>
  {/if}
  {#if error}<div class="notice" role="alert">
      {error}<button class="text-button" onclick={load}>Refresh source</button>
    </div>{/if}
  <dialog
    bind:this={dialog}
    aria-labelledby="source-delete-heading"
    onkeydown={trap}
    oncancel={(event) => {
      event.preventDefault();
      closeDialog();
    }}
  >
    <h2 id="source-delete-heading">Delete this source?</h2>
    <p>
      Every version will be hidden immediately. The worker will remove all
      stored originals and reader text. Saved quotations and annotation
      commentary are removed. Authored note text stays intact. This cannot be
      undone.
    </p>
    <div class="source-actions">
      <button
        bind:this={keepButton}
        class="secondary"
        disabled={busy}
        onclick={closeDialog}>Keep source</button
      ><button class="primary" disabled={busy} onclick={remove}
        >{busy ? 'Deleting…' : 'Delete permanently'}</button
      >
    </div>
  </dialog>
</div>
