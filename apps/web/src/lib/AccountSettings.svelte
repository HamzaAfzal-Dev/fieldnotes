<script lang="ts">
  import { onMount } from 'svelte';
  import { z } from 'zod';
  import { api, ApiError } from './api.ts';
  let { changed }: { changed: () => Promise<void> } = $props();
  const accountSchema = z.object({
    email: z.string().nullable(),
    admin: z.boolean(),
    guest: z.boolean(),
    guest_expires_at: z.string().nullable(),
    groq_key_configured: z.boolean(),
    key_updated_at: z.string().nullable(),
  });
  const accessSchema = z.object({
    accounts: z.array(
      z.object({
        user_id: z.string(),
        email: z.string(),
        is_admin: z.boolean(),
        status: z.string(),
      }),
    ),
    invitations: z.array(
      z.object({
        id: z.string(),
        email: z.string(),
        expires_at: z.string(),
        consumed_at: z.string().nullable(),
        revoked_at: z.string().nullable(),
      }),
    ),
  });
  let enabled = $state(false);
  let account = $state<z.infer<typeof accountSchema> | null>(null);
  let access = $state<z.infer<typeof accessSchema> | null>(null);
  let key = $state('');
  let keyConsent = $state(false);
  let inviteEmail = $state('');
  let invitationLink = $state('');
  let currentPassword = $state('');
  let newPassword = $state('');
  let confirmation = $state('');
  let busy = $state(false);
  let error = $state('');
  let message = $state('');
  const errors: Record<string, string> = {
    recent_sign_in_required:
      'Sign out and sign in again, then retry within 15 minutes.',
    invalid_credentials: 'Your current password is incorrect.',
    invalid_provider_key:
      'Enter a Groq API key beginning with gsk_, without spaces.',
    credential_store_unavailable:
      'The private credential store is unavailable. Your key was not saved.',
    account_already_active:
      'That email already has an account. Restore revoked access from the Accounts list.',
    invalid_email: 'Enter a valid email address.',
    password_length: 'Choose a password between 12 and 128 characters.',
    login_rate_limited:
      'Too many attempts. Please wait ten minutes before trying again.',
  };
  async function load() {
    account = await api('/account/access', accountSchema);
    if (account.admin) access = await api('/admin/access', accessSchema);
  }
  onMount(async () => {
    try {
      const config = await api(
        '/auth/config',
        z.object({ password_login: z.boolean().optional() }),
      );
      enabled = config.password_login ?? false;
      if (enabled) await load();
    } catch {
      error = 'Account settings could not be loaded. Refresh to try again.';
    }
  });
  async function action(run: () => Promise<void>, success: string) {
    if (busy) return;
    busy = true;
    error = '';
    message = '';
    try {
      await run();
      await load();
      await changed();
      message = success;
    } catch (e) {
      error =
        e instanceof ApiError
          ? (errors[e.code] ??
            'The change could not be saved. Please try again.')
          : 'The application could not be reached.';
    } finally {
      busy = false;
    }
  }
  async function refreshAccess() {
    if (busy) return;
    busy = true;
    error = '';
    message = '';
    try {
      await load();
      message = 'Access list refreshed.';
    } catch {
      error = 'The access list could not be refreshed. Please try again.';
    } finally {
      busy = false;
    }
  }
  function saveKey() {
    if (!keyConsent) return;
    void action(async () => {
      await api('/account/groq-key', accountSchema, {
        method: 'PUT',
        body: JSON.stringify({ key }),
      });
      key = '';
      keyConsent = false;
    }, 'Your Groq key is saved privately. Each AI request still requires consent. The key has not been tested with Groq.');
  }
  function removeKey() {
    void action(async () => {
      await api('/account/groq-key', accountSchema, { method: 'DELETE' });
      key = '';
    }, 'Your saved Groq key was removed. Active answer runs were cancelled.');
  }
  function invite() {
    void action(async () => {
      const result = await api(
        '/admin/invitations',
        z.object({ invitation_url: z.string() }),
        { method: 'POST', body: JSON.stringify({ email: inviteEmail }) },
      );
      invitationLink = result.invitation_url;
      inviteEmail = '';
    }, 'Invitation created. Send this private, single-use link only to the selected email. It expires in seven days.');
  }
  function changePassword() {
    if (newPassword !== confirmation) {
      error = 'The new passwords do not match.';
      return;
    }
    void action(async () => {
      await api('/account/password', z.object({ status: z.string() }), {
        method: 'PUT',
        body: JSON.stringify({
          current_password: currentPassword,
          new_password: newPassword,
        }),
      });
      currentPassword = '';
      newPassword = '';
      confirmation = '';
    }, 'Password changed. Other sessions have been signed out.');
  }
