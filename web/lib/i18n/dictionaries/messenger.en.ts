import type { MessengerDict } from './messenger.id';

export const messengerEn: MessengerDict = {
  title: 'Messenger',
  status: {
    connected: 'Connected',
    verificationNeeded: 'Verification needed',
    notConnected: 'Not connected',
    checking: 'Checking',
  },
  fields: {
    pageId: 'Page ID',
    pageIdPlaceholder: '123456789012345',
    accessToken: 'Page access token',
    accessTokenPlaceholder: 'EAA... or EAG...',
    accessTokenHint:
      'Starts with EA (such as EAA or EAG), over 100 characters. Stored encrypted and never shown again.',
  },
  errors: {
    pageId: 'Page ID must be digits.',
    accessToken:
      'This is not a Page access token. A token starts with EA (such as EAA or EAG), is over 100 characters, and uses only letters, digits, _ or -.',
    save: 'The Messenger credentials could not be saved.',
    verify: 'Messenger verification failed.',
    load: 'Messenger status could not be loaded.',
    retry: 'Try again',
  },
  actions: {
    save: 'Save credentials',
    saving: 'Saving…',
    verify: 'Verify connection',
    verifying: 'Verifying…',
  },
  callback: {
    label: 'Callback URL',
    copy: 'Copy',
    copied: 'Copied',
    copyFailed: 'Could not copy',
    localWarning:
      'Meta requires a public HTTPS callback. Set PUBLIC_BASE_URL and reload the page.',
  },
  verifyToken: {
    label: 'Verify token',
    show: 'Show',
    hide: 'Hide',
  },
  report: {
    title: 'Verification result',
    asset: 'Page & token',
    permissions: 'Permissions',
    subscription: 'Webhook subscription',
    webhook: 'Webhook',
    ok: 'OK',
    attention: 'Action needed',
    failed: 'Failed',
    skipped: 'Skipped',
    missingPermissions: 'Missing: {list}',
    webhookReady: 'Public HTTPS callback, App secret, and verify token are ready.',
    webhookNotReady: 'Public HTTPS callback, App secret, and verify token are required.',
    apps: 'Subscribed apps: {count}',
    fields: 'Fields: {list}',
    none: 'None',
    lastChecked: 'Last checked {when} (Graph {version})',
  },
  saved: 'Messenger credentials saved.',
  verified: 'Messenger is connected.',
  verificationNeededNotice: 'Saved, but the connection is not verified yet.',
};
