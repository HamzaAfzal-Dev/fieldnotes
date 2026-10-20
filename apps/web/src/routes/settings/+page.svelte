<script lang="ts">
  import AccountSettings from '#lib/AccountSettings.svelte';
  import { getContext, onMount, onDestroy } from 'svelte';
  import { z } from 'zod';
  import { api, ApiError } from '#lib/api.ts';
  import { SESSION, type Session } from '#lib/session.ts';
  import { ArrowLeft, ArrowDown, LockSimple } from 'phosphor-svelte';
  const session = getContext<Session>(SESSION);
  const workspace = $derived($session.workspaces[0]?.id);
  const settingsSchema = z.object({
    workspace_name: z.string(),
    owner: z.boolean(),
    guest: z.boolean().default(false),
    ai_enabled: z.boolean(),
    notes: z.number(),
    sources: z.number(),
    storage_bytes: z.number(),
    storage_limit: z.number(),
    upload_limit: z.number(),
    pending_import_limit: z.number(),
    embedding_backend: z.string(),
    external_processing: z.boolean(),
    export_retention_hours: z.number(),
    export_limit: z.number(),
    answers: z.object({
      backend: z.string(),
      provider_id: z.string().nullable(),
      model_name: z.string().nullable(),
      daily_requests: z.number(),
      daily_request_limit: z.number(),
      daily_units: z.number(),
      daily_unit_limit: z.number(),
      unit: z.string(),
    }),
  });
  const exportSchema = z.object({
    id: z.string(),
    status: z.string(),
    created_at: z.string(),
    expires_at: z.string(),
    byte_count: z.number().nullable(),
    sha256: z.string().nullable(),
    error_code: z.string().nullable(),
  });
  const receiptSchema = z.object({
    workspace_id: z.string(),
    status: z.string(),
    requested_at: z.string(),
    completed_at: z.string().nullable(),
  });
  const erasuresSchema = z.object({
    account: z
      .object({
        status: z.string(),
        requested_at: z.string(),
        completed_at: z.string().nullable(),
      })
      .nullable(),
    workspaces: z.array(receiptSchema),
  });
  let info = $state<z.infer<typeof settingsSchema> | null>(null);
  let exports = $state<z.infer<typeof exportSchema>[]>([]);
  let erasures = $state<z.infer<typeof erasuresSchema> | null>(null);
  let loading = $state(true);
  let busy = $state(false);
  let error = $state('');
  let message = $state('');
  let exportConsent = $state(false);
  let workspaceConfirmation = $state('');
  let accountConfirmation = $state('');
  let eraseConsent = $state(false);
  let exportKey: string | null = null;
  let timer: ReturnType<typeof setInterval>;
  const controller = new AbortController();
  let stopped = false;
  let refreshing = false;
  const bytes = (n: number) =>
    `${(n / 1_000_000).toLocaleString(undefined, { maximumFractionDigits: 2 })} MB`;
  function explain(e: unknown) {
    if (e instanceof ApiError && e.code === 'recent_sign_in_required')
      return 'For this action, sign out and sign in again, then return here within 15 minutes.';
    if (e instanceof ApiError && e.code === 'export_limit_reached')
      return 'Three exports are already active. Revoke one before requesting another.';
    if (e instanceof ApiError && e.code === 'export_unavailable')
      return 'This archive is no longer available. Refresh and request a new export.';
    if (e instanceof ApiError && e.code === 'confirmation_mismatch')
      return 'The confirmation does not match. Review the name and try again.';
    return 'The operation could not be confirmed. Check your connection and retry. No success is assumed.';
  }
  async function refresh() {
    if (refreshing || busy) return;
    refreshing = true;
    const space = workspace;
    try {
      const jobs = await api('/account/erasure', erasuresSchema, {
        signal: controller.signal,
      });
      if (stopped) return;
      erasures = jobs;
      if (space && !jobs.workspaces.some((j) => j.workspace_id === space)) {
        const [settings, history] = await Promise.all([
          api(`/workspaces/${space}/settings`, settingsSchema, {
            signal: controller.signal,
          }),
          api(
            `/workspaces/${space}/exports`,
            z.object({ items: z.array(exportSchema) }),
            { signal: controller.signal },
          ),
        ]);
        if (stopped || workspace !== space) return;
        info = settings;
        exports = history.items;
      } else {
        info = null;
        exports = [];
      }
    } catch (e) {
      if (!stopped) error = explain(e);
    } finally {
      refreshing = false;
      loading = false;
    }
  }
  onMount(() => {
    void refresh();
    timer = setInterval(() => {
      if (
        exports.some((e) => e.status === 'queued') ||
        erasures?.account?.status === 'pending' ||
        erasures?.workspaces.some((e) => e.status === 'pending')
      )
        void refresh();
    }, 2000);
  });
  onDestroy(() => {
    stopped = true;
    clearInterval(timer);
    controller.abort();
  });
  async function createExport() {
    if (busy || !workspace || !exportConsent) return;
    busy = true;
    error = '';
    message = '';
    exportKey ??= crypto.randomUUID();
    try {
      const job = await api(`/workspaces/${workspace}/exports`, exportSchema, {
        method: 'POST',
        headers: { 'Idempotency-Key': exportKey },
        body: JSON.stringify({ consent: true }),
      });
      exports = [job, ...exports.filter((e) => e.id !== job.id)];
      exportKey = null;
      exportConsent = false;
      message =
        'Export request saved. The background worker is preparing your archive.';
    } catch (e) {
      error = explain(e);
    } finally {
      busy = false;
    }
  }
  async function revoke(id: string) {
    if (busy || !workspace) return;
    busy = true;
    error = '';
    try {
      const job = await api(
        `/workspaces/${workspace}/exports/${id}`,
        exportSchema,
        { method: 'DELETE' },
      );
      exports = exports.map((e) => (e.id === id ? job : e));
      message = 'Archive access revoked. Private storage cleanup is queued.';
    } catch (e) {
      error = explain(e);
    } finally {
      busy = false;
    }
  }
  async function download(id: string) {
    if (busy || !workspace) return;
    busy = true;
    error = '';
    try {
      const response = await fetch(
        `/api/v1/workspaces/${workspace}/exports/${id}/download`,
        { credentials: 'same-origin', signal: controller.signal },
      );
      if (!response.ok) {
        const body = await response.json().catch(() => null);
        throw new ApiError(
          response.status,
          body?.error?.code ?? 'request_failed',
        );
      }
      const url = URL.createObjectURL(await response.blob());
      const link = document.createElement('a');
      link.href = url;
      link.download = 'fieldnotes-export.zip';
      document.body.append(link);
      link.click();
      link.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
      message =
        'Archive downloaded. Keep this copy private; application deletion cannot remove it.';
    } catch (e) {
      error = explain(e);
    } finally {
      busy = false;
    }
  }
  async function changeAI(event: Event) {
    if (busy || !workspace || !info) return;
    const input = event.currentTarget as HTMLInputElement;
    const enabled = input.checked;
    busy = true;
    error = '';
    try {
      info = await api(`/workspaces/${workspace}/settings`, settingsSchema, {
        method: 'PATCH',
        body: JSON.stringify({ ai_enabled: enabled }),
      });
      message = enabled
        ? 'Answer generation enabled. Each new run still requires your consent.'
        : 'Answer generation paused. Active runs cancelled; reading, editing and search remain available.';
    } catch (e) {
      input.checked = info?.ai_enabled ?? !enabled;
      error = explain(e);
    } finally {
      busy = false;
    }
  }
  async function erase(account: boolean) {
    if (busy || !eraseConsent || (!account && !workspace)) return;
    busy = true;
    error = '';
    message = '';
    const space = workspace;
    try {
      if (account)
        erasures = await api('/account/erase', erasuresSchema, {
          method: 'POST',
          body: JSON.stringify({ confirmation: accountConfirmation }),
        });
      else {
        await api(`/workspaces/${space}/erase`, receiptSchema, {
          method: 'POST',
          body: JSON.stringify({ confirmation: workspaceConfirmation }),
        });
        erasures = await api('/account/erasure', erasuresSchema);
      }
      info = null;
      exports = [];
      session.update((user) => ({
        ...user,
        display_name: account ? '' : user.display_name,
        workspaces: account
          ? []
          : user.workspaces.filter((w) => w.id !== space),
      }));
      message =
        'Access removed. Background erasure continues even if you leave this page.';
    } catch (e) {
      error = explain(e);
    } finally {
      busy = false;
    }
  }
