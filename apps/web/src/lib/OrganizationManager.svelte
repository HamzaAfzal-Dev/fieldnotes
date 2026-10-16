<script lang="ts">
  import { onMount, tick } from 'svelte';
  import { z } from 'zod';
  import { Plus, FolderSimple, Tag } from 'phosphor-svelte';
  import {
    api,
    ApiError,
    labelSchema,
    loadLabels,
    type Label,
    type OrganizationKind,
  } from './api.ts';
  let { workspace, kind }: { workspace: string; kind: OrganizationKind } =
    $props();
  const singular = $derived(kind === 'collections' ? 'collection' : 'tag');
  let section = $state<HTMLElement>();
  let items = $state<Label[]>([]);
  let loading = $state(true);
  let busy = $state(false);
  let name = $state('');
  let editing = $state<Label | null>(null);
  let editName = $state('');
  let removing = $state<Label | null>(null);
  let error = $state('');
  let status = $state('');
  async function load() {
    loading = true;
    error = '';
    try {
      items = await loadLabels(workspace, kind);
    } catch {
      error = `Could not load ${kind}. Try again when connected.`;
    } finally {
      loading = false;
    }
  }
  async function focusCreate() {
    await tick();
    section?.querySelector<HTMLInputElement>('.label-create input')?.focus();
  }
  async function focusAction(id: string, action: string) {
    await tick();
    section
      ?.querySelector<HTMLButtonElement>(`[data-action="${action}-${id}"]`)
      ?.focus();
  }
  async function startEdit(item: Label) {
    editing = item;
    editName = item.name;
    removing = null;
    status = '';
    await tick();
    section?.querySelector<HTMLInputElement>('.label-rename input')?.focus();
  }
  async function cancelEdit() {
    const id = editing?.id;
    editing = null;
    if (id) await focusAction(id, 'rename');
  }
  async function requestRemoval(item: Label) {
    removing = item;
    editing = null;
    status = '';
    await tick();
    section
      ?.querySelector<HTMLButtonElement>('.removal-confirm button')
      ?.focus();
  }
  async function cancelRemoval() {
    const id = removing?.id;
    removing = null;
    if (id) await focusAction(id, 'remove');
  }
  onMount(() => {
    void load();
  });
  function failure(e: unknown) {
    if (e instanceof ApiError && e.status === 412)
      return 'Another tab changed this item. Your draft is still here. Refresh the list, then review your changes.';
    if (e instanceof ApiError && e.code === 'name_exists')
      return 'That name already exists in this workspace. Choose another name.';
    if (e instanceof ApiError && e.code === 'organization_limit')
      return `This workspace has reached its limit of 200 ${kind}.`;
    if (e instanceof ApiError && e.status === 404)
      return 'This item is no longer available. Refresh the list.';
    return 'The change was not confirmed. Refresh the list to check its current state before retrying.';
  }
  async function create(event: SubmitEvent) {
    event.preventDefault();
    busy = true;
    error = '';
    status = '';
    try {
      const item = await api(`/workspaces/${workspace}/${kind}`, labelSchema, {
        method: 'POST',
        body: JSON.stringify({ name }),
      });
      items = [...items, item].sort((a, b) => a.name.localeCompare(b.name));
      name = '';
      status = `${singular === 'collection' ? 'Collection' : 'Tag'} created.`;
    } catch (e) {
      error = failure(e);
    } finally {
      busy = false;
      await focusCreate();
    }
  }
  async function rename(event: SubmitEvent) {
    event.preventDefault();
    if (!editing) return;
    const editingId = editing.id;
    busy = true;
    error = '';
    status = '';
    try {
      const updated = await api(
        `/workspaces/${workspace}/${kind}/${editing.id}`,
        labelSchema,
        {
          method: 'PATCH',
          headers: { 'If-Match': '"' + editing.revision_id + '"' },
          body: JSON.stringify({ name: editName }),
        },
      );
      items = items
        .map((item) => (item.id === updated.id ? updated : item))
        .sort((a, b) => a.name.localeCompare(b.name));
      editing = null;
      status = 'Name saved.';
    } catch (e) {
      error = failure(e);
    } finally {
      busy = false;
      await tick();
      if (editing)
        section
          ?.querySelector<HTMLInputElement>('.label-rename input')
          ?.focus();
      else await focusAction(editingId, 'rename');
    }
  }
  async function remove() {
    if (!removing) return;
    busy = true;
    error = '';
    status = '';
    try {
      await api(
        `/workspaces/${workspace}/${kind}/${removing.id}`,
        z.undefined(),
        {
          method: 'DELETE',
          headers: { 'If-Match': '"' + removing.revision_id + '"' },
        },
      );
      items = items.filter((item) => item.id !== removing?.id);
      if (editing?.id === removing.id) editing = null;
      removing = null;
      status = `${singular === 'collection' ? 'Collection' : 'Tag'} removed. Your notes and sources are unchanged.`;
    } catch (e) {
      error = failure(e);
    } finally {
      busy = false;
      await tick();
      if (removing)
        section
          ?.querySelector<HTMLButtonElement>('.removal-confirm button')
          ?.focus();
      else await focusCreate();
    }
  }
  async function refresh() {
    await load();
    // Keep the typed draft; require another explicit submit against the current item.
    if (editing)
      editing = items.find((item) => item.id === editing?.id) ?? editing;
    if (removing)
      removing = items.find((item) => item.id === removing?.id) ?? removing;
  }
