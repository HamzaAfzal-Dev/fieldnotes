<script lang="ts">
  import { onMount } from 'svelte';
  import { goto } from '$app/navigation';
  import { z } from 'zod';
  import { api, ApiError } from './api.ts';
  let {
    join = false,
    contact = '',
    onAuthenticated,
  }: {
    join?: boolean;
    contact?: string;
    onAuthenticated: () => Promise<void>;
  } = $props();
  let email = $state('');
  let password = $state('');
  let confirmation = $state('');
  let token = $state('');
  let busy = $state(false);
  let error = $state('');
  onMount(() => {
    if (join) {
      token =
        new URLSearchParams(window.location.hash.slice(1)).get('token') ?? '';
      // Remove the bearer invitation from browser history; keep it only for this form.
      void goto(window.location.pathname, {
        state: {},
        shallow: true,
        replace: true,
      });
    }
  });
  const errors: Record<string, string> = {
    invalid_credentials:
      'Email or password is incorrect, or access has been revoked.',
    invitation_invalid:
      'This invitation has expired, was revoked, or has already been used. Ask for a new link.',
    account_already_active:
      'This account already has a password. Ask for access to be restored, then sign in.',
    password_length: 'Choose a password between 12 and 128 characters.',
    login_rate_limited:
      'Too many attempts. Please wait ten minutes and try again.',
    guest_capacity: 'All preview spaces are in use. Please try again later.',
  };
  async function submit(guest = false) {
    if (busy) return;
    error = '';
    if (!guest && join && password !== confirmation) {
      error = 'The passwords do not match.';
      return;
    }
    busy = true;
    try {
      await api(
        guest
          ? '/auth/guest'
          : join
            ? '/auth/accept-invitation'
            : '/auth/password',
        z.object({ status: z.string() }),
        {
          method: 'POST',
          body: guest
            ? undefined
            : JSON.stringify(join ? { token, password } : { email, password }),
        },
      );
      password = '';
      confirmation = '';
      token = '';
      await onAuthenticated();
    } catch (e) {
      error =
        e instanceof ApiError
          ? (errors[e.code] ?? 'Unable to sign in. Please try again.')
          : 'Unable to reach the application.';
    } finally {
      busy = false;
    }
  }
</script>

<section
  class="password-access"
  aria-label={join ? 'Accept your invitation' : 'Password sign-in'}
>
  <h2>{join ? 'Make this space yours.' : 'Return to your reading.'}</h2>
  <p>
    {join
      ? 'Your invitation opens a private workspace. Choose your own password to begin. Accepting it replaces any current sign-in in this browser.'
      : 'Sign in with your invited email. Your notes, sources and API key belong to your account.'}
  </p>
  {#if error}<p class="notice error" role="alert">{error}</p>{/if}
  {#if join && !token}<p class="notice" role="status">
      Open the full invitation link to set your password. If this page was
      refreshed, open that link again.
    </p>
    <a href="/library">Back to sign in</a>
  {:else}
    <form
      onsubmit={(e) => {
        e.preventDefault();
        void submit();
      }}
    >
      {#if !join}<label for="signin-email">Email address</label><input
          id="signin-email"
          type="email"
          autocomplete="username"
          required
          maxlength="254"
          bind:value={email}
        />{/if}
      <label for="signin-password"
        >{join ? 'Choose a password' : 'Password'}</label
      ><input
        id="signin-password"
        type="password"
        autocomplete={join ? 'new-password' : 'current-password'}
        minlength="12"
        maxlength="128"
        required
        bind:value={password}
      />
      {#if join}<label for="signin-confirm">Confirm password</label><input
          id="signin-confirm"
          type="password"
          autocomplete="new-password"
          minlength="12"
          maxlength="128"
          required
          bind:value={confirmation}
        /><small
          >Use at least 12 characters. A long passphrase works well.</small
        >{/if}
      <button class="primary" disabled={busy || (join && !token)}
        >{busy
          ? 'Opening your workspace…'
          : join
            ? 'Set password & enter'
            : 'Sign in'}</button
      >
    </form>
  {/if}
  {#if !join}<div class="preview-choice">
      <h3>Take a look first.</h3>
      <p>
        A private, 30-minute preview with fictional reading and up to five
        notes, with 20,000 characters per note and 25 saves in total. Imports,
        AI and exports require full access. Preview content is removed after
        expiry.
      </p>
      <button
        class="secondary"
        disabled={busy}
        onclick={() => void submit(true)}>Try a private preview</button
      >
    </div>{/if}
  {#if contact}<p class="request-access">
      Want full access? Contact <a href={'mailto:' + contact}>{contact}</a>.
      Access is by invitation; every account has its own workspace and brings
      its own Groq key.
    </p>{/if}
</section>

<style>
  .password-access {
    width: 100%;
    max-width: 480px;
    text-align: left;
    margin: 28px 0;
  }
  h2 {
    font-family: var(--serif);
    font-size: 28px;
    font-weight: 400;
    margin: 0 0 12px;
  }
  h3 {
    font-size: 16px;
    margin: 0 0 8px;
  }
  p {
    color: var(--muted);
    line-height: 1.6;
    font-size: 14px;
  }
  form {
    display: flex;
    flex-direction: column;
    gap: 10px;
    margin-top: 24px;
  }
  label {
    font-size: 14px;
    margin-top: 6px;
  }
  input {
    width: 100%;
    min-height: 44px;
    padding: 10px 12px;
    border: 1px solid var(--line);
    border-radius: 4px;
    background: white;
  }
  button {
    min-height: 44px;
    align-self: flex-start;
    margin-top: 8px;
  }
  small {
    color: var(--muted);
  }
  .preview-choice {
    margin-top: 28px;
    border-top: 1px solid var(--line);
    padding-top: 24px;
  }
  .request-access {
    margin-top: 24px;
    overflow-wrap: anywhere;
  }
  .request-access a {
    text-decoration: underline;
  }
</style>
