'use client';

import { ApiError, apiFetch } from '@/lib/api';

/**
 * Contract for the one-paste WhatsApp wizard.
 *
 * The server owns the state machine. The browser only reads the current stage,
 * sends the next piece of information and renders the answer. No token, App
 * secret or PIN is ever stored in this module; the values are posted once and
 * forgotten.
 */

export type OnboardingStage =
  | 'idle'
  | 'secrets_saved'
  | 'token_verified'
  | 'waba_resolved'
  | 'app_linked'
  | 'webhook_registered'
  | 'number_ready'
  | 'inbound_proven';

export type TokenExpiry = {
  state: 'ok' | 'expiring' | 'expired' | 'unknown';
  never_expires?: boolean;
  hours_remaining?: number | null;
  expires_at?: string | null;
};

export type InboundProof = {
  waiting: boolean;
  received: boolean;
  replied: boolean;
  last_inbound_at?: string | null;
  last_reply_at?: string | null;
};

export type PublicUrlReport = {
  ok: boolean;
  blocked?: boolean;
  reason?: string;
  url?: string;
  callback_url?: string;
  status_code?: number | null;
  base_url?: string;
  options?: string[];
};

export type OnboardingState = {
  ok: boolean;
  stage: OnboardingStage;
  next_stage: OnboardingStage | null;
  missing: { stage: OnboardingStage; label: string }[];
  skips: Record<string, string>;
  has_public_url: boolean;
  updated_at?: string | null;
  app_id?: string;
  waba_id?: string;
  phone_number_id?: string;
  display_phone_number?: string;
  discovery_path?: string | null;
  token_expiry: TokenExpiry;
  public_url_ok: boolean;
  verify_token?: string | null;
  proof: InboundProof;
  number_registered: boolean;
  public_url?: PublicUrlReport;
};

export type OnboardingStatus = {
  ok: boolean;
  state: 'connected' | 'not_connected' | 'token_expiring';
  connected: boolean;
  stage: OnboardingStage;
  expires_at?: string | null;
  hours_remaining?: number | null;
  never_expires?: boolean;
  public_url_ok: boolean;
  waba_id?: string;
  phone_number_id?: string;
  number_registered: boolean;
  skips: Record<string, string>;
};

export type DiscoveryCandidate = {
  waba_id: string;
  masked_id: string;
  name: string;
  path: string;
};

export type Discovery = {
  ok: boolean;
  stage: OnboardingStage;
  candidates: DiscoveryCandidate[];
  path: string | null;
  manual_required: boolean;
  matched_waba_id: string | null;
  manual_hint?: string | null;
  problems?: ProblemBody[];
};

export type ProblemBody = {
  kind?: string;
  detail?: string;
  next_step?: string;
  field?: string;
  graph_code?: number | null;
  http_status?: number | null;
};

/** One failure, already reduced to the sentence the panel shows. */
export type WizardProblem = {
  message: string;
  nextStep: string;
  kind: string;
  field?: string;
};

/** Turn an ApiError body into the sentence the server wrote for this step. */
export function problemFrom(error: unknown): WizardProblem {
  if (error instanceof ApiError) {
    let parsed: unknown = error.body;
    const usable = (value: unknown): value is ProblemBody =>
      Boolean(value) && typeof value === 'object' && !Array.isArray(value) &&
      typeof (value as ProblemBody).detail === 'string';
    if (!usable(parsed) && error.detail) {
      try {
        parsed = JSON.parse(error.detail);
      } catch {
        // Not a JSON problem body: fall through to the readable fallback.
      }
    }
    if (usable(parsed)) {
      return {
        message: parsed.detail ?? '',
        nextStep: parsed.next_step ?? '',
        kind: parsed.kind ?? 'error',
        field: parsed.field,
      };
    }
    const raw = String(error.detail || '').trim();
    if (raw && !raw.startsWith('{') && !raw.startsWith('[')) {
      return {
        message: raw,
        nextStep: 'Try again once. If it keeps failing, check the API log.',
        kind: 'error',
      };
    }
    // Never show a truncated/raw JSON envelope as the user-facing sentence.
    return {
      message: 'The request could not be completed.',
      nextStep: 'Try again once. If it keeps failing, check the API log.',
      kind: 'unexpected',
    };
  }
  return {
    message: error instanceof Error ? error.message : String(error),
    nextStep: 'Try again once. If it keeps failing, check the API log.',
    kind: 'unexpected',
  };
}

type Options = { method?: 'GET' | 'POST'; body?: unknown };

async function call<T>(path: string, options: Options = {}): Promise<T> {
  return apiFetch<T>(path, {
    method: options.method ?? 'GET',
    cache: 'no-store',
    // Keep the entire structured problem body (detail + next_step + field) so
    // `problemFrom()` can map it instead of parsing a truncated JSON excerpt.
    fullErrorBody: true,
    body: options.body === undefined ? undefined : JSON.stringify(options.body),
  });
}

export const fetchOnboardingState = () => call<OnboardingState>('/api/meta/onboarding/state');
export const fetchOnboardingStatus = () => call<OnboardingStatus>('/api/meta/onboarding/status');

export const saveSecrets = (body: { app_id: string; app_secret: string; token: string }) =>
  call<OnboardingState>('/api/meta/onboarding/secrets', { method: 'POST', body });

export const discoverAccounts = (phoneNumberId?: string) =>
  call<Discovery>('/api/meta/onboarding/discover', {
    method: 'POST',
    body: phoneNumberId ? { phone_number_id: phoneNumberId } : {},
  });

export const bindAccount = (body: { waba_id: string; phone_number_id: string }) =>
  call<OnboardingState>('/api/meta/onboarding/bind', { method: 'POST', body });

export const linkApp = () => call<OnboardingState>('/api/meta/onboarding/link', { method: 'POST', body: {} });
export const registerWebhook = () =>
  call<OnboardingState>('/api/meta/onboarding/webhook', { method: 'POST', body: {} });
export const registerNumber = (pin: string) =>
  call<OnboardingState>('/api/meta/onboarding/register-number', { method: 'POST', body: { pin } });
export const proveInbound = () => call<OnboardingState>('/api/meta/onboarding/prove', { method: 'POST', body: {} });
export const resetOnboarding = () => call<OnboardingState>('/api/meta/onboarding/reset', { method: 'POST', body: {} });
export const skipStep = (scope: 'whatsapp' | 'public_url') =>
  call<OnboardingState>('/api/meta/onboarding/skip', { method: 'POST', body: { scope } });
export const disconnectChannel = () =>
  call<OnboardingState>('/api/meta/onboarding/disconnect', { method: 'POST', body: {} });

/** Replace `{name}` placeholders in dictionary copy. */
export function fill(template: string, values: Record<string, string | number>): string {
  return template.replace(/\{(\w+)\}/g, (match, key: string) =>
    key in values ? String(values[key]) : match,
  );
}
