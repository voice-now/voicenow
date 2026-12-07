'use client';
import { useEffect, useRef, useState } from 'react';
import { useRouter } from 'next/navigation';
import Link from 'next/link';
import { CircleAlert } from 'lucide-react';
import { AuthBrand } from '@/components/auth/auth-brand';
import { getSupabase } from '@/lib/supabase';
import { resolvePostAuthPath } from '@/lib/post-auth-routing';
import { useT } from '@/lib/i18n/use-t';
import { signupVisit } from '@/lib/outreach-visit';
import { trackSignupCompleted } from '@/lib/analytics';

// Callback OAuth Google (PKCE): Supabase mengembalikan user ke halaman ini
// dengan ?code=… yang ditukar jadi session oleh supabase-js secara otomatis
// (detectSessionInUrl). Halaman ini hanya menunggu session lalu mengarahkan
// user sesuai role + status onboarding (resolvePostAuthPath) — signup Google
// baru harus mendarat di /onboarding, bukan /dashboard.
const WAIT_MS = 10_000;

export default function AuthCallbackPage() {
  const { t } = useT();
  const router = useRouter();
  const [err, setErr] = useState('');
  const trackedSignup = useRef(false);
  const timeoutMessage = t.auth.callback.timeout;

  useEffect(() => {
    let cancelled = false;
    let routing = false;
    let routed = false;
    let refreshTimer: ReturnType<typeof setTimeout> | undefined;

    const params = new URLSearchParams(window.location.search);
    const oauthError = params.get('error_description') || params.get('error');
    if (oauthError) {
      setErr(oauthError);
      return;
    }

    const supabase = getSupabase();
    const timeout = setTimeout(() => {
      if (!cancelled && !routed) setErr(timeoutMessage);
    }, WAIT_MS);

    async function routeToRole() {
      if (cancelled || routing || routed) return;
      routing = true;
      try {
        const { data } = await supabase.auth.getSession();
        if (cancelled || !data.session) return;
        const dest = await resolvePostAuthPath();
        if (cancelled || !dest) return;
        routed = true;
        clearTimeout(timeout);

        // Record OAuth signup once even if this effect is replayed in dev.
        if (!trackedSignup.current) {
          trackedSignup.current = true;
          const u = data.session.user;
          const provider = String(u.app_metadata?.provider || '');
          const first = Math.abs(Date.parse(u.last_sign_in_at || '') - Date.parse(u.created_at || '')) < 60_000;
          if (provider && provider !== 'email' && first) {
            try {
              trackSignupCompleted(u.id, provider, false);
              const visit = signupVisit();
              if (visit) {
                void supabase.rpc('record_outreach_oauth_signup', { p_visit: visit }).then(() => {}, () => {});
              }
            } catch { /* Analytics does not delay navigation. */ }
          }
        }
        router.replace(dest);
      } catch {
        // Keep listening for a valid session until the timeout is reached.
      } finally {
        routing = false;
      }
    }

    const { data: { subscription } } = supabase.auth.onAuthStateChange((_event, session) => {
      if (!session || cancelled || routed) return;
      clearTimeout(refreshTimer);
      // Read Auth only after the provider finishes processing this notification.
      refreshTimer = setTimeout(() => void routeToRole(), 0);
    });
    void routeToRole();

    return () => {
      cancelled = true;
      clearTimeout(timeout);
      clearTimeout(refreshTimer);
      subscription.unsubscribe();
    };
  }, [router, timeoutMessage]);

  return (
    <div className="flex min-h-screen flex-col items-center justify-center px-4">
      {err ? (
        <div className="w-full max-w-md text-center">
          <div className="mb-6">
            <AuthBrand />
          </div>
          <p role="alert" className="flex items-start justify-center gap-2 text-sm text-destructive">
            <CircleAlert className="mt-0.5 h-4 w-4 shrink-0" aria-hidden />
            <span className="text-left">{err}</span>
          </p>
          <p className="mt-4 text-sm">
            <Link href="/login" className="text-primary hover:underline">{t.auth.callback.backToLogin}</Link>
          </p>
        </div>
      ) : (
        <div className="flex flex-col items-center gap-3">
          <div className="h-8 w-8 animate-spin rounded-full border-2 border-muted-foreground/30 border-t-primary" aria-label={t.common.state.loading} />
          <p className="text-sm text-muted-foreground">{t.auth.callback.finishing}</p>
        </div>
      )}
    </div>
  );
}
