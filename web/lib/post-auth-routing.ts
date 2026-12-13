'use client';
import { getSupabase } from '@/lib/supabase';
import { supabaseStorageKey } from '@/lib/runtime-env';
import { hasCompletedStart, loadMyTenant } from '@/lib/start/tenant';
import { ensureInstallIdentity, signOutLocally } from '@/lib/install';

/** Tujuan setelah login, signup, atau callback, berdasarkan peran dan data onboarding. */
export async function resolvePostAuthPath(): Promise<string | null> {
  const supabase = getSupabase();
  const { data: { session } } = await supabase.auth.getSession();
  if (!session) return null;
  // FLOW-01 synthetic session (opt-in flag, dev only) → alur /start.
  if (process.env.NEXT_PUBLIC_SYNTHETIC_AUTH === '1' && process.env.NODE_ENV !== 'production') {
    try {
      const key = supabaseStorageKey();
      if (key && (localStorage.getItem(key) || '').includes('e2e-fake-jwt')) return '/start';
    } catch {}
  }
  const { data: prof } = await supabase
    .from('profiles')
    .select('role')
    .eq('id', session.user.id)
    .single();
  if (prof?.role === 'admin') return '/admin';

  // Single-business install: claim the one business on the first authenticated
  // landing, or apply the operator's signup policy (staff / refusal / disabled).
  // Idempotent, so every post-auth entry point can call it.
  const ensured = await ensureInstallIdentity();
  if (ensured && ['refused', 'disabled', 'needs_email'].includes(ensured.status)) {
    await signOutLocally();
    const code = ensured.status === 'disabled'
      ? 'signup_disabled'
      : ensured.status === 'refused'
        ? 'install_claimed'
        : 'email_not_verified';
    return `/signup?error=${code}`;
  }

  const ownerId = session.user.id;
  try {
    const tenant = await loadMyTenant(ownerId);
    if (tenant) {
      // Completion is setup progress, so a historical consent outage cannot trap
      // an existing owner in the first-run flow.
      const complete = hasCompletedStart(tenant);
      return complete ? '/dashboard' : '/start';
    }
    const { fetchTeamSelf } = await import('@/lib/team');
    const team = await fetchTeamSelf();
    if (team.actor?.role === 'staff') return '/reservations';
    if (team.invitations?.length) return '/team-access';
  } catch {
    // An outage must not silently provision an owner workspace for an invited staff member.
    return '/team-access';
  }
  return '/start';
}
