<script lang="ts">
  import { onMount, onDestroy, untrack } from 'svelte';
  import {
    api,
    ApiError,
    loadLabels,
    organizationSchema,
    type Label,
    type Organization,
  } from './api.ts';
  let {
    workspace,
    noteId,
    entityKind = 'note',
    metadataRevision,
    onDraftChange,
  }: {
    workspace: string;
    noteId: string;
    entityKind?: 'note' | 'source';
    metadataRevision: string;
    onDraftChange: (dirty: boolean) => void;
  } = $props();
  let collections = $state<Label[]>([]);
  let tags = $state<Label[]>([]);
  let current = $state<Organization | null>(null);
  let selectedCollections = $state<string[]>([]);
  let selectedTags = $state<string[]>([]);
  let loading = $state(true);
  let saving = $state(false);
  let error = $state('');
  let status = $state('');
  let conflict = $state(false);
  const equal = (a: string[], b: string[]) =>
    JSON.stringify([...a].sort()) === JSON.stringify([...b].sort());
  const dirty = $derived(
    !!current &&
      (!equal(selectedCollections, current.collection_ids) ||
        !equal(selectedTags, current.tag_ids)),
  );
  $effect(() => {
    onDraftChange(dirty || saving);
  });
  async function load() {
    loading = true;
    error = '';
    try {
      const [nextCollections, nextTags, organization] = await Promise.all([
        loadLabels(workspace, 'collections'),
        loadLabels(workspace, 'tags'),
        api(
          `/workspaces/${workspace}/${entityKind === 'source' ? 'sources' : 'notes'}/${noteId}/organization`,
          organizationSchema,
        ),
      ]);
      collections = nextCollections;
      tags = nextTags;
      current = organization;
      selectedCollections = [...organization.collection_ids];
      selectedTags = [...organization.tag_ids];
      conflict = false;
      status = '';
    } catch {
      error =
        'Could not load organization. Reading and editing are still available.';
    } finally {
      loading = false;
    }
  }
  let seenRevision = '';
  $effect(() => {
    const revision = metadataRevision;
    if (revision !== seenRevision) {
      seenRevision = revision;
      untrack(() => {
        if (current && !dirty && !saving) void load();
      });
    }
  });
  onDestroy(() => onDraftChange(false));
  onMount(() => {
    void load();
  });
  async function save(event: SubmitEvent) {
    event.preventDefault();
    if (!current || saving || conflict) return;
    saving = true;
    error = '';
    status = '';
    const collection_ids = [...selectedCollections],
      tag_ids = [...selectedTags];
    try {
      current = await api(
        `/workspaces/${workspace}/${entityKind === 'source' ? 'sources' : 'notes'}/${noteId}/organization`,
        organizationSchema,
        {
          method: 'PUT',
          headers: { 'If-Match': '"' + current.metadata_revision + '"' },
          body: JSON.stringify({ collection_ids, tag_ids }),
        },
      );
      status = 'Organization saved.';
    } catch (e) {
      conflict =
        e instanceof ApiError && (e.status === 412 || e.status === 404);
      error = conflict
        ? 'Organization changed in another tab, or an item was removed. Your selection is still here. Reload to use the server version.'
        : 'Organization was not confirmed. Your selection is still here. Retry when connected.';
    } finally {
      saving = false;
    }
  }
</script>

<details class="note-organization">
  <summary
    >Collections & tags <span
      >{loading
        ? 'Loading…'
        : dirty
          ? 'Unsaved selection'
          : `${current?.collection_ids.length ?? 0} collections · ${current?.tag_ids.length ?? 0} tags`}</span
    ></summary
  >
  {#if loading}<p role="status">Loading organization…</p>{:else}<form
      onsubmit={save}
    >
      <div class="organization-choices">
        <fieldset disabled={saving || !current}>
          <legend>Collections</legend>{#each collections as item}<label
              ><input
                type="checkbox"
                bind:group={selectedCollections}
                value={item.id}
              />{item.name}</label
            >{/each}{#if !collections.length}<p>No collections yet.</p>{/if}
        </fieldset>
        <fieldset disabled={saving || !current}>
          <legend>Tags</legend>{#each tags as item}<label
              ><input
                type="checkbox"
                bind:group={selectedTags}
                value={item.id}
              />{item.name}</label
            >{/each}{#if !tags.length}<p>No tags yet.</p>{/if}
        </fieldset>
      </div>
      <div class="organization-save">
        <button
          class="secondary"
          disabled={!dirty ||
            saving ||
            conflict ||
            selectedTags.length > 50 ||
            selectedCollections.length > 50}
          >{saving ? 'Saving organization…' : 'Save organization'}</button
        ><a class="quiet-link" href="/organization">Manage collections & tags</a
        >
      </div>
      {#if selectedCollections.length > 50 || selectedTags.length > 50}<p
          role="alert"
        >
          Choose up to 50 collections and 50 tags per item.
        </p>{/if}
    </form>{/if}
  {#if error}<div class="notice error" role="alert">
      {error}{#if conflict}<button
          class="text-button"
          type="button"
          onclick={load}>Reload organization (discard selection)</button
        >{:else if !current}<button
          class="text-button"
          type="button"
          onclick={load}>Retry organization</button
        >{/if}
    </div>{/if}
  {#if dirty || status}<p class="organization-status" role="status">
      {dirty ? 'Organization not saved.' : status}
    </p>{/if}
</details>