</script>

<section
  bind:this={section}
  class="organization-manager"
  aria-label={kind === 'collections' ? 'Collections' : 'Tags'}
>
  <header class="organization-section-heading">
    <div class="organization-icon">
      {#if kind === 'collections'}<FolderSimple
          aria-hidden="true"
          size={23}
        />{:else}<Tag aria-hidden="true" size={23} />{/if}
    </div>
    <div>
      <h2>{kind === 'collections' ? 'Collections' : 'Tags'}</h2>
      <p>
        {kind === 'collections'
          ? 'Keep notes and sources together around a question or project.'
          : 'Give ideas a thread you can follow across collections.'}
      </p>
    </div>
  </header>
  <form class="label-create" onsubmit={create}>
    <label for={'new-' + kind}>New {singular}</label>
    <div class="inline-form">
      <input
        id={'new-' + kind}
        bind:value={name}
        required
        maxlength="80"
        pattern=".*\S.*"
        placeholder={kind === 'collections'
          ? 'e.g. Systems & reliability'
          : 'e.g. attention'}
        disabled={busy || loading}
      /><button class="primary" disabled={busy || loading}
        ><Plus aria-hidden="true" size={15} />Create {singular}</button
      >
    </div>
  </form>
  {#if error}<div class="notice error" role="alert">
      {error}<button class="text-button" onclick={refresh} disabled={busy}
        >Refresh list</button
      >
    </div>{/if}
  <p class="organization-status" role="status">{status}</p>
  {#if loading}<p class="organization-empty" role="status">
      Loading {kind}…
    </p>{:else if !items.length && !error}<p class="organization-empty">
      No {kind} yet. Create one above, then assign notes or sources from their reader
      or editor.
    </p>{:else}<ul class="label-list">
      {#each items as item (item.id)}<li>
          {#if editing?.id === item.id}<form
              class="inline-form label-rename"
              onsubmit={rename}
            >
              <input
                aria-label={'New name for ' + item.name}
                bind:value={editName}
                required
                maxlength="80"
                pattern=".*\S.*"
                disabled={busy}
              /><button class="secondary" disabled={busy}>Save name</button
              ><button
                type="button"
                class="text-button"
                onclick={cancelEdit}
                disabled={busy}>Cancel</button
              >
            </form>{:else}<span class="label-name"
              >{kind === 'tags' ? '# ' : ''}{item.name}</span
            >
            <div class="label-actions">
              <button
                class="text-button"
                aria-label={'Rename ' + singular + ' ' + item.name}
                disabled={busy}
                data-action={'rename-' + item.id}
                onclick={() => startEdit(item)}>Rename</button
              ><button
                class="text-button"
                aria-label={'Remove ' + singular + ' ' + item.name}
                disabled={busy}
                data-action={'remove-' + item.id}
                onclick={() => requestRemoval(item)}>Remove</button
              >
            </div>{/if}
        </li>{/each}
    </ul>{/if}
  {#if removing}<div
      class="removal-confirm"
      role="group"
      aria-label={'Remove ' + singular}
    >
      <p>
        Remove “{removing.name}”? Notes and sources will stay available; only
        this {singular}
        and its assignments will be removed.
      </p>
      <div class="notice-actions">
        <button class="secondary" disabled={busy} onclick={remove}
          >Confirm removal</button
        ><button class="text-button" disabled={busy} onclick={cancelRemoval}
          >Keep {singular}</button
        >
      </div>
    </div>{/if}
</section>
