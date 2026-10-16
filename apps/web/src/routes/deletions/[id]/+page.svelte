<script lang="ts">
  import { getContext, onMount, onDestroy } from 'svelte';
  import { page } from '$app/state';
  import { api, deletionSchema } from '#lib/api.ts';
  import { SESSION, type Session } from '#lib/session.ts';
  const session = getContext<Session>(SESSION);
  const workspace = $derived($session.workspaces[0]?.id);
  let status = $state<'pending' | 'complete' | null>(null);
  let error = $state('');
  let source = $state(false);
  let timer: ReturnType<typeof setTimeout>;
  let stopped = false;
  async function check() {
    clearTimeout(timer);
    error = '';
    try {
      const result = await api(
        `/workspaces/${workspace}/deletions/${page.params.id}`,
        deletionSchema,
      );
      if (stopped) return;
      status = result.status;
      source = result.target_type === 'source';
      if (status === 'pending')
        timer = setTimeout(() => {
          void check();
        }, 3000);
    } catch {
      if (!stopped)
        error = 'Deletion status is unavailable. Try again when connected.';
    }
  }
  onMount(() => {
    void check();
  });
  onDestroy(() => {
    stopped = true;
    clearTimeout(timer);
  });
</script>

<svelte:head><title>Deletion · Fieldnotes</title></svelte:head>
<section class="empty-state">
  <span class="eyebrow">{source ? 'SOURCE DELETION' : 'NOTE DELETION'}</span>
  <h1>
    {status
      ? source
        ? 'Source deleted.'
        : 'Note deleted.'
      : error
        ? 'Deletion status unavailable.'
        : 'Checking deletion…'}
  </h1>
  <div role="status" aria-live="polite">
    {#if source && status === 'complete'}<p>
        The stored original and reader text have been cleaned up. A record
        without source content remains to prevent old requests from restoring
        it.
      </p>
    {:else if source && status === 'pending'}<p>
        The source is hidden from the source list and reader. Cleanup of its
        original and reader text is pending. You can leave this page; the worker
        will continue.
      </p>
    {:else if status === 'complete'}<p>
        Stored note content and revision history have been cleaned up.
        Connections were removed. A record without the note text remains to
        prevent old requests from restoring it.
      </p>
    {:else if status === 'pending'}<p>
        The note is hidden from the library, connections, and backlinks. Stored
        content cleanup is pending. You can leave this page; the worker will
        continue.
      </p>{/if}
  </div>
  {#if error}<p role="alert">{error}</p>
    <button class="secondary" onclick={check}>Retry status check</button>{/if}
  <a href={source ? '/sources' : '/library'} class="quiet-link"
    >{source ? 'Back to sources' : 'Back to library'}</a
  >
</section>
