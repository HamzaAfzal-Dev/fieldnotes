<script lang="ts">
  import { onMount, onDestroy } from 'svelte';
  import { api, annotationPageSchema } from '#lib/api.ts';
  import type { z } from 'zod';
  let { workspace, noteId }: { workspace: string; noteId: string } = $props();
  let items = $state<z.infer<typeof annotationPageSchema>['items']>([]);
  let next = $state<string | null>(null),
    loading = $state(true),
    error = $state('');
  let stopped = false;
  async function load(more = false) {
    loading = true;
    error = '';
    try {
      const result = await api(
        `/workspaces/${workspace}/annotations?note_id=${noteId}${more && next ? '&cursor=' + encodeURIComponent(next) : ''}`,
        annotationPageSchema,
      );
      if (!stopped) {
        items = more ? [...items, ...result.items] : result.items;
        next = result.next_cursor;
      }
    } catch {
      if (!stopped) {
        items = [];
        error =
          'Saved evidence could not be loaded. Your note editor remains available.';
      }
    } finally {
      loading = false;
    }
  }
  onMount(() => {
    void load();
  });
  onDestroy(() => (stopped = true));
</script>

<section class="note-evidence" aria-label="Attached source evidence">
  <div class="source-section-heading">
    <h2>Source evidence</h2>
    <button class="text-button" disabled={loading} onclick={() => load()}
      >Refresh evidence</button
    >
  </div>
  <p class="muted">
    Imported quotations and your annotation commentary are separate from this
    note’s authored text.
  </p>
  {#if loading}<p role="status">Loading saved evidence…</p>{/if}{#if error}<p
      role="alert"
    >
      {error}
    </p>{/if}
  {#if !loading && !error && !items.length}<p class="muted">
      No evidence attached. Open a source, save an annotation and choose this
      note.
    </p>{/if}
  {#each items as item (item.id)}<article class="saved-annotation">
      {#if item.state === 'source_deleted'}<p>
          Source unavailable. Its quotation and annotation commentary were
          removed.
        </p>{:else}
        <p class="annotation-label">
          Imported quotation · {item.source_title}{item.page_number
            ? ' · original page ' + item.page_number
            : ''}
        </p>
        <blockquote class="annotation-quote">{item.exact_quote}</blockquote>
        <p class="annotation-label">Your annotation commentary</p>
        <p class="annotation-commentary">
          {item.commentary || 'No commentary added.'}
        </p>
        <a class="quiet-link" href={item.reader_url}>Open quoted passage</a>
      {/if}
    </article>{/each}
  {#if next}<button
      class="secondary"
      disabled={loading}
      onclick={() => load(true)}>Load more evidence</button
    >{/if}
</section>
