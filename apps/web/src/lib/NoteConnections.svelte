<script lang="ts">
  import { onMount, tick } from 'svelte';
  import { z } from 'zod';
  import { ArrowUpRight, LinkSimple, Plus } from 'phosphor-svelte';
  import {
    api,
    ApiError,
    connectionSchema,
    connectionsPageSchema,
    connectionCandidatesSchema,
    relationCatalogSchema,
    type Connection,
    type RelationDescriptor,
  } from './api.ts';
  let {
    workspace,
    noteId,
    returnQuery,
    onDraftChange,
  }: {
    workspace: string;
    noteId: string;
    returnQuery: string;
    onDraftChange: (dirty: boolean) => void;
  } = $props();
  let section = $state<HTMLElement>();
  let items = $state<Connection[]>([]);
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
  let removing = $state<Connection | null>(null);
  let removedRetry = $state(false);
  let createKey: string | null = null;
  let submittedPayload = '';
  const base = $derived(`/workspaces/${workspace}/links`);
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
  function otherTitle(item: Connection) {
    return item.from_note_id === noteId ? item.to_title : item.from_title;
  }
  function otherId(item: Connection) {
    return item.from_note_id === noteId ? item.to_note_id : item.from_note_id;
  }
  function relationLabel(item: Connection) {
    const descriptor = catalog.find(
      (type) => type.value === item.relation_type,
    );
    return item.from_note_id === noteId
      ? (descriptor?.outgoing ?? item.relation_type)
      : (descriptor?.incoming ?? item.relation_type);
  }
  function merge(previous: Connection[], next: Connection[]) {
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
      const params = new URLSearchParams({ note_id: noteId });
      if (more && cursor) params.set('cursor', cursor);
      const result = await api(
        base + '?' + params.toString(),
        connectionsPageSchema,
      );
      items = more ? merge(items, result.items) : result.items;
      cursor = result.next_cursor;
    } catch (e) {
      if (e instanceof ApiError && (e.status === 401 || e.status === 404)) {
        items = [];
        cursor = null;
      }
      listError =
        'Connections could not be loaded. Your note editor is still available.';
    } finally {
      loading = false;
    }
  }
  async function loadTargets(more = false) {
    if (targetsLoading) return;
    targetsLoading = true;
    targetsError = '';
    try {
      const params = new URLSearchParams({ note_id: noteId });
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
        'Could not load note choices. Your connection draft is still here.';
    } finally {
      targetsLoading = false;
    }
  }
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
      from_note_id: noteId,
      to_note_id: targetId,
      relation_type: relation,
      explanation,
    });
    if (!createKey || payload !== submittedPayload) {
      createKey = crypto.randomUUID();
      submittedPayload = payload;
    }
    try {
      const item = await api(base, connectionSchema, {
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
          'A note is no longer available. Your connection draft is still here. Refresh note choices before retrying.';
      else
        formError =
          'Connection was not confirmed. Your draft is still here. Retry when connected.';
    } finally {
      busy = false;
    }
  }
  async function confirmRemoval(item: Connection) {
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
      status = 'Connection removed. Both notes are unchanged.';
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
  class="note-connections"
  aria-label="Note connections"
>
  <header class="connections-heading">
    <div>
      <span class="eyebrow">FOLLOW THE THREAD</span>
      <h2 tabindex="-1">
        <LinkSimple aria-hidden="true" size={21} />Connections
      </h2>
    </div>
    <span class="connections-origin">Authored connections</span>
  </header>
  <p class="connections-description">
    Give a relationship your own meaning. These links are your interpretation,
    not verified evidence.
  </p>
  <p class="connection-status" role="status">{status}</p>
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
      No connections yet. Start with another note that supports, challenges, or
      develops this idea.
    </p>{:else}<ul class="connection-list">
      {#each items as item (item.id)}<li>
          <div class="connection-copy">
            <span class="connection-direction"
              >{item.from_note_id === noteId ? 'Outgoing' : 'Incoming'} · {relationLabel(
                item,
              )}</span
            ><a
              class="connection-title"
              href={'/notes/' + otherId(item) + returnQuery}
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
        Remove the connection with “{otherTitle(removing)}”? Both notes will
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
  <details class="connection-form">
    <summary
      ><Plus aria-hidden="true" size={16} />Connect another note {#if dirty}<span
          >Unsaved connection draft</span
        >{/if}</summary
    >
    <form onsubmit={save}>
      <fieldset disabled={busy || !targetsLoaded || !catalog.length}>
        <div class="connection-targets">
          <label
            >Filter loaded note titles<input
              type="search"
              bind:value={query}
              placeholder="Find a note by title…"
            /></label
          ><label
            >Note to connect<select bind:value={targetId} required
              ><option value="">Choose a note</option
              >{#each filtered as item}<option value={item.id}
                  >{item.title}</option
                >{/each}</select
            ></label
          >
        </div>
        <div class="connection-choice-hint">
          Showing {filtered.length} of {candidates.length} loaded note choices. The
          current note is excluded.
        </div>
        <label
          >Relation from this note<select bind:value={relation} required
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
        Loading note choices…
      </p>{/if}
    {#if targetsError}<div class="notice error" role="alert">
        {targetsError}<button
          class="text-button"
          disabled={targetsLoading || busy}
          onclick={() => loadTargets()}>Retry note choices</button
        >
      </div>{/if}
    {#if targetsLoaded && !candidates.length && !targetsError}<p
        class="connection-choice-hint"
      >
        Create another note in the library to make your first connection.
      </p>{/if}
    <div class="connection-pagination">
      {#if candidateCursor}<button
          class="text-button"
          disabled={targetsLoading || busy}
          onclick={() => loadTargets(true)}>Load more note choices</button
        >{/if}<button
        class="text-button"
        disabled={targetsLoading || busy}
        onclick={() => loadTargets()}>Refresh note choices</button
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
