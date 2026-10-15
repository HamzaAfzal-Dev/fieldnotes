<script lang="ts">
  import { getContext, onMount } from 'svelte';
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
  import { api, noteSchema, notesPageSchema, type Note } from '#lib/api.ts';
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
    loading = true;
    error = '';
    try {
      const result = await api(
        `/workspaces/${workspace}/notes${more && cursor ? '?cursor=' + encodeURIComponent(cursor) : ''}`,
        notesPageSchema,
      );
      notes = more ? [...notes, ...result.items] : result.items;
      cursor = result.next_cursor;
    } catch {
      error =
        'Your notes could not be loaded. They are still stored on the server.';
    } finally {
      loading = false;
    }
  }
  onMount(() => {
    void load();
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
          <h2>Start with a thought.</h2>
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
          {#each filtered as note}<a class="note-row" href={'/notes/' + note.id}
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
        Notes stay in your workspace. External AI is off. Source imports and
        evidence search are coming in later milestones.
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
