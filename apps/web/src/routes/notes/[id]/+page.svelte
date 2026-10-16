<script lang="ts">
  import { getContext, onMount, onDestroy } from 'svelte';
  import { beforeNavigate, goto } from '$app/navigation';
  import { page } from '$app/state';
  import {
    ArrowLeft,
    Check,
    FloppyDisk,
    Eye,
    PencilSimple,
    ClockCounterClockwise,
    Copy,
  } from 'phosphor-svelte';
  import NoteEvidence from '#lib/NoteEvidence.svelte';
  import NoteOrganization from '#lib/NoteOrganization.svelte';
  import NoteDeletion from '#lib/NoteDeletion.svelte';
  import SourceConnections from '#lib/SourceConnections.svelte';
  import NoteConnections from '#lib/NoteConnections.svelte';
  import { marked } from 'marked';
  import DOMPurify from 'isomorphic-dompurify';
  import { api, ApiError, noteSchema, type Note } from '#lib/api.ts';
  import { SESSION, type Session } from '#lib/session.ts';
  const session = getContext<Session>(SESSION);
  const workspace = $derived($session.workspaces[0]?.id);
  const backHref = $derived.by(() => {
    const params = new URLSearchParams();
    for (const key of ['collection', 'tag']) {
      const value = page.url.searchParams.get(key);
      if (value) params.set(key, value);
    }
    return '/library' + (params.size ? '?' + params.toString() : '');
  });
  let title = $state('');
  let body = $state('');
  let saved = $state<Note | null>(null);
  let latest = $state<Note | null>(null);
  let loading = $state(true);
  let saving = $state(false);
  let deleteOpen = $state(false);
  let acceptedDeletion = $state<string | null>(null);
  let error = $state('');
  let conflict = $state(false);
  let preview = $state(false);
  let leaving = $state<string | null>(null);
  let allowLeave = false;
  let organizationDirty = $state(false);
  let sourceConnectionDirty = $state(false);
  let connectionDirty = $state(false);
  let timer: ReturnType<typeof setTimeout>;
  const dirty = $derived(
    saved !== null && (title !== saved.title || body !== saved.markdown_body),
  );
  const words = $derived(body.trim() ? body.trim().split(/\s+/u).length : 0);
  const rendered = $derived(
    DOMPurify.sanitize(marked.parse(body, { async: false }), {
      ALLOWED_TAGS: [
        'p',
        'h1',
        'h2',
        'h3',
        'h4',
        'h5',
        'h6',
        'ul',
        'ol',
        'li',
        'blockquote',
        'pre',
        'code',
        'strong',
        'em',
        'del',
        'hr',
        'br',
        'a',
        'table',
        'thead',
        'tbody',
        'tr',
        'th',
        'td',
      ],
      ALLOWED_ATTR: ['href', 'title'],
      ALLOW_DATA_ATTR: false,
    }),
  );
  const status = $derived(
    saving
      ? 'Saving…'
      : conflict
        ? 'Conflict — draft preserved'
        : error && dirty
          ? 'Not saved to server'
          : dirty
            ? 'Editing locally'
            : 'Saved to server',
  );
  async function load() {
    loading = true;
    error = '';
    try {
      saved = await api(
        `/workspaces/${workspace}/notes/${page.params.id}`,
        noteSchema,
      );
      title = saved.title;
      body = saved.markdown_body;
    } catch {
      error = 'This note is unavailable, or the connection failed. Try again.';
    } finally {
      loading = false;
    }
  }
  onMount(() => {
    void load();
  });
  onDestroy(() => clearTimeout(timer));
  function edited() {
    clearTimeout(timer);
    if (!conflict && !deleteOpen)
      timer = setTimeout(() => {
        void save();
      }, 750);
  }
  async function save() {
    clearTimeout(timer);
    if (!saved || !dirty || saving || conflict || deleteOpen) return;
    if (!title.trim()) {
      error = 'Give your note a title before saving.';
      return;
    }
    const draftTitle = title,
      draftBody = body;
    saving = true;
    error = '';
    try {
      saved = await api(
        `/workspaces/${workspace}/notes/${saved.id}`,
        noteSchema,
        {
          method: 'PUT',
          headers: { 'If-Match': '"' + saved.revision_id + '"' },
          body: JSON.stringify({ title: draftTitle, markdown_body: draftBody }),
        },
      );
      if (title !== draftTitle || body !== draftBody)
        timer = setTimeout(() => {
          void save();
        }, 750);
    } catch (e) {
      if (e instanceof ApiError && e.status === 412) {
        conflict = true;
        error =
          'Another tab saved a newer revision. Your draft is still here. Compare or copy it before loading the server version.';
        try {
          latest = await api(
            `/workspaces/${workspace}/notes/${saved.id}`,
            noteSchema,
          );
        } catch {
          /* The local draft stays intact if comparison cannot load. */
        }
      } else if (e instanceof ApiError && e.status === 404) {
        error =
          'This note is unavailable or was deleted. Your local draft is preserved in this tab. Copy it before leaving.';
      } else {
        error =
          'Connection or save failed. Your draft is open in this tab and has not been saved to the server. Retry when connected.';
      }
    } finally {
      saving = false;
    }
  }
  beforeNavigate((navigation) => {
    if (
      !allowLeave &&
      (dirty ||
        saving ||
        organizationDirty ||
        connectionDirty ||
        sourceConnectionDirty ||
        deleteOpen)
    ) {
      navigation.cancel();
      if (navigation.to)
        leaving =
          navigation.to.url.pathname +
          navigation.to.url.search +
          navigation.to.url.hash;
    }
  });
  async function discardAndLeave() {
    allowLeave = true;
    await goto(leaving ?? '/library');
  }
  async function copyDraft() {
    try {
      await navigator.clipboard.writeText('# ' + title + '\n\n' + body);
      error =
        'Draft copied. You can now keep it somewhere safe before loading the server version.';
    } catch {
      error = 'Clipboard unavailable. Select and copy the draft text directly.';
    }
  }
  function useServerVersion() {
    if (latest) {
      saved = latest;
      title = latest.title;
      body = latest.markdown_body;
      latest = null;
      conflict = false;
      error = '';
    }
  }
  async function deletionConflict() {
    if (!saved) return;
    conflict = true;
    error =
      'A newer revision exists. Your draft is preserved. Review the server version before deleting.';
    try {
      latest = await api(
        `/workspaces/${workspace}/notes/${saved.id}`,
        noteSchema,
      );
    } catch {
      /* Preserve the draft even when comparison cannot load. */
    }
  }
  async function deleted(id: string) {
    acceptedDeletion = id;
    clearTimeout(timer);
    title = '';
    body = '';
    saved = null;
    latest = null;
    organizationDirty = false;
    connectionDirty = false;
    sourceConnectionDirty = false;
    allowLeave = true;
    try {
      await goto('/deletions/' + id);
    } catch {
      error = 'The note was deleted. Open cleanup status when connected.';
    }
  }
  function deletionOpened(open: boolean) {
    deleteOpen = open;
    clearTimeout(timer);
    if (!open && dirty) edited();
  }
  function keydown(event: KeyboardEvent) {
    if ((event.metaKey || event.ctrlKey) && event.key === 's') {
      event.preventDefault();
      void save();
    }
  }
