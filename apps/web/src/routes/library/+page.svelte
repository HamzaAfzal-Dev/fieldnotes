<script lang="ts">
  import { getContext, onMount, untrack } from 'svelte';
  import { page } from '$app/state';
  import { goto } from '$app/navigation';
  import {
    Plus,
    ArrowUpRight,
    MagnifyingGlass,
    NotePencil,
    ArrowRight,
    Rows,
    SortAscending,
    X,
  } from 'phosphor-svelte';
  import {
    api,
    ApiError,
    noteSchema,
    notesPageSchema,
    type Note,
    loadLabels,
    type Label,
  } from '#lib/api.ts';
  import { SESSION, type Session } from '#lib/session.ts';
  const session = getContext<Session>(SESSION);
  const workspace = $derived($session.workspaces[0]?.id);
  let notes = $state<Note[]>([]);
  let loading = $state(true);
  let error = $state('');
  let creating = $state(false);
  let query = $state('');
  let sort = $state('recent');
  let cursor = $state<string | null>(null);
  let createKey: string | null = null;
  let collections = $state<Label[]>([]);
  let tags = $state<Label[]>([]);
  let organizationError = $state('');
  let requestSequence = 0;
  const selectedCollection = $derived(
    page.url.searchParams.get('collection') ?? '',
  );
  const selectedTag = $derived(page.url.searchParams.get('tag') ?? '');
  async function loadOrganization() {
    organizationError = '';
    try {
      [collections, tags] = await Promise.all([
        loadLabels(workspace, 'collections'),
        loadLabels(workspace, 'tags'),
      ]);
    } catch {
      organizationError = 'Collection and tag filters could not be loaded.';
    }
  }
  function filterHref(collection: string, tag: string) {
    const params = new URLSearchParams();
    if (collection) params.set('collection', collection);
    if (tag) params.set('tag', tag);
    return '/library' + (params.size ? '?' + params.toString() : '');
  }
  const filtered = $derived(
    notes
      .filter((n) =>
        n.title.toLocaleLowerCase().includes(query.toLocaleLowerCase()),
      )
      .sort((a, b) =>
        sort === 'title'
          ? a.title.localeCompare(b.title)
          : b.updated_at.localeCompare(a.updated_at),
      ),
  );
  async function load(more = false) {
    const sequence = ++requestSequence;
    loading = true;
    error = '';
    const params = new URLSearchParams();
    if (selectedCollection) params.set('collection_id', selectedCollection);
    if (selectedTag) params.set('tag_id', selectedTag);
    if (more && cursor) params.set('cursor', cursor);
    if (!more) {
      notes = [];
      cursor = null;
    }
    try {
      const result = await api(
        `/workspaces/${workspace}/notes${params.size ? '?' + params.toString() : ''}`,
        notesPageSchema,
      );
      if (sequence !== requestSequence) return;
      notes = more ? [...notes, ...result.items] : result.items;
      cursor = result.next_cursor;
    } catch (failure) {
      if (sequence !== requestSequence) return;
      error =
        failure instanceof ApiError &&
        failure.status === 404 &&
        (selectedCollection || selectedTag)
          ? 'This collection or tag is unavailable. Clear organization filters to return to your notes.'
          : 'Your notes could not be loaded. They are still stored on the server.';
    } finally {
      if (sequence === requestSequence) loading = false;
    }
  }
  $effect(() => {
    void selectedCollection;
    void selectedTag;
    untrack(() => {
      void load();
    });
  });
  onMount(() => {
    void loadOrganization();
  });
  async function create() {
    creating = true;
    error = '';
    createKey ??= crypto.randomUUID();
    try {
      const note = await api(`/workspaces/${workspace}/notes`, noteSchema, {
        method: 'POST',
        headers: { 'Idempotency-Key': createKey },
        body: JSON.stringify({ title: 'Untitled note', markdown_body: '' }),
      });
      createKey = null;
      await goto('/notes/' + note.id);
    } catch {
      error =
        'Could not create your note. Try again when the connection returns.';
    } finally {
      creating = false;
    }
  }
  function date(value: string) {
    return new Date(value).toLocaleDateString(undefined, {
      month: 'short',
      day: 'numeric',
    });
  }
