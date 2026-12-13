/**
 * /connect bootstrap: auth, owned tenant and WhatsApp-link consent, resolved
 * before the wizard may render.
 *
 * The page used to await these reads inline; a rejected `getSession()` left the
 * screen on "Checking connection status…" forever. This module keeps the same
 * routing decisions but makes every failure explicit and testable, and it fails
 * closed: an unreadable session or tenant row is `error` (the page offers
 * Retry), never a silent "no consent" and never a redirect that pretends the
 * session does not exist.
 *
 * Pure and dependency-injected: no React, no Supabase import, no writes.
 */

export type ConnectGate =
  /** Page state before the first resolve and while a retry is in flight. */
  | { status: 'loading' }
  | { status: 'error' }
  | { status: 'redirect'; to: string }
  | { status: 'ready'; tenantId: string; consentCurrent: boolean };

export type ConnectSession = { user: { id: string } };

export type ConnectGateDeps = {
  getSession: () => Promise<{ data: { session: ConnectSession | null }; error?: unknown }>;
  loadTenant: (userId: string) => Promise<{ id: string } | null>;
  hasConsent: (tenantId: string, userId: string) => Promise<boolean>;
  /** Role lookup for a signed-in user who owns no tenant. */
  teamRole: () => Promise<'owner' | 'staff' | null>;
};

export async function resolveConnectGate(deps: ConnectGateDeps): Promise<ConnectGate> {
  let session: ConnectSession | null;
  try {
    const result = await deps.getSession();
    // Supabase returns errors in the result instead of throwing; treat both the
    // same so a broken auth read cannot pass for "signed out".
    if (result.error) return { status: 'error' };
    session = result.data?.session ?? null;
  } catch {
    return { status: 'error' };
  }
  if (!session) return { status: 'redirect', to: '/login' };

  let tenant: { id: string } | null;
  try {
    tenant = await deps.loadTenant(session.user.id);
  } catch {
    // A transient tenant read is not proof that the workspace is missing.
    return { status: 'error' };
  }
  if (!tenant) {
    let role: 'owner' | 'staff' | null = null;
    try {
      role = await deps.teamRole();
    } catch {
      role = null;
    }
    return { status: 'redirect', to: role === 'staff' ? '/dashboard' : '/start' };
  }

  // hasCurrentWhatsAppConsent() already fails closed on any read error; a
  // rejection here must still mean "consent not verified", never "skip the
  // notice".
  let consentCurrent = false;
  try {
    consentCurrent = await deps.hasConsent(tenant.id, session.user.id);
  } catch {
    consentCurrent = false;
  }
  return { status: 'ready', tenantId: tenant.id, consentCurrent };
}
