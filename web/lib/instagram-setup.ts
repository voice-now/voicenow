/** Pure validation and response types for the manual Instagram DM setup panel. */

import {
  callbackNeedsPublicHttps,
  isValidMessengerAccessToken,
  isValidMessengerPageId,
  messengerStatusKind,
  type MessengerReportStep,
  type MessengerStatusKind,
  type MessengerStatusResponse,
  type MessengerVerifyReport,
  type MessengerWebhookInfo,
} from './messenger-setup';

/** Instagram DM is Page-linked: digits-only Page ID and Professional account ID. */
export function isValidInstagramPageId(value: unknown): boolean {
  return isValidMessengerPageId(value);
}

export function isValidInstagramAccountId(value: unknown): boolean {
  return isValidMessengerPageId(value);
}

/** Page access tokens: EA plus an uppercase letter, over 100 characters. */
export function isValidInstagramAccessToken(value: unknown): boolean {
  return isValidMessengerAccessToken(value);
}

export { callbackNeedsPublicHttps };

export type InstagramWebhookInfo = MessengerWebhookInfo;
export type InstagramReportStep = MessengerReportStep;
export type InstagramStatusKind = MessengerStatusKind;

export type InstagramStatusResponse = MessengerStatusResponse & {
  ig_id?: string | null;
  instagram_user_id?: string | null;
};

export type InstagramVerifyReport = MessengerVerifyReport;

export function instagramStatusKind(
  status: InstagramStatusResponse | null | undefined,
): InstagramStatusKind {
  return messengerStatusKind(status);
}