</script>

<svelte:head><title>Your library · Fieldnotes</title></svelte:head>
<div class="library-page">
  <section class="page-heading">
    <div>
      <span class="eyebrow">COLLECT. CONSIDER. CONNECT.</span>
      <h1>Your library<span class="heading-dot">.</span></h1>
      <p>A home for what you’re thinking about.</p>
    </div>
    <button class="primary" onclick={create} disabled={creating}
      ><Plus aria-hidden="true" size={18} />{creating
        ? 'Creating…'
        : 'New note'}</button
    >
  </section>
  <section class="library-intro" aria-label="Workspace introduction">
    <div>
      <span class="intro-number">01 / A WORK IN PROGRESS</span>
      <h2>
        Reading is the beginning.<br />{' '}<em
          >Understanding takes a little space.</em
        >
      </h2>
      <p>
        Gather your thoughts. Follow a question. Leave a thread<br
          class="desktop-break"
        /> for your future self to pick up.
      </p>
    </div>
    <div class="paper-art" aria-hidden="true">
      <div class="paper paper-back"></div>
      <div class="paper paper-front">
        <span>FIELD NOTES</span>
        <div class="ink-title">Ideas worth<br /><em>returning to.</em></div>
        <div class="paper-line"></div>
        <div class="paper-line short"></div>
        <div class="paper-line"></div>
        <div class="paper-bottom">KEEP A QUESTION OPEN <span>↗</span></div>
      </div>
      <span class="art-caption">A thought, taking shape.</span>
    </div>
  </section>
  <section class="organization-filters" aria-label="Filter by organization">
    <label
      >Collection<select
        value={selectedCollection}
        onchange={(event) =>
          goto(filterHref(event.currentTarget.value, selectedTag))}
        ><option value="">All collections</option
        >{#each collections as item}<option value={item.id}>{item.name}</option
          >{/each}</select
      ></label
    >
    <label
      >Tag<select
        value={selectedTag}
        onchange={(event) =>
          goto(filterHref(selectedCollection, event.currentTarget.value))}
        ><option value="">All tags</option>{#each tags as item}<option
            value={item.id}>{item.name}</option
          >{/each}</select
      ></label
    >
    {#if selectedCollection || selectedTag}<a
        class="text-button"
        href="/library">Clear organization filters</a
      >{/if}
    <a class="quiet-link manage-organization-link" href="/organization"
      >Manage collections & tags <ArrowUpRight
        aria-hidden="true"
        size={15}
      /></a
    >
  </section>
  {#if organizationError}<div class="notice error" role="alert">
      {organizationError}<button class="text-button" onclick={loadOrganization}
        >Retry filters</button
      >
    </div>{/if}
  <div class="library-body">
    <section class="note-list" aria-label="Notes">
      <div class="list-heading">
        <div class="list-tab">
          All notes <span>{notes.length}{cursor ? '+' : ''}</span>
        </div>
        <span class="authored-label">PERSONALLY AUTHORED</span>
      </div>
      <div class="list-controls">
        <label class="filter-input"
          ><MagnifyingGlass aria-hidden="true" size={18} /><span class="sr-only"
            >Filter loaded notes by title</span
          ><input
            type="search"
            bind:value={query}
            placeholder="Find a note by title…"
          />{#if query}<button
              class="icon-button"
              aria-label="Clear filter"
              onclick={() => (query = '')}
              ><X aria-hidden="true" size={15} /></button
            >{/if}</label
        ><label class="sort-control"
          ><SortAscending aria-hidden="true" size={17} /><span class="sr-only"
            >Sort notes</span
          ><select bind:value={sort}
            ><option value="recent">Last edited</option><option value="title"
              >Title A–Z</option
            ></select
          ></label
        >
      </div>
      {#if error}<div class="notice error" role="alert">
          {error}<button class="text-button" onclick={() => load()}
            >Retry</button
          >
        </div>{/if}
      {#if loading && notes.length === 0}<div
          class="loading-lines"
          role="status"
        >
          Loading your notes…
          <div></div>
          <div></div>
          <div></div>
        </div>{:else if notes.length === 0 && !error}<div class="empty-state">
          <NotePencil aria-hidden="true" size={32} weight="light" />
          <h2>
            {selectedCollection || selectedTag
              ? 'No notes in this selection.'
              : 'Start with a thought.'}
          </h2>
          <p>A question, a rough idea, something you don’t want to forget.</p>
          <button class="text-button" onclick={create}
            >Write your first note <ArrowRight
              aria-hidden="true"
              size={16}
            /></button
          >
        </div>{:else if filtered.length === 0}<div class="empty-state">
          <h2>No titles match “{query}”.</h2>
          <button class="text-button" onclick={() => (query = '')}
            >Clear filter</button
          >
        </div>{:else}<div class="note-rows">
          {#each filtered as note}<a
              class="note-row"
              href={'/notes/' +
                note.id +
                (selectedCollection || selectedTag
                  ? '?' +
                    new URLSearchParams({
                      collection: selectedCollection,
                      tag: selectedTag,
                    }).toString()
                  : '')}
              ><div class="note-icon">
                <NotePencil aria-hidden="true" size={22} weight="light" />
              </div>
              <div class="note-row-copy">
                <h3>{note.title}</h3>
                <p>
                  {note.markdown_body
                    .replace(/[#*_>`\n-]/g, ' ')
                    .trim()
                    .slice(0, 112) || 'An open page. Make it yours.'}
                </p>
                <div class="note-meta">
                  <span>Note</span><span class="meta-separator">·</span><span
                    >Revision {note.revision_number}</span
                  >
                  {#each note.collection_ids.slice(0, 2) as id}<span
                      class="organization-chip"
                      >{collections.find((item) => item.id === id)?.name ??
                        'Collection'}</span
                    >{/each}
                  {#each note.tag_ids.slice(0, 2) as id}<span
                      class="organization-chip"
                      >#{tags.find((item) => item.id === id)?.name ??
                        'Tag'}</span
                    >{/each}
                  {#if note.collection_ids.length > 2 || note.tag_ids.length > 2}<span
                      >{Math.max(0, note.collection_ids.length - 2) +
                        Math.max(0, note.tag_ids.length - 2)} more labels</span
                    >{/if}
                </div>
              </div>
              <time datetime={note.updated_at}>{date(note.updated_at)}</time
              ><ArrowUpRight
                aria-hidden="true"
                size={17}
                class="row-arrow"
              /></a
            >{/each}
        </div>{/if}
      {#if cursor}<button
          class="text-button load-more"
          disabled={loading}
          onclick={() => load(true)}
          >{loading ? 'Loading…' : 'Load more notes'}</button
        >{/if}
      <div class="list-footer">
        <Rows aria-hidden="true" size={14} /><span
          >Showing {filtered.length} of {notes.length} loaded notes</span
        ><span class="footer-end">A little more understood.</span>
      </div>
    </section>
    <aside class="desk-aside">
      <div class="desk-label">
        <span class="tiny-square"></span>ON YOUR DESK
      </div>
      <h3>Make room for<br />your own words.</h3>
      <p>A note doesn’t have to be finished to be worth keeping.</p>
      <button class="text-button" onclick={create} disabled={creating}
        >Open a blank page <ArrowUpRight aria-hidden="true" size={16} /></button
      >
      <div class="aside-divider"></div>
      <span class="eyebrow">A PRIVATE FOUNDATION</span>
      <p class="aside-small">
        Notes stay in your workspace. Follow source evidence as you write.
        Online AI runs only after your consent; review its data use in Settings.
      </p>
      <a class="quiet-link" href="/settings"
        >About your data <ArrowUpRight aria-hidden="true" size={14} /></a
      >
    </aside>
  </div>
  <footer class="page-footer">
    <span>YOUR IDEAS, IN GOOD COMPANY.</span><span
      >Made for the work of understanding.</span
    >
  </footer>
</div>
