<script lang="ts">
  import { onMount, setContext, tick } from 'svelte';
  import { writable } from 'svelte/store';
  import { page } from '$app/state';
  import {
    BookOpen,
    NotePencil,
    ArrowUpRight,
    GearSix,
    LockSimple,
    SignOut,
    ArrowRight,
    List,
    X,
  } from 'phosphor-svelte';
  import { z } from 'zod';
  import { api, ApiError, userSchema, type User } from '#lib/api.ts';
  import { SESSION } from '#lib/session.ts';
  import '../app.css';
  let { children } = $props();
  const session = writable<User>({
    id: '',
    display_name: '',
    local: false,
    workspaces: [],
  });
  setContext(SESSION, session);
  let authenticated = $state(false);
  let loading = $state(true);
  let error = $state('');
  let local = $state(false);
  let oidc = $state(false);
  let menu = $state(false);
  let mobile = $state(false);
  let sidebar = $state<HTMLElement>();
  onMount(() => {
    const media = window.matchMedia('(max-width: 760px)');
    const update = () => {
      mobile = media.matches;
      if (!mobile) menu = false;
    };
    update();
    media.addEventListener('change', update);
    return () => media.removeEventListener('change', update);
  });
  async function setMenu(open: boolean) {
    menu = open;
    await tick();
    if (open)
      sidebar?.querySelector<HTMLButtonElement>('.mobile-close')?.focus();
    else document.querySelector<HTMLButtonElement>('.mobile-toggle')?.focus();
  }
  function trapNavigation(event: KeyboardEvent) {
    if (!mobile || !menu) return;
    if (event.key === 'Escape') {
      event.preventDefault();
      void setMenu(false);
    }
    if (event.key !== 'Tab') return;
    const controls = Array.from(
      sidebar!.querySelectorAll<HTMLElement>('a[href],button:not([disabled])'),
    );
    const first = controls[0],
      last = controls[controls.length - 1];
    if (event.shiftKey && document.activeElement === first) {
      event.preventDefault();
      last?.focus();
    } else if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault();
      first?.focus();
    }
  }
  async function identify() {
    try {
      session.set(await api('/me', userSchema));
      authenticated = true;
    } catch (e) {
      if (!(e instanceof ApiError && e.status === 401))
        error =
          'Cannot reach the workspace. Check the API and database, then retry.';
    } finally {
      loading = false;
    }
  }
  onMount(async () => {
    try {
      const config = await api(
        '/auth/config',
        z.object({ local_login: z.boolean(), oidc: z.boolean() }),
      );
      local = config.local_login;
      oidc = config.oidc;
    } catch {
      error =
        'Cannot reach the workspace. Check the API and database, then retry.';
    }
    await identify();
  });
  async function enter() {
    loading = true;
    error = '';
    try {
      await api('/auth/local', z.object({ status: z.string() }), {
        method: 'POST',
      });
      await identify();
    } catch {
      error =
        'Could not open the local workspace. Run the database migration and local seed, then retry.';
      loading = false;
    }
  }
  async function logout() {
    try {
      await api('/auth/logout', z.object({ status: z.string() }), {
        method: 'POST',
      });
      window.location.assign('/library');
    } catch {
      error = 'Sign out failed. Your session is still active. Try again.';
    }
  }
</script>

<svelte:head
  ><title>Fieldnotes · A place to think</title><meta
    name="description"
    content="A private workspace for reading, thinking, and writing with evidence."
  /></svelte:head
