'use client';
import { createClient, type SupabaseClient } from '@supabase/supabase-js';
import { identifyUser, resetAnalytics } from './analytics';

let _client: SupabaseClient | null = null;
let _patched = false;

// Neutral local/self-host default: `supabase start` exposes the API on :54321.
const DEFAULT_SUPABASE_URL = 'http://localhost:54321';

export function getSupabase(): SupabaseClient {
  const url = process.env.NEXT_PUBLIC_SUPABASE_URL?.trim() || DEFAULT_SUPABASE_URL;
  // The anon key is never baked in — it must come from the environment only.
  const key = process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY;
  if (!key) throw new Error('NEXT_PUBLIC_SUPABASE_ANON_KEY belum diset — jalankan Supabase lokal (http://localhost:54321) atau isi env dari dashboard Supabase Anda');
  if (!_client) {
    _client = createClient(url, key, { auth: { flowType: 'pkce' } });
    // POSTHOG-01: satu titik identitas analitik untuk semua jalur login/logout
    // (marketing, onboarding, app, admin). Callback sinkron — tanpa await.
    _client.auth.onAuthStateChange((event, session) => {
      if (event === 'SIGNED_OUT') resetAnalytics();
      else if (session?.user?.id) identifyUser(session.user.id);
    });
  }
  // FLOW-01 synthetic fixture (documented, opt-in, non-secret local only):
  // NEXT_PUBLIC_SYNTHETIC_AUTH=1 lets the isolated QA browser inject a
  // clearly-labeled synthetic session without real credentials. Production
  // builds never set this flag, so the bypass cannot exist there.
  const syntheticAuth =
    typeof window !== 'undefined' &&
    process.env.NODE_ENV !== 'production' &&
    process.env.NEXT_PUBLIC_SYNTHETIC_AUTH === '1';
  if (typeof window !== 'undefined' && !_patched && syntheticAuth) {
    const origGetSession = _client.auth.getSession.bind(_client.auth);
    const origOnAuth = _client.auth.onAuthStateChange.bind(_client.auth);
    _client.auth.getSession = (async () => {
      try {
        const k = `sb-${new URL(url).hostname.split('.')[0]}-auth-token`;
        const raw = window.localStorage.getItem(k);
        if (raw && raw.includes('e2e-fake-jwt')) {
          return { data: { session: JSON.parse(raw) }, error: null } as never;
        }
      } catch {}
      return origGetSession() as never;
    }) as never;
    _client.auth.onAuthStateChange = ((cb: never) => {
      try {
        const k = `sb-${new URL(url).hostname.split('.')[0]}-auth-token`;
        const raw = window.localStorage.getItem(k);
        if (raw && raw.includes('e2e-fake-jwt')) {
          return { data: { subscription: { unsubscribe: () => {} } } } as never;
        }
      } catch {}
      return origOnAuth(cb as never) as never;
    }) as never;
    _patched = true;
  }
  return _client;
}
