<script lang="ts">
  import { tick } from 'svelte';
  import { Trash } from 'phosphor-svelte';
  import { api, ApiError, deletionSchema } from '#lib/api.ts';
  let {
    workspace,
    noteId,
    revision,
    disabled,
    hasDraft,
    onOpenChange,
    onDeleted,
    onConflict,
  }: {
    workspace: string;
    noteId: string;
    revision: string;
    disabled: boolean;
    hasDraft: boolean;
    onOpenChange: (open: boolean) => void;
    onDeleted: (id: string) => Promise<void>;
    onConflict: () => Promise<void>;
  } = $props();
  let dialog: HTMLDialogElement;
  let keep: HTMLButtonElement;
  let trigger: HTMLButtonElement;
  let pending = $state(false);
  let error = $state('');
  async function open() {
    error = '';
    onOpenChange(true);
    dialog.showModal();
    await tick();
    keep.focus();
  }
  function close() {
    if (pending) return;
    dialog.close();
    onOpenChange(false);
    if (trigger.disabled) document.getElementById('note-title')?.focus();
    else trigger.focus();
  }
  function trapFocus(event: KeyboardEvent) {
    if (event.key !== 'Tab') return;
    const buttons = [
      ...dialog.querySelectorAll<HTMLButtonElement>('button:not(:disabled)'),
    ];
    const first = buttons[0],
      last = buttons.at(-1);
    if (!first || !last) {
      event.preventDefault();
      return;
    }
    if (event.shiftKey && document.activeElement === first) {
      event.preventDefault();
      last.focus();
    } else if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault();
      first.focus();
    }
  }
  async function remove() {
    pending = true;
    error = '';
    try {
      const result = await api(
        `/workspaces/${workspace}/notes/${noteId}`,
        deletionSchema,
        {
          method: 'DELETE',
          headers: { 'If-Match': '"' + revision + '"' },
        },
      );
      // Only remove the draft after the server has durably accepted deletion.
      dialog.close();
      await onDeleted(result.id);
    } catch (e) {
      if (e instanceof ApiError && e.status === 412) await onConflict();
      error =
        e instanceof ApiError && e.status === 412
          ? 'A newer revision exists. Keep this note and review the server version before deleting.'
          : 'Deletion could not be confirmed. Your draft is still here. Retry to check the same request.';
    } finally {
      pending = false;
    }
  }
</script>

<button bind:this={trigger} class="text-button" {disabled} onclick={open}>
  <Trash aria-hidden="true" size={16} />Delete note
</button>
<dialog
  bind:this={dialog}
  onkeydown={trapFocus}
  aria-labelledby="delete-note-title"
  aria-describedby="delete-note-description"
  oncancel={(event) => {
    event.preventDefault();
    close();
  }}
>
  <h2 id="delete-note-title">Delete this note?</h2>
  <p id="delete-note-description">
    This permanently removes the note, its revision history, and its
    connections. Other notes and your collections and tags stay in place.
  </p>
  {#if hasDraft}<p>
      Unsaved changes in this editor will also be discarded.
    </p>{/if}
  <p>
    The note disappears immediately after confirmation from the server. Stored
    content is then cleaned up in the background.
  </p>
  {#if error}<p role="alert">{error}</p>{/if}
  <div class="notice-actions">
    <button
      bind:this={keep}
      class="secondary"
      disabled={pending}
      onclick={close}>Keep note</button
    >
    <button class="primary" disabled={pending} onclick={remove}
      >{pending ? 'Deleting…' : 'Permanently delete note'}</button
    >
  </div>
</dialog>

<style>
  dialog {
    max-width: 34rem;
    width: calc(100% - 2rem);
    border: 1px solid var(--line, #d7d7ce);
    background: var(--paper, #faf9f6);
    color: var(--ink, #242822);
    padding: clamp(1.25rem, 4vw, 2rem);
  }
  dialog::backdrop {
    background: rgb(25 30 24 / 40%);
  }
  h2 {
    margin: 0 0 0.75rem;
  }
  p {
    line-height: 1.6;
  }
  p + p {
    margin-top: 0.75rem;
  }
  dialog button.primary,
  dialog button.secondary {
    font-size: 14px;
    min-height: 44px;
    white-space: normal;
  }
  @media (max-width: 480px) {
    .notice-actions {
      flex-direction: column;
      align-items: stretch;
    }
  }
  [role='alert'] {
    color: #8a3228;
  }
</style>
