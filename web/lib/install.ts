'use client';

import { ApiError, apiFetch } from '@/lib/api';

/**
 * Single-business install contract.
 *
 * A self-hosted installation represents one business: the first signup claims
 * it, later people join as staff or are refused depending on
 * PUBLIC_SIGNUP_MODE. `ALLOW_ADDITIONAL_TENANTS=true` restores the legacy
 * multi-tenant behaviour. The server is the authority; these helpers only carry
 * the decision into the UI.
 */

export type SignupMode = 'owner_only' | 'staff' | 'disabled';

export type InstallState = {
  claimed: boolean;
  business_name: string | null;
  tenant_id: string | null;
  signup_mode: SignupMode;
  allow_additional_tenants: boolean;
  signup_open: boolean;
  refusal_message: string;
  disabled_message: string;
  business_slug?: string;
  /** Non-secret first-run readiness rows for the /login banner (D1). */
  checks?: {
    database: boolean;
    /** A real probe of the configured endpoint, not just adapter construction. */
    model: { configured: boolean; provider: string | null; model?: string; reason?: string };
  };
};

export type InstallClaim = {
  status: 'owner' | 'staff' | 'invited' | 'refused' | 'disabled' | 'needs_email' | 'unknown';
  tenant_id?: string | null;
  business?: string | null;
  mode?: SignupMode;
  message?: string;
  code?: string;
};

/** Thrown by provisioning helpers when the install policy refuses the account. */
export class InstallBlockedError extends Error {
  status: InstallClaim['status'];
  code: string;
  constructor(status: InstallClaim['status'], code: string, message: string) {
    super(message);
    this.name = 'InstallBlockedError';
    this.status = status;
    this.code = code;
  }
}

type ClaimErrorBody = { detail?: string; code?: string; status?: string };

function parseErrorBody(detail: string): ClaimErrorBody {
  try {
    const parsed = JSON.parse(detail) as ClaimErrorBody;
    return parsed && typeof parsed === 'object' ? parsed : {};
  } catch {
    return {};
  }
}

/** Public install facts. Returns null when the API is unreachable. */
export async function fetchInstallState(): Promise<InstallState | null> {
  try {
    return await apiFetch<InstallState>('/api/install/state', { cache: 'no-store' });
  } catch {
    return null;
  }
}

async function requestClaim(): Promise<InstallClaim> {
  try {
    const data = await apiFetch<InstallClaim>('/api/install/claim', { method: 'POST', body: '{}' });
    return { ...data, status: data.status ?? 'unknown' };
  } catch (error) {
    if (error instanceof ApiError) {
      const body = parseErrorBody(error.detail);
      const status = body.code === 'signup_disabled'
        ? 'disabled'
        : body.code === 'email_not_verified'
          ? 'needs_email'
          : body.code === 'install_claimed'
            ? 'refused'
            : 'unknown';
      return { status, message: body.detail || error.message, code: body.code };
    }
    return { status: 'unknown', message: error instanceof Error ? error.message : String(error) };
  }
}

// Single-flight: every post-auth entry point (signup submit, auth callback and
// the reverse auth gate) shares one module instance. Concurrent callers join
// the same in-flight claim instead of sending duplicate POST /install/claim
// requests during the first-owner signup flow.
let claimInFlight: Promise<InstallClaim> | null = null;

/** Ask the server to claim the install for the signed-in account. */
export function claimInstall(): Promise<InstallClaim> {
  if (claimInFlight) return claimInFlight;
  let tracked: Promise<InstallClaim>;
  tracked = requestClaim().finally(() => {
    if (claimInFlight === tracked) claimInFlight = null;
  });
  claimInFlight = tracked;
  return tracked;
}

async function knownMembership(): Promise<InstallClaim | null> {
  try {
    const { fetchTeamSelf } = await import('@/lib/team');
    const team = await fetchTeamSelf();
    if (team.actor) {
      return {
        status: team.actor.role === 'owner' ? 'owner' : 'staff',
        tenant_id: team.actor.tenant_id,
      };
    }
    if (team.invitations?.length) return { status: 'invited' };
  } catch {
    // No membership information: fall through to the server-side decision.
  }
  return null;
}

let identityInFlight: Promise<InstallClaim | null> | null = null;

async function ensureInstallIdentityOnce(): Promise<InstallClaim | null> {
  const state = await fetchInstallState();
  if (!state) return null;

  // Legacy multi-tenant install: each signup creates its own business.
  if (state.allow_additional_tenants) return claimInstall();

  // An existing member (owner or staff) needs no claim decision.
  const member = await knownMembership();
  if (member) return member;

  const ensured = await claimInstall();
  if (ensured && ['refused', 'disabled', 'needs_email'].includes(ensured.status)) {
    // A duplicate own-claim race can surface as `refused` (403 install_claimed)
    // on a racing response or an older API. Re-read committed membership before
    // any caller signs the account out; a different second account still
    // resolves to refused and keeps the install_claimed error path.
    const confirmed = await knownMembership();
    if (confirmed) return confirmed;
  }
  return ensured;
}

/**
 * Idempotent install bootstrap used after signup/login and before onboarding.
 *
 * Existing members are recognised first so that a staff account is never
 * mistaken for a fresh signup and signed out. Returns null when the server
 * cannot be reached, so a transient outage cannot lock everyone out.
 */
export function ensureInstallIdentity(): Promise<InstallClaim | null> {
  if (identityInFlight) return identityInFlight;
  let tracked: Promise<InstallClaim | null>;
  tracked = ensureInstallIdentityOnce().finally(() => {
    if (identityInFlight === tracked) identityInFlight = null;
  });
  identityInFlight = tracked;
  return tracked;
}

export function installRefusalMessage(result: InstallClaim, state?: InstallState | null): string {
  if (result.status === 'disabled') {
    return state?.disabled_message || 'Public signup is disabled on this install. Ask the owner for an invitation link.';
  }
  return result.message || state?.refusal_message ||
    'This install already has an owner. Ask the owner for an invitation.';
}

/** Sign the browser session out without touching other devices. */
export async function signOutLocally(): Promise<void> {
  try {
    const { getSupabase } = await import('@/lib/supabase');
    await getSupabase().auth.signOut({ scope: 'local' });
  } catch {
    // The caller only needs the local session cleared; ignore network failures.
  }
}
