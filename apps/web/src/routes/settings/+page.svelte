<script lang="ts">
  import { LockSimple, ArrowLeft, ArrowUpRight } from 'phosphor-svelte';
</script>

<svelte:head><title>Settings & privacy · Fieldnotes</title></svelte:head>
<div class="settings-page">
  <a href="/library" class="quiet-link"
    ><ArrowLeft aria-hidden="true" size={17} />Back to library</a
  >
  <div class="page-heading">
    <div>
      <span class="eyebrow">A PRIVATE FOUNDATION</span>
      <h1>Your space.<br /><em>Your words.</em></h1>
      <p>What this development build stores, and where.</p>
    </div>
    <LockSimple aria-hidden="true" size={38} weight="light" />
  </div>
  <section class="settings-section">
    <h2>Local development</h2>
    <p>
      This foundation stores notes, their revision history, and revocable
      sessions in your configured PostgreSQL database. The local sign-in opens a
      synthetic workspace. It does not establish production account security.
    </p>
  </section>
  <section class="settings-section">
    <h2>External AI is off</h2>
    <p>
      No model provider is connected. Your notes are not sent to an embedding or
      generation service. Deterministic test adapters run only in backend
      checks.
    </p>
  </section>
  <section class="settings-section">
    <h2>Drafts stay in this tab</h2>
    <p>
      Only a successful server response means a note is saved. Unsaved drafts
      remain in memory; this build does not store them in localStorage. Closing
      this tab can lose an unsaved draft.
    </p>
  </section>
  <section class="settings-section">
    <h2>Deleting a note</h2>
    <p>
      Delete a note from its editor. Once the server accepts, it disappears from
      the library and its connections are removed. Background cleanup removes
      stored revision content; the status page shows progress. A record without
      note text remains to prevent old requests from restoring it. Already-open
      drafts in other tabs can remain in memory.
    </p>
    <p>
      This local build has no backup retention or restore policy configured.
    </p>
  </section>
  <section class="settings-section">
    <h2>Imported sources</h2>
    <p>
      Text, Markdown and PDF originals are stored privately on the API and
      worker's configured local disk. The reader preserves an immutable,
      normalized text generation in PostgreSQL. PDF extraction runs in a
      restricted local container and may change reading order; OCR is
      unavailable. Sources are separate from your authored notes. Keyword search
      indexes sources and saved note revisions in the background. Deleting a
      source hides every version immediately, then the worker removes all
      retained originals and reader text. Replacing an original or reprocessing
      keeps earlier reader versions and quotations; retained originals count
      toward storage. Source deletion also clears saved quotation and annotation
      commentary; authored note text stays intact. A content-free retry record
      remains.
    </p>
  </section>
  <section class="settings-section">
    <h2>What comes next</h2>
    <p>
      Semantic search, generated answers, exports, and account erasure are
      planned and are not available in this slice. Hosting, data region,
      backups, retention, and an identity provider must be configured before
      accepting private data.
    </p>
    <a href="/library" class="text-button"
      >Return to your notes <ArrowUpRight aria-hidden="true" size={16} /></a
    >
  </section>
</div>
