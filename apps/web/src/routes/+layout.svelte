<script lang="ts">
  import { onMount, setContext, tick } from 'svelte';
  import { writable } from 'svelte/store';
  import { page } from '$app/state';
  import { goto } from '$app/navigation';
  import {
    BookOpen,
    MagnifyingGlass,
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
  import { SEARCH, emptySearch } from '#lib/search-session.ts';
  import { SESSION } from '#lib/session.ts';
  import '../app.css';
  import PasswordAccess from '#lib/PasswordAccess.svelte';
  let { children } = $props();
  const session = writable<User>({
    id: '',
    display_name: '',
    local: false,
    workspaces: [],
  });
  setContext(SESSION, session);
  const searchDraft = emptySearch();
  setContext(SEARCH, searchDraft);
  let authenticated = $state(false);
  let loading = $state(true);
  let error = $state('');
  let local = $state(false);
  let oidc = $state(false);
  let passwordAuth = $state(false);
  let contactEmail = $state('');
  let signingIn = $state(false);
  let menu = $state(false);
  let mobile = $state(false);
  let sidebar = $state<HTMLElement>();
  const loginErrors: Record<string, string> = {
    failed: 'Sign-in could not be verified. Please start again.',
    unavailable:
      'The identity provider is unavailable. Try signing in again shortly.',
    not_provisioned:
      'Workspace access is not enabled for this identity. Contact the workspace operator.',
    rate_limited:
      'Too many sign-in attempts. Wait ten minutes before trying again.',
  };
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
    const reason = page.url.searchParams.get('auth_error');
    if (reason && loginErrors[reason]) error = loginErrors[reason];
    try {
      const config = await api(
        '/auth/config',
        z.object({
          local_login: z.boolean(),
          oidc: z.boolean(),
          password_login: z.boolean().optional(),
          contact_email: z.string().optional(),
        }),
      );
      local = config.local_login;
      oidc = config.oidc;
      passwordAuth = config.password_login ?? false;
      contactEmail = config.contact_email ?? '';
    } catch {
      error =
        'Cannot reach the workspace. Check the API and database, then retry.';
    }
    await identify();
    if (error) {
      await tick();
      document.getElementById('signin-error')?.focus();
    }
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
  async function beginSignIn() {
    if (signingIn) return;
    signingIn = true;
    error = '';
    try {
      const result = await api(
        '/auth/login',
        z.object({ authorization_url: z.url() }),
        { method: 'POST' },
      );
      window.location.assign(result.authorization_url);
    } catch (e) {
      error =
        e instanceof ApiError && e.status === 429
          ? loginErrors.rate_limited
          : 'The identity provider is unavailable. Try signing in again shortly.';
      signingIn = false;
      await tick();
      document.getElementById('signin-error')?.focus();
    }
  }
  async function logout() {
    try {
      await api('/auth/logout', z.object({ status: z.string() }), {
        method: 'POST',
      });
      // Unmount private editors before navigation, including browser history restores.
      authenticated = false;
      Object.assign(searchDraft, emptySearch());
      session.set({ id: '', display_name: '', local: false, workspaces: [] });
      menu = false;
      error = '';
      await tick();
      await goto('/library', { replace: true, refreshAll: true });
      document.getElementById('main')?.focus();
    } catch {
      error = authenticated
        ? 'Sign out could not be confirmed. Try again.'
        : 'You are signed out. Open the library to continue.';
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
{#if authenticated && $session.workspaces.length > 0 && page.url.pathname !== '/join'}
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
      <a class="wordmark" href="/library"
        ><span class="brand-symbol" aria-hidden="true">f<span>n</span></span
        >fieldnotes<span class="brand-period" aria-hidden="true">.</span></a
      >
      <div class="workspace-label">
        <span class="workspace-avatar">P</span>
        <div>
          {$session.workspaces[0]?.name ?? 'Private workspace'}<small
            >{passwordAuth
              ? 'Private workspace'
              : $session.local
                ? 'Local development'
                : 'Private workspace'}</small
          >
        </div>
      </div>
      <nav aria-label="Workspace">
        <span class="nav-caption">WORKSPACE</span>
        <a
          href="/search"
          aria-current={page.url.pathname === '/search' ? 'page' : undefined}
          class:active={page.url.pathname === '/search'}
          onclick={() => setMenu(false)}
        >
          <MagnifyingGlass aria-hidden="true" size={19} />Search</a
        >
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
        <a
          href="/sources"
          class:active={page.url.pathname.startsWith('/sources')}
          aria-current={page.url.pathname.startsWith('/sources')
            ? 'page'
            : undefined}
          onclick={() => setMenu(false)}
          ><BookOpen aria-hidden="true" size={19} />Sources</a
        >
        <a
          href="/answers"
          class:active={page.url.pathname === '/answers'}
          aria-current={page.url.pathname === '/answers' ? 'page' : undefined}
          onclick={() => setMenu(false)}
          ><NotePencil aria-hidden="true" size={19} />Answers</a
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
            >{page.url.pathname === '/answers'
              ? 'Answers'
              : page.url.pathname.startsWith('/notes')
                ? 'Your note'
                : page.url.pathname.startsWith('/search') ||
                    page.url.pathname.startsWith('/evidence')
                  ? 'Search & evidence'
                  : page.url.pathname.startsWith('/sources')
                    ? 'Sources'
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
{:else if authenticated && page.url.pathname === '/settings'}
  <main id="main" tabindex="-1">
    {@render children()}<button class="text-button" onclick={logout}
      >Sign out</button
    >
  </main>
{:else}
  <main
    id="main"
    class="welcome"
    class:password-welcome={passwordAuth}
    tabindex="-1"
  >
    <a class="wordmark" href="/library"
      ><span class="brand-symbol" aria-hidden="true">f<span>n</span></span
      >fieldnotes<span class="brand-period" aria-hidden="true">.</span></a
    >
    <div class="welcome-content">
      {#if passwordAuth}<h1>Your research, kept close.</h1>
      {:else}<span class="eyebrow">YOUR PERSONAL READING ROOM</span>
        <h1>A little room<br />for <em>thought.</em></h1>{/if}
      <p>Keep what you’re learning.<br />Make something of your own.</p>
      {#if error}<div
          id="signin-error"
          class="notice error"
          role="alert"
          tabindex="-1"
        >
          {error}<button
            class="text-button"
            onclick={() => {
              error = '';
              if (oidc && !authenticated) void beginSignIn();
              else void identify();
            }}
            >{oidc && !authenticated
              ? 'Try sign-in again'
              : 'Retry connection'}</button
          >
        </div>{/if}
      {#if passwordAuth && (!authenticated || page.url.pathname === '/join')}<PasswordAccess
          join={page.url.pathname === '/join'}
          contact={contactEmail}
          onAuthenticated={async () => {
            await identify();
            await goto('/library', { replace: true });
          }}
        />
      {:else if authenticated}<div class="notice" role="status">
          <h2>Workspace access unavailable</h2>
          <p>
            This account has no active workspace. Open Settings to follow an
            erasure request, or contact the workspace operator if access was
            revoked.
          </p>
          <a class="text-button" href="/settings">Settings & erasure status</a>
          <button class="secondary" onclick={logout}>Sign out</button>
        </div>{:else if loading}<p role="status" class="muted">
          Opening your workspace…
        </p>{:else if local}<button class="primary" onclick={enter}
          >Open local workspace <ArrowRight
            aria-hidden="true"
            size={18}
          /></button
        ><small class="local-disclosure"
          >Local development · synthetic sign-in<br />Review provider settings
          and consent inside.</small
        >{:else if oidc}<form
          onsubmit={(event) => {
            event.preventDefault();
            void beginSignIn();
          }}
        >
          <button class="primary" type="submit" disabled={signingIn}
            >{signingIn
              ? 'Connecting to identity provider…'
              : 'Sign in to your workspace'}
            <ArrowUpRight aria-hidden="true" size={18} /></button
          >
        </form>
        <p class="local-disclosure">
          Use your identity provider’s account recovery if you cannot sign in.
          Workspace access is managed by the operator.
        </p>
      {:else}<p class="notice">
          An identity provider must be configured before signing in.
        </p>{/if}
    </div>
    <footer>
      <LockSimple aria-hidden="true" size={14} />Private by default. Yours to
      develop.
    </footer>
  </main>
{/if}
