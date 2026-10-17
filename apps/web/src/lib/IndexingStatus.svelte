<script lang="ts">
  import { onMount, onDestroy } from 'svelte';
  import {
    api,
    ApiError,
    indexingStatusSchema,
    indexingRetrySchema,
    type IndexingStatus,
  } from '#lib/api.ts';
  let { workspace }: { workspace: string } = $props();
  let status = $state<IndexingStatus | null>(null);
  let busy = $state(false);
  let error = $state('');
  let message = $state('');
  let needsRefresh = $state(false);
  let open = $state(false);
  let stopped = false;
  const controller = new AbortController();
  async function load(retry = false) {
    if (busy) return;
    busy = true;
    error = '';
    message = '';
    try {
      const path = `/workspaces/${workspace}/indexing`;
      if (retry) {
        const result = await api(path + '/retry', indexingRetrySchema, {
          method: 'POST',
          body: JSON.stringify({
            embedding_profile_id: status?.embedding_profile_id,
          }),
          signal: controller.signal,
        });
        if (stopped) return;
        status = result;
        message = `${result.requeued_chunks} passage${result.requeued_chunks === 1 ? '' : 's'} queued for another attempt. Refresh after the worker runs.`;
      } else {
        const result = await api(path, indexingStatusSchema, {
          signal: controller.signal,
        });
        if (stopped) return;
        status = result;
      }
      needsRefresh = false;
    } catch (e) {
      if (stopped) return;
      needsRefresh = true;
      error =
        e instanceof ApiError && e.code === 'embedding_profile_changed'
          ? 'The meaning model changed. Refresh the status before retrying.'
          : retry
            ? 'The retry could not be confirmed. Refresh the status before trying again.'
            : 'Index status could not be loaded. Search is still available.';
    } finally {
      if (!stopped) busy = false;
    }
  }
  onMount(() => {
    open = window.location.hash === '#meaning-index-status';
    void load();
  });
  onDestroy(() => {
    stopped = true;
    controller.abort();
  });
</script>

<details id="meaning-index-status" class="index-status" bind:open>
  <summary>Meaning index status</summary>
  <div class="index-content" aria-busy={busy}>
    {#if busy}<p role="status">
        {status ? 'Updating index status…' : 'Loading index status…'}
      </p>{/if}
    {#if status}
      {#if status.backend === 'disabled'}
        <p>
          Meaning search is not enabled. Words &amp; phrases search remains
          available.
        </p>
      {:else if status.backend === 'unavailable'}
        <p>
          The configured meaning model is unavailable. Words &amp; phrases
          search remains available.
        </p>
      {:else}
        <p>
          {status.backend === 'test'
            ? 'Test embeddings · no meaning matching'
            : 'Local meaning model configured'}
        </p>
        <p>
          <strong>{status.ready_documents} of {status.documents}</strong>
          sources and notes ready · {status.ready_chunks} of {status.chunks} passages
          indexed.
        </p>
        {#if status.pending_chunks > 0}<p>
            {status.pending_chunks} passages waiting for meaning indexing{status.failed_chunks >
            0
              ? `, including ${status.failed_chunks} that exhausted automatic attempts`
              : ''}. Refresh after the worker runs.
          </p>{/if}
        <button
          class="secondary"
          disabled={busy || needsRefresh || status.retryable_chunks === 0}
          onclick={() => load(true)}>Retry failed indexing</button
        >
        <p class="muted">
          Queues up to 64 failed passages for the current model. Completed work
          stays available.
        </p>
      {/if}
      {#if status.waiting_for_keyword > 0}<p>
          {status.waiting_for_keyword}
          {status.waiting_for_keyword === 1
            ? 'source or note is'
            : 'sources or notes are'} waiting for keyword indexing or extraction.
        </p>{/if}
    {/if}
    {#if error}<p role="alert">{error}</p>{/if}
    {#if message}<p role="status">{message}</p>{/if}
    <button class="text-button" disabled={busy} onclick={() => load()}
      >Refresh index status</button
    >
  </div>
</details>

<style>
  .index-status {
    border-block: 1px solid var(--line, #d7d5cb);
    padding: 1rem 0;
    margin-bottom: 1.5rem;
  }
  summary {
    cursor: pointer;
    font-weight: 600;
  }
  .index-content {
    max-width: 70ch;
    padding: 0.5rem 0;
  }
  p {
    margin: 0.75rem 0;
  }
</style>
