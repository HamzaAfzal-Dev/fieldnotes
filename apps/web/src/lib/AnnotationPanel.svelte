<script lang="ts">
  import { onMount, onDestroy, tick } from 'svelte';
  import { z } from 'zod';
  import { beforeNavigate } from '$app/navigation';
  import {
    api,
    ApiError,
    annotationSchema,
    annotationPageSchema,
    annotationCandidatesSchema,
    type Annotation,
  } from '#lib/api.ts';
  import { quoteRanges, selectedQuote } from '#lib/locators.ts';
  let {
    workspace,
    sourceId,
    generationId,
    text,
    startChar,
    reader,
    onDirty = () => {},
  }: {
    workspace: string;
    sourceId: string;
    generationId: string;
    text: string;
    startChar: number;
    reader?: HTMLElement;
    onDirty?: (dirty: boolean) => void;
  } = $props();
  let addButton = $state<HTMLButtonElement>();
  let items = $state<Annotation[]>([]),
    next = $state<string | null>(null);
  let loading = $state(true),
    listError = $state('');
  let choices = $state<{ id: string; title: string }[]>([]),
    choiceNext = $state<string | null>(null);
  let choiceError = $state('');
  let open = $state(false),
    quote = $state(''),
    commentary = $state(''),
    noteId = $state('');
  let selected = $state(''),
    editing = $state<Annotation | null>(null);
  let busy = $state(false),
    error = $state(''),
    notice = $state(''),
    conflict = $state(false),
    uncertain = $state(false);
  let removing = $state<Annotation | null>(null);
  let frozen = $state('');
  let key = crypto.randomUUID(),
    stopped = false;
  const ranges = $derived(quoteRanges(text, quote, startChar));
  const located = $derived(
    ranges.find((range) => String(range.start) === selected) ??
      (ranges.length === 1 ? ranges[0] : undefined),
  );
  const dirty = $derived(
    (open &&
      (editing
        ? commentary !== editing.commentary ||
          noteId !== (editing.note_id ?? '')
        : !!(quote || commentary || noteId))) ||
      uncertain,
  );
  $effect(() => {
    onDirty(dirty);
  });
  beforeNavigate((event) => {
    if (dirty && !window.confirm('Discard your unsaved annotation draft?'))
      event.cancel();
  });
  function beforeUnload(event: BeforeUnloadEvent) {
    if (dirty) {
      event.preventDefault();
      event.returnValue = '';
    }
  }
  onMount(() => {
    void load();
    void candidates();
    window.addEventListener('beforeunload', beforeUnload);
  });
  onDestroy(() => {
    stopped = true;
    onDirty(false);
    window.removeEventListener('beforeunload', beforeUnload);
  });
  async function load(more = false) {
    loading = true;
    listError = '';
    try {
      const result = await api(
        `/workspaces/${workspace}/annotations?source_id=${sourceId}${more && next ? '&cursor=' + encodeURIComponent(next) : ''}`,
        annotationPageSchema,
      );
      if (stopped) return;
      const live = result.items.filter(
        (item): item is Annotation => item.state === 'active',
      );
      items = more ? [...items, ...live] : live;
      next = result.next_cursor;
    } catch {
      items = [];
      if (!stopped)
        listError =
          'Annotations could not be loaded. Your reader remains available.';
    } finally {
      loading = false;
    }
  }
  async function candidates(more = false) {
    choiceError = '';
    try {
      const result = await api(
        `/workspaces/${workspace}/annotations/note-candidates${more && choiceNext ? '?cursor=' + encodeURIComponent(choiceNext) : ''}`,
        annotationCandidatesSchema,
      );
      if (!stopped) {
        const selectedChoice = choices.find((choice) => choice.id === noteId);
        const updated = more ? [...choices, ...result.items] : result.items;
        if (
          selectedChoice &&
          !updated.some((choice) => choice.id === selectedChoice.id)
        )
          updated.push(selectedChoice);
        choices = Array.from(
          new Map(updated.map((choice) => [choice.id, choice])).values(),
        );
        choiceNext = result.next_cursor;
      }
    } catch {
      choiceError =
        'Note choices could not be loaded. Retry, or save without a note.';
    }
  }
  function reset() {
    open = false;
    quote = '';
    commentary = '';
    noteId = '';
    selected = '';
    editing = null;
    error = '';
    conflict = false;
    uncertain = false;
    frozen = '';
    key = crypto.randomUUID();
  }
  function begin() {
    if (dirty && !window.confirm('Discard your unsaved annotation draft?'))
      return false;
    reset();
    open = true;
    notice = '';
    void tick().then(() =>
      document.getElementById('annotation-quote')?.focus(),
    );
    return true;
  }
  function useSelection() {
    const result = reader && selectedQuote(reader, text, startChar);
    if (!result || Array.from(result.quote).length > 4000) {
      error =
        'Select up to 4,000 characters inside this passage, or enter an exact quote below.';
      open = true;
      return;
    }
    if (!begin()) return;
    quote = result.quote;
    selected = String(result.start);
  }
  function edit(item: Annotation) {
    if (dirty && !window.confirm('Discard your unsaved annotation draft?'))
      return;
    reset();
    editing = item;
    quote = item.exact_quote;
    commentary = item.commentary;
    noteId = item.note_id ?? '';
    open = true;
    notice = '';
  }
  async function reloadSaved() {
    if (!editing) return;
    try {
      const result = await api(
        `/workspaces/${workspace}/annotations/${editing.id}`,
        annotationSchema,
      );
      edit(result);
    } catch {
      error =
        'This annotation could not be refreshed. It may have been removed.';
    }
  }
  async function save() {
    if (
      busy ||
      (!editing && (!located || Array.from(quote).length > 4000) && !frozen)
    )
      return;
    busy = true;
    error = '';
    notice = '';
    conflict = false;
    if (!editing && !frozen)
      frozen = JSON.stringify({
        source_id: sourceId,
        generation_id: generationId,
        start_char: located!.start,
        end_char: located!.end,
        exact_quote: quote,
        commentary,
        note_id: noteId || null,
      });
    try {
      await api(
        `/workspaces/${workspace}/annotations${editing ? '/' + editing.id : ''}`,
        annotationSchema,
        {
          method: editing ? 'PUT' : 'POST',
          headers: editing
            ? { 'If-Match': `"${editing.revision_id}"` }
            : { 'Idempotency-Key': key },
          body: editing
            ? JSON.stringify({ commentary, note_id: noteId || null })
            : frozen,
        },
      );
      if (stopped) return;
      reset();
      notice = 'Annotation saved to server.';
      await load();
      await tick();
      addButton?.focus();
    } catch (e) {
      if (stopped) return;
      conflict = e instanceof ApiError && e.status === 412;
      uncertain =
        !editing &&
        (!(e instanceof ApiError) || e.status === 0 || e.status >= 500);
      if (!uncertain) frozen = '';
      error = conflict
        ? 'This annotation changed elsewhere. Your commentary draft is preserved. Load the saved version to compare before editing again.'
        : e instanceof ApiError && (e.status === 404 || e.status === 410)
          ? 'The source, annotation or selected note is unavailable. Refresh before starting a new annotation.'
          : e instanceof ApiError && e.status === 422
            ? 'The quotation no longer matches this exact range. Select its occurrence again.'
            : 'Save was not confirmed. Your draft is kept; retry the same request.';
    } finally {
      busy = false;
    }
  }
  async function remove() {
    if (!removing || busy) return;
    busy = true;
    error = '';
    try {
      await api(
        `/workspaces/${workspace}/annotations/${removing.id}`,
        z.void(),
        {
          method: 'DELETE',
          headers: { 'If-Match': `"${removing.revision_id}"` },
        },
      );
      removing = null;
      notice = 'Annotation removed.';
      await load();
    } catch {
      error =
        'Removal was not confirmed. Refresh annotations before retrying; a changed annotation needs review.';
    } finally {
      busy = false;
    }
  }