>
<a href="#main" class="skip">Skip to content</a>
{#if authenticated}
  <div class="app-shell">
    <aside
      bind:this={sidebar}
      class:mobile-open={menu}
      class="sidebar"
      inert={mobile && !menu}
      role={mobile ? 'dialog' : undefined}
      aria-modal={mobile && menu ? true : undefined}
      aria-label="Workspace navigation"
      onkeydown={trapNavigation}
      tabindex="-1"
    >
      <button
        class="mobile-close icon-button"
        aria-label="Close navigation"
        onclick={() => setMenu(false)}
        ><X aria-hidden="true" size={20} /></button
      >
      <a class="wordmark" href="/library" aria-label="Fieldnotes home"
        ><span class="brand-symbol">f<span>n</span></span>fieldnotes<span
          class="brand-period">.</span
        ></a
      >
      <div class="workspace-label">
        <span class="workspace-avatar">P</span>
        <div>
          Personal workspace<small
            >{$session.local ? 'Local development' : 'Private workspace'}</small
          >
        </div>
      </div>
      <nav aria-label="Workspace">
        <span class="nav-caption">WORKSPACE</span>
        <a
          href="/library"
          aria-current={page.url.pathname === '/library' ? 'page' : undefined}
          class:active={page.url.pathname === '/library'}
          onclick={() => setMenu(false)}
          ><BookOpen aria-hidden="true" size={19} weight="regular" />Library
          <span class="nav-arrow">↗</span></a
        >
        <a
          href="/organization"
          aria-current={page.url.pathname === '/organization'
            ? 'page'
            : undefined}
          class:active={page.url.pathname === '/organization'}
          onclick={() => setMenu(false)}
          ><NotePencil aria-hidden="true" size={19} />Collections & tags</a
        >
        <span class="nav-unavailable"
          ><NotePencil aria-hidden="true" size={19} />Your authored notes<small
            >Available in library</small
          ></span
        >
      </nav>
      <div class="sidebar-note">
        <span class="small-rule"></span>
        <p>Good ideas need<br />somewhere to land.</p>
        <span>A LITTLE ROOM FOR THOUGHT</span>
      </div>
      <div class="sidebar-bottom">
        <div class="privacy-label">
          <LockSimple aria-hidden="true" size={14} />Private by default
        </div>
        <a
          href="/settings"
          class:active={page.url.pathname === '/settings'}
          onclick={() => setMenu(false)}
          ><GearSix aria-hidden="true" size={18} />Settings & privacy</a
        ><button onclick={logout}
          ><SignOut aria-hidden="true" size={18} />Sign out</button
        >
        <div class="version">FIELDNOTES <span>FOUNDATION / 01</span></div>
      </div>
    </aside>
    {#if menu}<button
        class="menu-backdrop"
        aria-label="Close navigation"
        onclick={() => setMenu(false)}
      ></button>{/if}
    <div class="main-shell" inert={mobile && menu}>
      <header class="topbar">
        <button
          class="mobile-toggle icon-button"
          aria-label={menu ? 'Close navigation' : 'Open navigation'}
          aria-expanded={menu}
          onclick={() => setMenu(!menu)}
          >{#if menu}<X aria-hidden="true" size={21} />{:else}<List
              aria-hidden="true"
              size={21}
            />{/if}</button
        ><span
          >Workspace <span class="breadcrumb-slash">/</span>
          <strong
            >{page.url.pathname.startsWith('/notes')
              ? 'Your note'
              : page.url.pathname === '/settings'
                ? 'Settings & privacy'
                : page.url.pathname === '/organization'
                  ? 'Collections & tags'
                  : 'Library'}</strong
          ></span
        ><span class="topbar-private"
          ><LockSimple aria-hidden="true" size={13} />Only you</span
        >
      </header>
      {#if error}<div class="notice error" role="alert">{error}</div>{/if}
      <main id="main" tabindex="-1">{@render children()}</main>
    </div>
  </div>
{:else}
  <main id="main" class="welcome" tabindex="-1">
    <a class="wordmark" href="/library"
      ><span class="brand-symbol">f<span>n</span></span>fieldnotes<span
        class="brand-period">.</span
      ></a
    >
    <div class="welcome-content">
      <span class="eyebrow">YOUR PERSONAL READING ROOM</span>
      <h1>A little room<br />for <em>thought.</em></h1>
      <p>Keep what you’re learning.<br />Make something of your own.</p>
      {#if loading}<p role="status" class="muted">
          Opening your workspace…
        </p>{:else if local}<button class="primary" onclick={enter}
          >Open local workspace <ArrowRight
            aria-hidden="true"
            size={18}
          /></button
        ><small class="local-disclosure"
          >Local development · synthetic examples<br />No external AI or paid
          services.</small
        >{:else if oidc}<a class="primary" href="/api/v1/auth/login"
          >Sign in to your workspace <ArrowUpRight
            aria-hidden="true"
            size={18}
          /></a
        >{:else}<p class="notice">
          An identity provider must be configured before signing in.
        </p>{/if}
      {#if error}<div class="notice error" role="alert">
          {error}<button
            class="text-button"
            onclick={() => {
              error = '';
              void identify();
            }}>Retry connection</button
          >
        </div>{/if}
    </div>
    <footer>
      <LockSimple aria-hidden="true" size={14} />Private by default. Yours to
      develop.
    </footer>
  </main>
{/if}
