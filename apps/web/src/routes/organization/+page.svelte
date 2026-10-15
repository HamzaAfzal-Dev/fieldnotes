<script lang="ts">
  import { getContext } from 'svelte';
  import { ArrowLeft } from 'phosphor-svelte';
  import OrganizationManager from '#lib/OrganizationManager.svelte';
  import { SESSION, type Session } from '#lib/session.ts';
  const session = getContext<Session>(SESSION);
</script>

<svelte:head><title>Collections & tags · Fieldnotes</title></svelte:head>
<div class="organization-page">
  <a class="quiet-link" href="/library"
    ><ArrowLeft aria-hidden="true" size={17} />Back to library</a
  >
  <header class="page-heading">
    <div>
      <span class="eyebrow">A LITTLE ORDER, ROOM TO THINK</span>
      <h1>Follow a thread<span class="heading-dot">.</span></h1>
      <p>Organize your notes without changing your words.</p>
    </div>
  </header>
  <div class="organization-grid">
    <OrganizationManager
      workspace={$session.workspaces[0].id}
      kind="collections"
    /><OrganizationManager workspace={$session.workspaces[0].id} kind="tags" />
  </div>
  <footer class="organization-footnote">
    Collections and tags are private to this workspace. Removing either keeps
    your notes and their revision history.
  </footer>
</div>
