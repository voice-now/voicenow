import type { InstagramDict } from './instagram.id';

export const instagramEn: InstagramDict = {
  title: 'Instagram DM',
  status: {
    connected: 'Connected',
    verificationNeeded: 'Verification needed',
    notConnected: 'Not connected',
    checking: 'Checking',
  },
  fields: {
    pageId: 'Linked Page ID',
    pageIdPlaceholder: '123456789012345',
    igId: 'Instagram Professional Account ID',
    igIdPlaceholder: '17841400000000000',
    accessToken: 'Page access token',
    accessTokenPlaceholder: 'EAA... or EAG...',
    accessTokenHint:
      'Starts with EA (such as EAA or EAG), over 100 characters. Stored encrypted and never shown again.',
  },
  errors: {
    pageId: 'Page ID must be digits.',
    igId: 'Instagram account ID must be digits.',
    accessToken:
      'This is not a Page access token. A token starts with EA (such as EAA or EAG), is over 100 characters, and uses only letters, digits, _ or -.',
    save: 'The Instagram DM credentials could not be saved.',
    verify: 'Instagram DM verification failed.',
    load: 'Instagram DM status could not be loaded.',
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
    asset: 'Page & Instagram account',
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
  saved: 'Instagram DM credentials saved.',
  verified: 'Instagram DM is connected.',
  verificationNeededNotice: 'Saved, but the connection is not verified yet.',
};
