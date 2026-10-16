<script lang="ts">
  import { onDestroy, untrack, tick } from 'svelte';
  import {
    api,
    ApiError,
    sourceSchema,
    sourceGenerationsSchema,
    capabilitiesSchema,
    type Source,
  } from '#lib/api.ts';
  let {
    workspace,
    source,
    onAccepted,
    onDraftChange,
  }: {
    workspace: string;
    source: Source;
    onAccepted: () => Promise<boolean>;
    onDraftChange: (dirty: boolean) => void;
  } = $props();
  const base = $derived(`/workspaces/${workspace}/sources/${source.id}`);
  let file = $state<File>();
  let input: HTMLInputElement;
  let busy = $state(false);
  let status = $state('');
  let error = $state('');
  let conflict = $state(false);
  let pending = $state<{ key: string; revision: string; replace: boolean }>();
  let history = $state<
    ReturnType<typeof sourceGenerationsSchema.parse>['items']
  >([]);
  let cursor = $state<string | null>(null);
  let historyBusy = $state(false);
  let historyError = $state('');
  let validating = $state(false);
  let stopped = false;
  $effect(() => {
    onDraftChange(Boolean(file || pending));
  });
  $effect(() => {
    source.active_generation_id;
    untrack(() => {
      void loadHistory();
    });
  });
  async function loadHistory(more = false) {
    if (historyBusy) return;
    historyBusy = true;
    try {
      const result = await api(
        `${base}/generations${more && cursor ? '?cursor=' + encodeURIComponent(cursor) : ''}`,
        sourceGenerationsSchema,
      );
      if (!stopped) {
        history = more ? [...history, ...result.items] : result.items;
        cursor = result.next_cursor;
        historyError = '';
      }
    } catch {
      if (!stopped) historyError = 'Reader history could not be loaded.';
    } finally {
      historyBusy = false;
    }
  }
  async function selectFile() {
    const selected = input.files?.[0];
    file = selected;
    validating = false;
    pending = undefined;
    conflict = false;
    status = '';
    error = '';
    if (!selected) return;
    validating = true;
    try {
      const maxBytes = (
        await api(
          `/workspaces/${workspace}/imports/capabilities`,
          capabilitiesSchema,
        )
      ).max_upload_bytes;
      if (stopped || file !== selected) return;
      if (selected.size > maxBytes)
        error = `Choose a file no larger than ${new Intl.NumberFormat().format(maxBytes)} bytes.`;
      else if (!/\.(txt|md|pdf)$/i.test(selected.name))
        error = 'Choose a UTF-8 .txt/.md or text-based PDF file.';
    } catch {
      if (!stopped && file === selected)
        error =
          'Upload limits could not be checked. Try selecting the file again.';
    } finally {
      if (file === selected) validating = false;
    }
  }
  async function submit(replace: boolean) {
    if (
      busy ||
      validating ||
      conflict ||
      (replace && (!file || (error && !pending)))
    )
      return;
    busy = true;
    error = '';
    status = '';
    pending ??= {
      key: crypto.randomUUID(),
      revision: source.current_revision_id,
      replace,
    };
    const action = pending;
    try {
      const body = action.replace ? new FormData() : undefined;
      if (body && file) body.set('file', file);
      await api(
        `${base}/${action.replace ? 'revisions' : 'reprocess'}`,
        sourceSchema,
        {
          method: 'POST',
          body,
          headers: {
            'Idempotency-Key': action.key,
            'If-Match': `"${action.revision}"`,
          },
        },
      );
      if (stopped) return;
      file = undefined;
      input.value = '';
      pending = undefined;
      status =
        'Update accepted. Previous reader versions and quotations are preserved.';
      await onAccepted();
      await loadHistory();
    } catch (e) {
      if (stopped) return;
      conflict = e instanceof ApiError && e.status === 412;
      error = conflict
        ? 'This source changed in another tab. Your selected file is kept. Refresh before starting a new update.'
        : e instanceof ApiError && e.code === 'source_processing'
          ? 'Processing is already active. Refresh the source and wait or cancel it.'
          : e instanceof ApiError && e.code === 'import_queue_full'
            ? 'The workspace processing queue is full. Retry after another job finishes.'
            : e instanceof ApiError && e.code === 'source_storage_limit'
              ? 'Original storage is full. Retained revisions count toward the workspace limit.'
              : e instanceof ApiError && [413, 415, 422].includes(e.status)
                ? 'This file was not accepted. Choose a supported file within the upload limits.'
                : 'The update was not confirmed. Retry the same request when connected; your selected file is kept.';
    } finally {
      busy = false;
      if (!stopped && !pending) {
        await tick();
        input?.focus();
      }
    }
  }
  async function refreshConflict() {
    busy = true;
    try {
      if (!(await onAccepted())) {
        error =
          'The current source could not be refreshed. Your file is kept; retry the refresh when connected.';
        return;
      }
      pending = undefined;
      conflict = false;
      error = '';
      status =
        'Source refreshed. Review the current source before accepting your replacement.';
      await tick();
      input?.focus();
    } finally {
      busy = false;
    }
  }
  async function discard() {
    validating = false;
    file = undefined;
    input.value = '';
    pending = undefined;
    error = '';
    conflict = false;
    status = '';
    await tick();
    input?.focus();
  }
  onDestroy(() => {
    stopped = true;
    onDraftChange(false);
  });
