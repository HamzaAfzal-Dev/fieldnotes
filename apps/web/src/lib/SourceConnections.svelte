<script lang="ts">
  import { onMount, onDestroy, tick, untrack } from 'svelte';
  import { z } from 'zod';
  import { ArrowUpRight, LinkSimple, Plus } from 'phosphor-svelte';
  import {
    api,
    ApiError,
    sourceLinkSchema,
    sourceLinksPageSchema,
    connectionCandidatesSchema,
    relationCatalogSchema,
    type SourceLink,
    type RelationDescriptor,
  } from './api.ts';
  let {
    workspace,
    contentId,
    contentKind,
    returnQuery = '',
    onDraftChange,
  }: {
    workspace: string;
    contentId: string;
    contentKind: 'source' | 'note';
    returnQuery?: string;
    onDraftChange: (dirty: boolean) => void;
  } = $props();
  let targetKind = $state<'source' | 'note'>(
    untrack(() => (contentKind === 'note' ? 'source' : 'note')),
  );
  let section = $state<HTMLElement>();
  let items = $state<SourceLink[]>([]);
  let cursor = $state<string | null>(null);
  let loading = $state(true);
  let listError = $state('');
  let formError = $state('');
  let status = $state('');
  let busy = $state(false);
  let catalog = $state<RelationDescriptor[]>([]);
  let candidates = $state<{ id: string; title: string }[]>([]);
  let candidateCursor = $state<string | null>(null);
  let targetsLoaded = $state(false);
  let targetsLoading = $state(false);
  let targetsError = $state('');
  let query = $state('');
  let targetId = $state('');
  let relation = $state('');
  let defaultRelation = $state('');
  let explanation = $state('');
  let removing = $state<SourceLink | null>(null);
  let removedRetry = $state(false);
  let createKey: string | null = null;
  let submittedPayload = '';
  const base = $derived(`/workspaces/${workspace}/source-links`);
  const dirty = $derived(
    !!targetId ||
      !!explanation ||
      (!!defaultRelation && relation !== defaultRelation),
  );
  const filtered = $derived(
    candidates
      .filter(
        (item) =>
          item.id === targetId ||
          item.title.toLocaleLowerCase().includes(query.toLocaleLowerCase()),
      )
      .sort((a, b) => a.title.localeCompare(b.title)),
  );
  $effect(() => {
    onDraftChange(dirty || busy);
  });
  function otherTitle(item: SourceLink) {
    return item.from_kind === contentKind && item.from_id === contentId
      ? item.to_title
      : item.from_title;
  }
  function otherId(item: SourceLink) {
    return item.from_kind === contentKind && item.from_id === contentId
      ? item.to_id
      : item.from_id;
  }
  function relationLabel(item: SourceLink) {
    const descriptor = catalog.find(
      (type) => type.value === item.relation_type,
    );
    return item.from_kind === contentKind && item.from_id === contentId
      ? (descriptor?.outgoing ?? item.relation_type)
      : (descriptor?.incoming ?? item.relation_type);
  }
  function merge(previous: SourceLink[], next: SourceLink[]) {
    return [
      ...new Map(
        [...previous, ...next].map((item) => [item.id, item]),
      ).values(),
    ];
  }
  async function load(more = false) {
    loading = true;
    listError = '';
    try {
      const params = new URLSearchParams({ kind: contentKind, id: contentId });
      if (more && cursor) params.set('cursor', cursor);
      const result = await api(
        base + '?' + params.toString(),
        sourceLinksPageSchema,
      );
      items = more ? merge(items, result.items) : result.items;
      cursor = result.next_cursor;
    } catch (e) {
      if (e instanceof ApiError && (e.status === 401 || e.status === 404)) {
        items = [];
        cursor = null;
      }
      listError =
        'Connections could not be loaded. Your reader or editor is still available.';
    } finally {
      loading = false;
    }
  }
  async function loadTargets(more = false) {
    if (targetsLoading) return;
    targetsLoading = true;
    targetsError = '';
    try {
      const params = new URLSearchParams({ kind: contentKind, id: contentId });
      params.set('target_kind', targetKind);
      if (more && candidateCursor) params.set('cursor', candidateCursor);
      const [types, targets] = await Promise.all([
        api(base + '/relations', relationCatalogSchema),
        api(
          base + '/candidates?' + params.toString(),
          connectionCandidatesSchema,
        ),
      ]);
      catalog = types.items;
      if (!defaultRelation) {
        defaultRelation = types.items[0]?.value ?? '';
        relation = defaultRelation;
      }
      const selected = candidates.find((item) => item.id === targetId);
      const nextCandidates = more
        ? [...candidates, ...targets.items]
        : targets.items;
      // Refreshing page one must not silently discard a selection loaded on a later page.
      if (selected && !nextCandidates.some((item) => item.id === selected.id))
        nextCandidates.push(selected);
      candidates = [
        ...new Map(nextCandidates.map((item) => [item.id, item])).values(),
      ];
      candidateCursor = targets.next_cursor;
      targetsLoaded = true;
    } catch {
      targetsError =
        'Could not load item choices. Your connection draft is still here.';
    } finally {
      targetsLoading = false;
    }
  }
  onDestroy(() => onDraftChange(false));
  onMount(() => {
    void load();
    void loadTargets();
  });
  async function focusSummary() {
    await tick();
    section?.querySelector<HTMLElement>('summary')?.focus();
  }
  async function save(event: SubmitEvent) {
    event.preventDefault();
    if (busy || removedRetry) return;
    busy = true;
    formError = '';
    status = '';
    const payload = JSON.stringify({
      from_kind: contentKind,
      from_id: contentId,
      to_kind: targetKind,
      to_id: targetId,
      relation_type: relation,
      explanation,
    });
    if (!createKey || payload !== submittedPayload) {
      createKey = crypto.randomUUID();
      submittedPayload = payload;
    }
    try {
      const item = await api(base, sourceLinkSchema, {
        method: 'POST',
        headers: { 'Idempotency-Key': createKey },
        body: payload,
      });
      items = merge(items, [item]);
      targetId = '';
      explanation = '';
      relation = defaultRelation;
      query = '';
      createKey = null;
      submittedPayload = '';
      status = 'Connection saved.';
      await focusSummary();
    } catch (e) {
      if (e instanceof ApiError && e.code === 'connection_exists')
        formError =
          'This relation already exists with a different explanation. Review the saved connection; your draft is still here.';
      else if (e instanceof ApiError && e.status === 410) {
        removedRetry = true;
        formError =
          'That connection was removed after the earlier save. Your draft is still here. Start a new connection to add it again explicitly.';
      } else if (e instanceof ApiError && e.status === 404)
        formError =
          'An item is no longer available. Your connection draft is still here. Refresh item choices before retrying.';
      else
        formError =
          'Connection was not confirmed. Your draft is still here. Retry when connected.';
    } finally {
      busy = false;
    }
  }
  async function confirmRemoval(item: SourceLink) {
    removing = item;
    await tick();
    section
      ?.querySelector<HTMLButtonElement>('.connection-removal button')
      ?.focus();
  }
  async function cancelRemoval() {
    const id = removing?.id;
    removing = null;
    await tick();
    section
      ?.querySelector<HTMLButtonElement>(`[data-remove-connection="${id}"]`)
      ?.focus();
  }
  async function remove() {
    if (!removing || busy) return;
    busy = true;
    listError = '';
    status = '';
    try {
      await api(base + '/' + removing.id, z.undefined(), { method: 'DELETE' });
      items = items.filter((item) => item.id !== removing?.id);
      removing = null;
      status = 'Connection removed. Both items are unchanged.';
      await tick();
      section?.querySelector<HTMLElement>('h2')?.focus();
    } catch {
      listError =
        'Removal was not confirmed. Refresh connections to check their current state before retrying.';
    } finally {
      busy = false;
    }
  }
  function resetDraft() {
    targetId = '';
    explanation = '';
    relation = defaultRelation;
    query = '';
    formError = '';
    removedRetry = false;
    createKey = null;
    submittedPayload = '';
    void focusSummary();
  }