</script>

<svelte:window onkeydown={keydown} />
<svelte:head
  ><title
    >{acceptedDeletion ? 'Note deleted' : (saved?.title ?? 'Your note')} · Fieldnotes</title
  ></svelte:head
>
<div class="editor-page">
  <div class="editor-toolbar">
    <a href={backHref} class="quiet-link"
      ><ArrowLeft aria-hidden="true" size={17} />Back to library</a
    >
    <div class="editor-actions">
      {#if saved}<NoteDeletion
          {workspace}
          noteId={saved.id}
          revision={saved.revision_id}
          disabled={saving || conflict}
          hasDraft={dirty ||
            organizationDirty ||
            connectionDirty ||
            sourceConnectionDirty}
          onOpenChange={deletionOpened}
          onDeleted={deleted}
          onConflict={deletionConflict}
        />{/if}
      <span class="save-status" aria-live="polite"
        >{#if !dirty && !loading && saved}<Check
            aria-hidden="true"
            size={14}
          />{/if}{loading
          ? 'Opening note…'
          : saved
            ? status
            : acceptedDeletion
              ? 'Deleted'
              : 'Unavailable'}</span
      ><button
        class="secondary"
        onclick={() => (preview = !preview)}
        disabled={!saved}
        >{#if preview}<PencilSimple
            aria-hidden="true"
            size={16}
          />Edit{:else}<Eye aria-hidden="true" size={16} />Preview{/if}</button
      ><button
        class="primary"
        onclick={save}
        disabled={!dirty || saving || conflict}
        ><FloppyDisk aria-hidden="true" size={16} />Save</button
      >
    </div>
  </div>
  {#if leaving}<div class="notice" role="alert">
      <strong>Your draft has unsaved changes.</strong>
      <p>Save successfully before leaving, or explicitly discard the draft.</p>
      <button class="secondary" onclick={() => (leaving = null)}
        >Keep writing</button
      ><button class="text-button" onclick={discardAndLeave}
        >Discard and leave</button
      >
    </div>{/if}
  {#if error && !acceptedDeletion}<div class="notice error" role="alert">
      {error}
      <div class="notice-actions">
        {#if conflict}<button class="secondary" onclick={copyDraft}
            ><Copy aria-hidden="true" size={15} />Copy my draft</button
          >{#if latest}<button class="secondary" onclick={useServerVersion}
              >Load server version (discard draft)</button
            >{/if}{:else if saved}<button class="secondary" onclick={copyDraft}
            >Copy my draft</button
          ><button class="text-button" onclick={save}>Retry save</button
          >{:else}<button class="text-button" onclick={load}>Retry</button>{/if}
      </div>
    </div>{/if}
  {#if acceptedDeletion}<div class="empty-state" role="status">
      <h1>Note deleted.</h1>
      <p>{error || 'Opening cleanup status…'}</p>
      <a class="quiet-link" href={'/deletions/' + acceptedDeletion}
        >Check cleanup status</a
      >
    </div>{:else if loading}<div class="empty-state" role="status">
      Opening your note…
    </div>{:else if saved}<div class="editor-document">
      <div class="document-meta">
        <span class="eyebrow">YOUR WORDS / AUTHORED NOTE</span><span
          ><ClockCounterClockwise aria-hidden="true" size={14} />Revision {saved.revision_number}</span
        >
      </div>
      <label class="sr-only" for="note-title">Note title</label><input
        id="note-title"
        class="title-input"
        bind:value={title}
        oninput={edited}
        maxlength="300"
        readonly={preview}
      />
      <NoteOrganization
        {workspace}
        noteId={saved.id}
        metadataRevision={saved.metadata_revision}
        onDraftChange={(value) => (organizationDirty = value)}
      />
      <div class="editor-rule"></div>
      {#if preview}<article class="markdown-preview">
          {@html rendered}
        </article>{:else}<label class="sr-only" for="note-body"
          >Note body in Markdown</label
        ><textarea
          id="note-body"
          class="body-input"
          bind:value={body}
          oninput={edited}
          placeholder="Start with a thought, a question, a connection…"
          maxlength="200000"
          spellcheck="true"></textarea>{/if}
      <footer class="document-footer">
        <span>{words} {words === 1 ? 'word' : 'words'} · Markdown</span><span
          >Local recovery storage is off</span
        >
      </footer>
      <NoteEvidence {workspace} noteId={saved.id} />
      <SourceConnections
        {workspace}
        contentKind="note"
        contentId={saved.id}
        onDraftChange={(dirty) => (sourceConnectionDirty = dirty)}
      />
      <NoteConnections
        {workspace}
        noteId={saved.id}
        returnQuery={backHref.includes('?')
          ? backHref.slice(backHref.indexOf('?'))
          : ''}
        onDraftChange={(value) => (connectionDirty = value)}
      />
      {#if latest}<section class="conflict-comparison">
          <span class="eyebrow"
            >SERVER VERSION / REVISION {latest.revision_number}</span
          >
          <h2>{latest.title}</h2>
          <pre>{latest.markdown_body}</pre>
          <p>Your own draft remains in the editor above.</p>
        </section>{/if}
    </div>{/if}
</div>
