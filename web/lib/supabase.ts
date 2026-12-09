'use client';
import { createClient, type SupabaseClient } from '@supabase/supabase-js';
import { identifyUser, resetAnalytics } from './analytics';
import { getSupabaseAnonKey, supabaseClientUrl, supabaseStorageKey } from './runtime-env';

let _client: SupabaseClient | null = null;
let _patched = false;

export function getSupabase(): SupabaseClient {
  // Runtime config first (the root layout injects it every request), then the
  // build-time fallback. Empty URL means same-origin: /auth/v1 and /rest/v1 are
  // proxied by the Next.js server, so the browser never calls Supabase directly.
  const url = supabaseClientUrl();
  const key = getSupabaseAnonKey();
  if (!key) throw new Error('The Supabase anon key is not configured. Set PUBLIC_SUPABASE_ANON_KEY (or NEXT_PUBLIC_SUPABASE_ANON_KEY) and restart the dashboard.');
  if (!_client) {
    // Pin the session key to the build-time project so switching to the
    // same-origin proxy does not sign existing sessions out.
    _client = createClient(url, key, { auth: { flowType: 'pkce', storageKey: supabaseStorageKey() } });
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
    const storageKey = supabaseStorageKey();
    _client.auth.getSession = (async () => {
      try {
        const raw = window.localStorage.getItem(storageKey);
        if (raw && raw.includes('e2e-fake-jwt')) {
          return { data: { session: JSON.parse(raw) }, error: null } as never;
        }
      } catch {}
      return origGetSession() as never;
    }) as never;
    _client.auth.onAuthStateChange = ((cb: never) => {
      try {
        const raw = window.localStorage.getItem(storageKey);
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