</script>

<section
  bind:this={section}
  class="source-connections note-connections"
  aria-label="Source connections"
>
  <header class="connections-heading">
    <div>
      <span class="eyebrow">FOLLOW THE THREAD</span>
      <h2 tabindex="-1">
        <LinkSimple aria-hidden="true" size={21} />Source connections
      </h2>
    </div>
    <span class="connections-origin">Authored connections</span>
  </header>
  <p class="connections-description">
    Give a relationship your own meaning. These links are your interpretation,
    not verified evidence.
  </p>
  {#if status}<p class="connection-status" role="status">{status}</p>{/if}
  {#if listError}<div class="notice error" role="alert">
      {listError}<button
        class="text-button"
        disabled={busy || loading}
        onclick={() => load()}>Refresh connections</button
      >
    </div>{/if}
  {#if loading && !items.length}<p class="connections-empty" role="status">
      Loading connections…
    </p>{:else if !items.length && !listError}<p class="connections-empty">
      No source connections yet. Start with a source or note that supports,
      challenges, or develops this idea.
    </p>{:else}<ul class="connection-list">
      {#each items as item (item.id)}<li>
          <div class="connection-copy">
            <span class="connection-direction"
              >{item.from_kind === contentKind && item.from_id === contentId
                ? 'Outgoing'
                : 'Incoming'} · {relationLabel(item)}</span
            ><a
              class="connection-title"
              href={((item.from_kind === contentKind &&
              item.from_id === contentId
                ? item.to_kind
                : item.from_kind) === 'source'
                ? '/sources/'
                : '/notes/') +
                otherId(item) +
                returnQuery}
              >{otherTitle(item)}<ArrowUpRight
                aria-hidden="true"
                size={16}
              /></a
            >{#if item.explanation}<p class="connection-explanation">
                {item.explanation}
              </p>{/if}
          </div>
          <button
            class="text-button"
            data-remove-connection={item.id}
            aria-label={'Remove connection with ' + otherTitle(item)}
            disabled={busy}
            onclick={() => confirmRemoval(item)}>Remove</button
          >
        </li>{/each}
    </ul>{/if}
  {#if cursor}<button
      class="text-button"
      disabled={loading || busy}
      onclick={() => load(true)}>Load more connections</button
    >{/if}
  {#if removing}<div
      class="connection-removal removal-confirm"
      role="group"
      aria-label="Remove connection"
    >
      <p>
        Remove the connection with “{otherTitle(removing)}”? Both items will
        stay in your library.
      </p>
      <div class="notice-actions">
        <button class="secondary" disabled={busy} onclick={remove}
          >Confirm removal</button
        ><button class="text-button" disabled={busy} onclick={cancelRemoval}
          >Keep connection</button
        >
      </div>
    </div>{/if}
  <details class="source-link-form">
    <summary
      ><Plus aria-hidden="true" size={16} />Connect a source or note {#if dirty}<span
          >Unsaved connection draft</span
        >{/if}</summary
    >
    <form onsubmit={save}>
      <fieldset
        disabled={busy || targetsLoading || !targetsLoaded || !catalog.length}
      >
        <label
          >Connect to<select
            bind:value={targetKind}
            disabled={contentKind === 'note' || busy || targetsLoading}
            onchange={() => {
              targetId = '';
              candidates = [];
              candidateCursor = null;
              void loadTargets();
            }}
            ><option value="source">Imported sources</option><option
              value="note">Authored notes</option
            ></select
          ></label
        >
        <div class="connection-targets">
          <label
            >Filter loaded item titles<input
              type="search"
              bind:value={query}
              placeholder="Find an item by title…"
            /></label
          ><label
            >Item to connect<select bind:value={targetId} required
              ><option value="">Choose an item</option
              >{#each filtered as item}<option value={item.id}
                  >{item.title}</option
                >{/each}</select
            ></label
          >
        </div>
        <div class="connection-choice-hint">
          Showing {filtered.length} of {candidates.length} loaded item choices. The
          current item is excluded.
        </div>
        <label
          >Relation from this item<select bind:value={relation} required
            >{#each catalog as type}<option value={type.value}
                >{type.label}</option
              >{/each}</select
          ></label
        ><label
          >Your explanation (optional)<textarea
            bind:value={explanation}
            maxlength="2000"
            rows="3"
            placeholder="What connects these ideas? Use your own words."
          ></textarea></label
        >
        <div class="connection-form-actions">
          <button class="secondary" disabled={!targetId || busy || removedRetry}
            >{busy ? 'Saving connection…' : 'Save connection'}</button
          ><button
            class="text-button"
            type="button"
            disabled={busy || !dirty}
            onclick={resetDraft}>Discard connection draft</button
          >
        </div>
      </fieldset>
    </form>
    {#if targetsLoading}<p role="status" class="connection-choice-hint">
        Loading item choices…
      </p>{/if}
    {#if targetsError}<div class="notice error" role="alert">
        {targetsError}<button
          class="text-button"
          disabled={targetsLoading || busy}
          onclick={() => loadTargets()}>Retry item choices</button
        >
      </div>{/if}
    {#if targetsLoaded && !candidates.length && !targetsError}<p
        class="connection-choice-hint"
      >
        Import a source or create a note to make your first connection.
      </p>{/if}
    <div class="connection-pagination">
      {#if candidateCursor}<button
          class="text-button"
          disabled={targetsLoading || busy}
          onclick={() => loadTargets(true)}>Load more item choices</button
        >{/if}<button
        class="text-button"
        disabled={targetsLoading || busy}
        onclick={() => loadTargets()}>Refresh item choices</button
      >
    </div>
    {#if formError}<div class="notice error" role="alert">
        {formError}
        <div class="notice-actions">
          <button
            class="text-button"
            type="button"
            disabled={busy || loading}
            onclick={() => load()}>Refresh connections</button
          >{#if removedRetry}<button
              class="text-button"
              type="button"
              onclick={() => {
                removedRetry = false;
                createKey = null;
                formError = '';
              }}>Start new connection</button
            >{/if}
        </div>
      </div>{/if}
  </details>
</section>