</script>

<svelte:head><title>Settings & privacy · Fieldnotes</title></svelte:head>
<div class="settings-page lifecycle-page">
  <a href="/library" class="quiet-link"
    ><ArrowLeft aria-hidden="true" size={17} />Back to library</a
  >
  <div class="page-heading">
    <div>
      <span class="eyebrow">YOUR WORKSPACE, IN YOUR HANDS</span>
      <h1>Settings<br />& <em>privacy.</em></h1>
      <p>Know what is stored. Take a copy. Choose what stays.</p>
    </div>
    <LockSimple aria-hidden="true" size={38} />
  </div>
  {#if error}<div class="notice error" role="alert">{error}</div>{/if}
  {#if message}<p class="lifecycle-message" role="status">{message}</p>{/if}
  {#if loading}<p role="status">Loading workspace settings…</p>{/if}
  <button
    class="text-button"
    disabled={busy || loading}
    onclick={() => {
      error = '';
      void refresh();
    }}>Refresh settings & status</button
  >
  <AccountSettings changed={refresh} />
  {#if info}
    <section class="settings-section" aria-labelledby="usage-heading">
      <span class="eyebrow">01 / STORAGE & LIMITS</span>
      <h2 id="usage-heading">{info.workspace_name}</h2>
      <dl class="usage-grid">
        <div>
          <dt>Saved notes</dt>
          <dd>{info.notes}</dd>
        </div>
        <div>
          <dt>Sources</dt>
          <dd>{info.sources}</dd>
        </div>
        <div>
          <dt>Original storage</dt>
          <dd>{bytes(info.storage_bytes)} / {bytes(info.storage_limit)}</dd>
        </div>
        <div>
          <dt>Upload limit</dt>
          <dd>{bytes(info.upload_limit)} per file</dd>
        </div>
        <div>
          <dt>Concurrent imports</dt>
          <dd>{info.pending_import_limit}</dd>
        </div>
        <div>
          <dt>Meaning search</dt>
          <dd>
            {info.embedding_backend === 'local'
              ? 'Local model'
              : info.embedding_backend === 'fake'
                ? 'Deterministic test adapter'
                : 'Off'}
          </dd>
        </div>
      </dl>
      <p>
        Storage includes retained source revisions and originals awaiting
        deletion cleanup. Authored notes, source quotations and generated
        answers remain separate. Unsaved drafts stay in this browser tab.
      </p>
    </section>
    <section class="settings-section" aria-labelledby="ai-heading">
      <span class="eyebrow">02 / AI & PRIVACY</span>
      <h2 id="ai-heading">
        {info.answers.backend === 'groq'
          ? 'Groq'
          : info.answers.backend === 'ollama'
            ? 'Local generation'
            : info.answers.backend === 'fake'
              ? 'Deterministic test mode'
              : 'Answer generation is off'}
      </h2>
      {#if info.answers.backend !== 'off' && !info.answers.provider_id}
        <p role="status">
          The configured answer provider is currently unavailable. Check the
          server’s provider setup; reading and search remain available.
        </p>
      {/if}
      {#if info.answers.model_name}<p class="model-name">
          {info.answers.model_name}
        </p>{/if}
      <p>
        {info.ai_enabled
          ? 'Generation is allowed for this workspace. Each run requires explicit consent.'
          : 'Generation is paused for this workspace.'}
      </p>
      {#if info.external_processing}<p>
          Questions, passage titles and selected evidence text are sent to Groq
          after consent. Default controls may retain this data for up to 30 days
          in the US. This application cannot verify your account’s
          zero-data-retention settings or retract data already sent.
        </p>{:else}<p>
          {info.answers.backend === 'ollama'
            ? 'This answer model runs on this machine. Answer inference does not send evidence to an external model provider.'
            : 'No external answer provider is configured.'}
        </p>{/if}
      <p>
        AI drafts are experimental. Open the citations to check claims against
        the actual evidence. Model availability does not affect ordinary reading
        or editing.
      </p>
      <dl class="usage-grid">
        <div>
          <dt>Requests today (UTC)</dt>
          <dd>
            {info.answers.daily_requests} / {info.answers.daily_request_limit}
          </dd>
        </div>
        <div>
          <dt>
            {info.answers.unit === 'tokens'
              ? 'Tokens used or reserved'
              : 'Test bytes used or reserved'}
          </dt>
          <dd>
            {info.answers.daily_units.toLocaleString()} / {info.answers.daily_unit_limit.toLocaleString()}
          </dd>
        </div>
      </dl>
      {#if info.owner && !info.guest}<label class="lifecycle-check"
          ><input
            type="checkbox"
            checked={info.ai_enabled}
            disabled={busy}
            onchange={changeAI}
          />Allow answer generation in this workspace</label
        >
        <p>
          Turning this off cancels active runs and blocks new ones. Already
          transmitted requests may still consume provider usage. Local meaning
          search is configured separately by the operator.
        </p>{/if}
    </section>
    {#if info.owner && !info.guest}
      <section class="settings-section" aria-labelledby="export-heading">
        <span class="eyebrow">03 / PORTABILITY</span>
        <h2 id="export-heading">Take your work with you.</h2>
        <p>
          Export notes and revision history, original sources and reader
          versions, annotations, collections, tags, connections and your saved
          AI answers. The ZIP includes Markdown, originals and an open JSON
          manifest with file hashes and evidence references. Search vectors can
          be rebuilt.
        </p>
        <p>
          Archives expire after {info.export_retention_hours} hours. Downloads require
          a sign-in within the last 15 minutes. Source/note deletion and revoked access
          invalidate older archives. Archive limit: {bytes(info.export_limit)}.
          At most three active archives.
        </p>
        <form
          onsubmit={(e) => {
            e.preventDefault();
            void createExport();
          }}
        >
          <label class="lifecycle-check"
            ><input type="checkbox" bind:checked={exportConsent} />I want a
            private copy of this workspace.</label
          ><button
            class="primary"
            disabled={busy || !exportConsent}
            type="submit"
            ><ArrowDown aria-hidden="true" size={16} />Request workspace export</button
          >
        </form>
        {#if exports.length === 0}<p>No export requests yet.</p>{/if}
        <ul class="export-list">
          {#each exports as item (item.id)}<li>
              <div>
                <strong
                  >{item.status === 'ready'
                    ? 'Ready to download'
                    : item.status === 'queued'
                      ? 'Preparing archive'
                      : item.status === 'failed'
                        ? 'Archive could not be built'
                        : item.status === 'expired'
                          ? 'Archive expired'
                          : 'Access revoked'}</strong
                ><small
                  >{new Date(item.created_at).toLocaleString()}{item.byte_count
                    ? ` · ${bytes(item.byte_count)}`
                    : ''}</small
                >{#if item.status === 'failed'}<p>
                    Check that original files are available and the workspace
                    fits the archive limit, then request a new export.
                  </p>{/if}
              </div>
              <div class="lifecycle-actions">
                {#if item.status === 'ready'}<button
                    class="text-button"
                    disabled={busy}
                    onclick={() => download(item.id)}>Download ZIP</button
                  >{/if}{#if ['queued', 'ready'].includes(item.status)}<button
                    class="text-button"
                    disabled={busy}
                    onclick={() => revoke(item.id)}>Revoke archive</button
                  >{/if}
              </div>
            </li>{/each}
        </ul>
      </section>
      <section class="settings-section" aria-labelledby="erase-heading">
        <span class="eyebrow">04 / LEAVE ON YOUR TERMS</span>
        <h2 id="erase-heading">Erase your data.</h2>
        <p>
          Erasure immediately removes access, cancels pending work and
          invalidates exports. The worker removes originals, note revisions,
          extracted text and vectors. You can follow progress here. Export
          anything you need first; erasure cannot be undone.
        </p>
        <p>
          Downloaded copies, provider-held data and historical backups cannot be
          recalled from here. This deployment has no verified backup-retention
          or restore policy. Minimal identifiers and content-free tombstones
          remain to prevent old requests from restoring erased content.
        </p>
        <label class="lifecycle-check"
          ><input type="checkbox" bind:checked={eraseConsent} />I understand
          that erasure is permanent and copies outside this application remain
          outside its control.</label
        >
        <details>
          <summary>Erase this workspace</summary>
          <form
            onsubmit={(e) => {
              e.preventDefault();
              void erase(false);
            }}
          >
            <label
              >Workspace name confirmation: <strong
                >{info.workspace_name}</strong
              ><input
                class="lifecycle-input"
                autocomplete="off"
                bind:value={workspaceConfirmation}
                aria-label="Workspace name confirmation: {info.workspace_name}"
              /></label
            ><button
              class="danger-button"
              disabled={busy ||
                !eraseConsent ||
                workspaceConfirmation !== info.workspace_name}
              >Permanently erase workspace</button
            >
          </form>
        </details>
      </section>
    {/if}
  {/if}
  {#if !loading && !erasures?.account && !info?.guest}
    <section class="settings-section">
      <h2>Close your account</h2>
      <p>
        This erases every workspace you own and revokes your other workspace
        access. Your display name is cleared. The identity reference remains
        only to prevent reactivation. A recent sign-in is required.
      </p>
      <details>
        <summary>Close account and erase owned workspaces</summary>
        <form
          onsubmit={(e) => {
            e.preventDefault();
            void erase(true);
          }}
        >
          <label class="lifecycle-check"
            ><input type="checkbox" bind:checked={eraseConsent} />I understand
            this permanently removes my account access.</label
          ><label
            >Account closure confirmation (type DELETE MY ACCOUNT)<input
              class="lifecycle-input"
              autocomplete="off"
              bind:value={accountConfirmation}
              aria-label="Account closure confirmation (type DELETE MY ACCOUNT)"
            /></label
          ><button
            class="danger-button"
            disabled={busy ||
              !eraseConsent ||
              accountConfirmation !== 'DELETE MY ACCOUNT'}
            >Permanently close account</button
          >
        </form>
      </details>
    </section>
  {/if}
  {#if erasures?.account || erasures?.workspaces.length}
    <section class="settings-section" aria-labelledby="erasure-status">
      <h2 id="erasure-status">Erasure progress</h2>
      <div role="status">
        {#if erasures.account}<p>
            Account: {erasures.account.status === 'complete'
              ? 'Erasure complete'
              : 'Access removed · cleanup pending'}
          </p>{/if}{#each erasures.workspaces as job}<p>
            Workspace: {job.status === 'complete'
              ? 'Erasure complete'
              : 'Access removed · cleanup pending'}{job.completed_at
              ? ` · ${new Date(job.completed_at).toLocaleString()}`
              : ''}
          </p>{/each}
      </div>
      <p>
        Cleanup continues while the worker runs, including after you leave this
        page. This session can only access still-authorized workspaces and your
        content-free erasure receipts. Signing out ends access to these receipts
        after account closure.
      </p>
    </section>
  {/if}
</div>

<style>
  .lifecycle-page {
    max-width: 1000px;
  }
  .lifecycle-message {
    padding: 14px 0;
    color: inherit;
  }
  .usage-grid {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 22px;
    margin: 24px 0;
  }
  dt {
    font-size: 12px;
    color: var(--muted);
  }
  dd {
    margin: 5px 0 0;
    font-size: 18px;
    overflow-wrap: anywhere;
  }
  .model-name {
    font-family: monospace;
    overflow-wrap: anywhere;
  }
  .lifecycle-check {
    display: flex;
    align-items: flex-start;
    gap: 10px;
    font-size: 14px;
    margin: 18px 0;
    line-height: 1.6;
  }
  input[type='checkbox'] {
    margin-top: 4px;
    flex-shrink: 0;
    accent-color: #56674c;
  }
  form {
    display: grid;
    justify-items: start;
    gap: 14px;
    margin: 20px 0;
  }
  form > label:not(.lifecycle-check) {
    width: 100%;
    font-size: 14px;
  }
  .lifecycle-input {
    display: block;
    width: 100%;
    max-width: 420px;
    margin: 10px 0;
    padding: 11px;
    border: 1px solid var(--line);
    border-radius: 4px;
    background: var(--paper);
    color: inherit;
  }
  .export-list {
    list-style: none;
    padding: 0;
    margin: 24px 0;
  }
  .export-list li {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 18px;
    border-top: 1px solid var(--line);
    padding: 20px 0;
  }
  .export-list strong {
    font-size: 14px;
    font-weight: 500;
  }
  .export-list small {
    display: block;
    color: var(--muted);
    font-size: 12px;
    margin-top: 6px;
  }
  .lifecycle-actions {
    display: flex;
    gap: 16px;
    flex-shrink: 0;
  }
  details {
    border-top: 1px solid var(--line);
    margin-top: 24px;
    padding-top: 18px;
  }
  summary {
    cursor: pointer;
    font-size: 14px;
  }
  .danger-button {
    padding: 11px 18px;
    border: 1px solid #9f2f2d;
    background: #fdebec;
    color: #9f2f2d;
    border-radius: 4px;
    font-size: 13px;
  }
  button:disabled {
    opacity: 0.5;
    cursor: not-allowed;
  }
  @media (max-width: 600px) {
    .usage-grid {
      grid-template-columns: 1fr;
    }
    .export-list li {
      flex-direction: column;
      align-items: flex-start;
    }
    .lifecycle-actions {
      flex-wrap: wrap;
    }
  }
</style>