</script>

<svelte:window
  onbeforeunload={(event) => {
    if (file || pending) {
      event.preventDefault();
      event.returnValue = '';
    }
  }}
/>

<section
  class="source-updates source-provenance"
  aria-labelledby="source-update-heading"
>
  <h2 id="source-update-heading">Source versions</h2>
  <p class="muted">
    Replace the original or extract it again. Previous reader versions, saved
    quotations, organization and connections are kept. Retained originals count
    toward storage.
  </p>
  <form
    onsubmit={(event) => {
      event.preventDefault();
      void submit(true);
    }}
  >
    <label for="replacement-file">Replacement file</label>
    <input
      id="replacement-file"
      bind:this={input}
      type="file"
      accept=".txt,.md,.pdf"
      disabled={busy || Boolean(pending)}
      onchange={selectFile}
    />
    <div class="source-actions">
      <button
        class="primary"
        type="submit"
        disabled={busy ||
          validating ||
          !file ||
          conflict ||
          Boolean(error && !pending)}>Accept replacement</button
      >
      <button
        class="secondary"
        type="button"
        disabled={busy || source.processing || Boolean(file || pending)}
        onclick={() => submit(false)}>Reprocess original</button
      >
      {#if pending && !conflict && error}<button
          class="secondary"
          type="button"
          disabled={busy}
          onclick={() => submit(pending!.replace)}>Retry update</button
        >{/if}
      {#if conflict}<button
          class="secondary"
          type="button"
          disabled={busy}
          onclick={refreshConflict}>Refresh before update</button
        >{/if}
      {#if file || pending}<button
          class="text-button"
          type="button"
          disabled={busy}
          onclick={discard}>Discard update draft</button
        >{/if}
    </div>
  </form>
  {#if validating}<p role="status">Checking file limits…</p>{/if}
  {#if busy}<p role="status">Submitting update…</p>{:else if status}<p
      role="status"
    >
      {status}
    </p>{/if}
  {#if error}<p role="alert">{error}</p>{/if}
  <details>
    <summary>Published reader history</summary>
    <button
      class="text-button"
      disabled={historyBusy}
      onclick={() => loadHistory()}>Refresh reader history</button
    >
    {#if historyBusy}<p role="status">Loading reader history…</p>{/if}
    {#if !historyBusy && !history.length && !historyError}<p>
        No reader versions have been published yet.
      </p>{/if}
    <ul class="source-history">
      {#each history as generation (generation.id)}
        <li>
          <a
            class="quiet-link"
            href={`/sources/${source.id}?generation_id=${encodeURIComponent(generation.id)}`}
            >{generation.filename} · {new Date(
              generation.published_at,
            ).toLocaleString()}{generation.id === source.active_generation_id
              ? ' · Current reader'
              : ''}</a
          >
          <a
            class="quiet-link"
            href={`/api/v1${base}/download?revision_id=${encodeURIComponent(generation.revision_id)}`}
            download
            data-sveltekit-reload>Download this original ↗</a
          >
        </li>
      {/each}
    </ul>
    {#if historyError}<p role="alert">
        {historyError}
        <button class="text-button" onclick={() => loadHistory()}
          >Retry reader history</button
        >
      </p>{/if}
    {#if cursor}<button
        class="secondary"
        disabled={historyBusy}
        onclick={() => loadHistory(true)}>Load more reader versions</button
      >{/if}
  </details>
</section>