</script>

{#if enabled}
  <section class="account-settings" aria-labelledby="account-security-title">
    <h2 id="account-security-title">Your account & AI key</h2>
    {#if error}<p role="alert" class="notice error">{error}</p>{/if}
    {#if message}<p role="status" class="account-message">{message}</p>{/if}
    {#if !account}<p role="status">Loading account settings…</p>
    {:else if account.guest}<p>
        You are in a temporary, private preview. It expires at {new Date(
          account.guest_expires_at!,
        ).toLocaleTimeString()}. Your preview content will be removed. Full
        access enables imports, AI and exports; contact the email on the sign-in
        page for an invitation.
      </p>
    {:else}
      <p>
        Signed in as <strong>{account.email}</strong>. Each account has its own
        research workspace. Access administrators manage invitations; they
        cannot open another account’s library through the application.
      </p>
      <div class="account-panel">
        <h3>Your Groq API key</h3>
        <p>
          {account.groq_key_configured
            ? 'A key is saved for your account. Its value is never displayed again.'
            : 'No key is saved. Add your own key to enable Groq answers.'} Keys are
          encrypted on the server. Server operators can technically access stored
          data; this is not end-to-end encryption.
        </p>
        <form
          onsubmit={(e) => {
            e.preventDefault();
            saveKey();
          }}
        >
          <label for="personal-groq-key"
            >{account.groq_key_configured
              ? 'Replace your Groq key'
              : 'Groq API key'}</label
          >
          <input
            id="personal-groq-key"
            type="password"
            autocomplete="off"
            spellcheck="false"
            minlength="20"
            maxlength="256"
            required
            bind:value={key}
          />
          <label class="account-check"
            ><input type="checkbox" bind:checked={keyConsent} />Save this key
            for my own opted-in Groq requests.</label
          >
          <p class="help">
            Saving does not send a request to Groq. When you generate, your
            question and selected evidence go to Groq under its retention
            policy. Your account pays for its own provider usage.
          </p>
          <div class="account-actions">
            <button class="secondary" disabled={busy || !key || !keyConsent}
              >Save my key</button
            >{#if account.groq_key_configured}<button
                type="button"
                class="text-button"
                disabled={busy}
                onclick={removeKey}>Remove saved key</button
              >{/if}
          </div>
        </form>
      </div>
      <details class="account-panel">
        <summary>Change your password</summary>
        <form
          onsubmit={(e) => {
            e.preventDefault();
            changePassword();
          }}
        >
          <label for="current-password">Current password</label><input
            id="current-password"
            type="password"
            autocomplete="current-password"
            minlength="12"
            maxlength="128"
            required
            bind:value={currentPassword}
          />
          <label for="new-password">New password</label><input
            id="new-password"
            type="password"
            autocomplete="new-password"
            minlength="12"
            maxlength="128"
            required
            bind:value={newPassword}
          />
          <label for="new-password-confirmation">Confirm new password</label
          ><input
            id="new-password-confirmation"
            type="password"
            autocomplete="new-password"
            minlength="12"
            maxlength="128"
            required
            bind:value={confirmation}
          />
          <button class="secondary" disabled={busy}>Update password</button>
        </form>
      </details>
      {#if account.admin}
        <details class="account-panel">
          <summary>Manage full-access invitations</summary>
          <button
            class="text-button"
            type="button"
            disabled={busy}
            onclick={() => void refreshAccess()}>Refresh access list</button
          >
          <p>
            Invite selected emails to their own private workspace. Share the
            link yourself with the named recipient; the application does not
            send emails. Invitation links verify possession of that private
            link, not ownership of an email inbox.
          </p>
          <form
            onsubmit={(e) => {
              e.preventDefault();
              invite();
            }}
          >
            <label for="invite-email">Email to invite</label><input
              id="invite-email"
              type="email"
              autocomplete="off"
              maxlength="254"
              required
              bind:value={inviteEmail}
            /><button class="secondary" disabled={busy}
              >Create private invitation</button
            >
          </form>
          {#if invitationLink}<label for="private-invitation"
              >Copy this link for your selected recipient</label
            ><input
              id="private-invitation"
              type="text"
              readonly
              value={invitationLink}
              onclick={(e) => e.currentTarget.select()}
            /><button class="text-button" onclick={() => (invitationLink = '')}
              >Hide private link</button
            >{/if}
          {#if access}
            <h3>Accounts</h3>
            <ul>
              {#each access.accounts as member (member.user_id)}<li>
                  <span
                    >{member.email}<small
                      >{member.is_admin ? 'Owner' : member.status}</small
                    ></span
                  >{#if !member.is_admin && member.status === 'active'}<button
                      class="text-button"
                      disabled={busy}
                      onclick={() => {
                        if (
                          window.confirm(
                            'Revoke full access for ' +
                              member.email +
                              '? Their sessions will end immediately.',
                          )
                        )
                          void action(async () => {
                            await api(
                              '/admin/accounts/' + member.user_id,
                              z.void(),
                              { method: 'DELETE' },
                            );
                          }, 'Access revoked. Their private content is preserved, and their saved Groq key was removed.');
                      }}>Revoke access</button
                    >{:else if !member.is_admin && member.status === 'revoked'}<button
                      class="text-button"
                      disabled={busy}
                      onclick={() =>
                        void action(async () => {
                          await api(
                            '/admin/accounts/' + member.user_id + '/restore',
                            z.void(),
                            { method: 'POST' },
                          );
                        }, 'Access restored. They must sign in with their existing password and add their own Groq key.')}
                      >Restore access</button
                    >{/if}
                </li>{/each}
            </ul>
            <h3>Recent invitations</h3>
            {#if !access.invitations.length}<p>No invitations yet.</p>{:else}<ul
              >
                {#each access.invitations as item (item.id)}<li>
                    <span
                      >{item.email}<small
                        >{item.consumed_at
                          ? 'Accepted'
                          : item.revoked_at
                            ? 'Revoked'
                            : new Date(item.expires_at).getTime() <= Date.now()
                              ? 'Expired'
                              : 'Pending · expires ' +
                                new Date(
                                  item.expires_at,
                                ).toLocaleDateString()}</small
                      ></span
                    >{#if !item.consumed_at && !item.revoked_at}<button
                        class="text-button"
                        disabled={busy}
                        onclick={() =>
                          void action(async () => {
                            await api(
                              '/admin/invitations/' + item.id,
                              z.void(),
                              { method: 'DELETE' },
                            );
                            invitationLink = '';
                          }, 'Invitation revoked.')}>Revoke invitation</button
                      >{/if}
                  </li>{/each}
              </ul>{/if}
          {/if}
        </details>
      {/if}
    {/if}
  </section>
{:else if error}<p class="notice error" role="alert">{error}</p>{/if}

<style>
  .account-settings {
    border-bottom: 1px solid var(--line);
    padding: 32px 0;
  }
  h2 {
    font-family: var(--serif);
    font-size: 28px;
    font-weight: 400;
    margin-bottom: 16px;
  }
  h3 {
    font-size: 16px;
    font-weight: 600;
    margin: 0 0 12px;
  }
  p {
    font-size: 14px;
    line-height: 1.6;
    color: var(--muted);
    max-width: 75ch;
  }
  .account-panel {
    margin-top: 24px;
    padding: 20px;
    background: #f1f0ea;
    border-radius: 4px;
  }
  summary {
    cursor: pointer;
    font-weight: 600;
    min-height: 28px;
  }
  details[open] summary {
    margin-bottom: 20px;
  }
  form {
    max-width: 600px;
    display: flex;
    flex-direction: column;
    gap: 10px;
    margin-top: 18px;
  }
  label {
    display: block;
    font-size: 14px;
    margin-top: 10px;
  }
  input:not([type='checkbox']) {
    width: 100%;
    min-height: 44px;
    padding: 10px 12px;
    border: 1px solid var(--line);
    background: white;
    border-radius: 4px;
  }
  .account-check {
    display: flex;
    align-items: flex-start;
    gap: 10px;
  }
  .account-check input {
    margin-top: 3px;
    flex-shrink: 0;
  }
  .help,
  small {
    font-size: 12px;
  }
  button {
    min-height: 40px;
    align-self: flex-start;
  }
  .account-actions {
    display: flex;
    align-items: center;
    gap: 16px;
    flex-wrap: wrap;
  }
  ul {
    list-style: none;
    padding: 0;
  }
  li {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    border-bottom: 1px solid var(--line);
    padding: 12px 0;
    font-size: 14px;
  }
  li span {
    min-width: 0;
    overflow-wrap: anywhere;
  }
  small {
    display: block;
    color: var(--muted);
    margin-top: 4px;
  }
  .account-message {
    color: var(--green);
  }
  @media (max-width: 600px) {
    .account-panel {
      padding: 16px;
    }
    li {
      align-items: flex-start;
      flex-direction: column;
    }
  }
</style>