</script>

<section class="annotation-panel" aria-label="Source annotations">
  <div class="source-section-heading">
    <h2>Annotations</h2>
    <span class="muted">Your commentary · separate from the source</span>
  </div>
  <div class="annotation-actions">
    <button class="secondary" bind:this={addButton} onclick={begin}
      >Add annotation</button
    ><button
      class="text-button"
      onclick={useSelection}
      disabled={busy || uncertain}>Use selected text</button
    ><button class="text-button" onclick={() => load()} disabled={loading}
      >Refresh annotations</button
    >
  </div>
  {#if notice}<p role="status">{notice}</p>{/if}
  {#if error}<p class="notice" role="alert">{error}</p>{/if}
  {#if open}
    <form
      class="annotation-form"
      aria-label={editing ? 'Edit annotation' : 'New annotation'}
      onsubmit={(event) => {
        event.preventDefault();
        void save();
      }}
    >
      <fieldset disabled={busy || uncertain}>
        <legend
          >{editing
            ? 'Edit your commentary'
            : 'Keep an exact quotation'}</legend
        >
        {#if editing}<blockquote class="annotation-quote">
            {quote}
          </blockquote>{:else}
          <label for="annotation-quote">Exact quote from this passage</label
          ><textarea
            id="annotation-quote"
            maxlength="8000"
            rows="3"
            bind:value={quote}
            oninput={() => (selected = '')}></textarea>
          <p class="muted">
            Select text above and choose “Use selected text”, or enter its exact
            wording. Quotes can contain up to 4,000 characters.
          </p>
          {#if Array.from(quote).length > 4000}<p role="status">
              Choose a quotation of at most 4,000 characters.
            </p>{/if}
          {#if quote && !ranges.length}<p role="status">
              This quote does not match the displayed passage.
            </p>{/if}
          {#if ranges.length > 1}<label for="annotation-occurrence"
              >Quote occurrence</label
            ><select id="annotation-occurrence" bind:value={selected}
              ><option value="">Choose the intended occurrence</option
              >{#each ranges as range}<option value={String(range.start)}
                  >Characters {range.start}–{range.end}</option
                >{/each}</select
            >{/if}
          {#if located}<p class="muted">
              Pinned to characters {located.start}–{located.end} of this source generation.
            </p>{/if}
        {/if}
        <label for="annotation-commentary">Your commentary</label><textarea
          id="annotation-commentary"
          maxlength="5000"
          rows="4"
          bind:value={commentary}></textarea>
        <label for="annotation-note">Attach to a note (optional)</label><select
          id="annotation-note"
          bind:value={noteId}
          ><option value="">Keep in the source only</option
          >{#if editing?.note_id && !choices.some((choice) => choice.id === editing!.note_id)}<option
              value={editing.note_id}
              >{editing.note_title ?? 'Attached note'}</option
            >{/if}{#each choices as choice}<option value={choice.id}
              >{choice.title}</option
            >{/each}</select
        >
      </fieldset>
      {#if choiceError}<p role="alert">{choiceError}</p>{/if}
      <div class="annotation-actions">
        <button type="button" class="text-button" onclick={() => candidates()}
          >Refresh note choices</button
        >{#if choiceNext}<button
            type="button"
            class="text-button"
            onclick={() => candidates(true)}>Load more note choices</button
          >{/if}
      </div>
      <div class="annotation-actions">
        <button
          type="submit"
          class="primary"
          disabled={busy ||
            conflict ||
            (!editing &&
              (!located || Array.from(quote).length > 4000) &&
              !frozen)}
          >{busy
            ? 'Saving…'
            : uncertain
              ? 'Retry annotation save'
              : 'Save annotation'}</button
        ><button
          type="button"
          class="text-button"
          disabled={busy}
          onclick={() => {
            if (
              !dirty ||
              window.confirm('Discard your unsaved annotation draft?')
            )
              reset();
          }}>Discard annotation draft</button
        >{#if conflict}<button
            type="button"
            class="secondary"
            onclick={reloadSaved}>Load saved annotation (discard draft)</button
          >{/if}
      </div>
    </form>
  {/if}
  {#if listError}<p role="alert">{listError}</p>{/if}
  {#if loading}<p role="status">
      Loading annotations…
    </p>{:else if !items.length && !listError}<p class="muted">
      No saved annotations. Keep a quotation and add your interpretation.
    </p>{/if}
  {#each items as item (item.id)}<article
      class="saved-annotation"
      id={'annotation-' + item.id}
    >
      <p class="eyebrow">
        IMPORTED QUOTATION{item.page_number
          ? ' · ORIGINAL PAGE ' + item.page_number
          : ''}
      </p>
      <blockquote class="annotation-quote">{item.exact_quote}</blockquote>
      {#if !item.is_current}<p class="muted">
          Pinned to an earlier source generation.
        </p>{/if}
      <p class="annotation-label">Your commentary</p>
      <p class="annotation-commentary">
        {item.commentary || 'No commentary added.'}
      </p>
      {#if item.note_id}<p>
          Attached to <a href={'/notes/' + item.note_id}>{item.note_title}</a>
        </p>{/if}
      <a class="quiet-link" href={item.reader_url}>Open quoted passage</a>
      <div class="annotation-actions">
        <button class="text-button" onclick={() => edit(item)}
          >Edit annotation</button
        ><button class="text-button" onclick={() => (removing = item)}
          >Remove annotation</button
        >
      </div>
      {#if removing?.id === item.id}<div class="notice" role="alert">
          <p>
            Remove this quotation and commentary? Your note text stays intact.
          </p>
          <button
            class="secondary"
            disabled={busy}
            onclick={() => (removing = null)}>Keep annotation</button
          ><button class="text-button" disabled={busy} onclick={remove}
            >Remove permanently</button
          >
        </div>{/if}
    </article>{/each}
  {#if next}<button
      class="secondary"
      disabled={loading}
      onclick={() => load(true)}>Load more annotations</button
    >{/if}
</section>
