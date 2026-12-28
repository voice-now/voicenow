/** Pure validation and response types for the manual Messenger setup panel. */

import { isLocalCallback } from './meta-callback-url';

export const MESSENGER_PAGE_ID_SHAPE = /^\d{1,32}$/;
export const MESSENGER_ACCESS_TOKEN_SHAPE = /^EA[A-Z][A-Za-z0-9_-]*$/;

export function isValidMessengerPageId(value: unknown): boolean {
  return typeof value === 'string' && MESSENGER_PAGE_ID_SHAPE.test(value.trim());
}

/** Meta Page access tokens: EA plus an uppercase letter, over 100 characters. */
export function isValidMessengerAccessToken(value: unknown): boolean {
  if (typeof value !== 'string') return false;
  const token = value.trim();
  return token.length > 100 && MESSENGER_ACCESS_TOKEN_SHAPE.test(token);
}

export function callbackNeedsPublicHttps(callbackUrl: string): boolean {
  try {
    const parsed = new URL(callbackUrl);
    return parsed.protocol !== 'https:' || isLocalCallback(callbackUrl);
  } catch {
    return true;
  }
}

export type MessengerWebhookInfo = {
  callback_url: string;
  verify_token: string | null;
  verify_token_provisioned: boolean;
  env_fallback_configured: boolean;
  app_secret_configured: boolean;
  origin_configured: boolean;
  https_callback: boolean;
  public_callback: boolean;
  ready: boolean;
};

export type MessengerStatusResponse = {
  connected: boolean;
  verified: boolean;
  page_id: string | null;
  asset_id?: string | null;
  display_name?: string | null;
  status?: string | null;
  readiness?: string;
  credentials_ready?: boolean;
  webhook?: MessengerWebhookInfo;
  webhook_url?: string;
  webhook_ready?: boolean;
};

export type MessengerReportStep = {
  state: 'ok' | 'attention' | 'failed' | 'skipped';
  ok: boolean;
  detail: string;
  next_step?: string | null;
  missing?: string[];
  apps?: { id?: string; name?: string; subscribed_fields?: string[] }[];
  subscribed_fields?: string[];
};

export type MessengerVerifyReport = {
  ok: boolean;
  ready: boolean;
  checked_at: string;
  graph_version: string;
  asset: MessengerReportStep;
  permissions: MessengerReportStep;
  subscription: MessengerReportStep;
  webhook: MessengerWebhookInfo & { ready: boolean };
};

export type MessengerStatusKind = 'connected' | 'verification_needed' | 'not_connected';

export function messengerStatusKind(status: MessengerStatusResponse | null | undefined): MessengerStatusKind {
  if (status?.connected && status.verified) return 'connected';
  if (status?.connected) return 'verification_needed';
  return 'not_connected';
}
