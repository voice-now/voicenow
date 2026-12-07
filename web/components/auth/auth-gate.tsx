'use client';
import { useEffect, useState } from 'react';
import { useRouter } from 'next/navigation';
import { getSupabase } from '@/lib/supabase';
import { useT } from '@/lib/i18n/use-t';
import { resolvePostAuthPath } from '@/lib/post-auth-routing';
import { invoiceReturnPath } from '@/lib/checkout';

export function AuthGate({ children }: { children: React.ReactNode }) {
  const { t } = useT();
  const router = useRouter();
  const [ready, setReady] = useState(false);
  const [authed, setAuthed] = useState(false);

  useEffect(() => {
    try {
      // FLOW-01 synthetic session: opt-in flag only (dev), never production.
      // Key storage diturunkan dari NEXT_PUBLIC_SUPABASE_URL — sama dengan
      // supabase.ts/useReverseAuthGate/OnboardingGate; dulu hardcode project
      // ref (`sb-<project-ref>-auth-token`) sehingga jalur uji fixture lokal
      // tidak pernah cocok di gerbang ini.
      if (process.env.NEXT_PUBLIC_SYNTHETIC_AUTH === '1' && process.env.NODE_ENV !== 'production') {
        const url = process.env.NEXT_PUBLIC_SUPABASE_URL;
        const key = url ? `sb-${new URL(url).hostname.split('.')[0]}-auth-token` : '';
        const raw = key ? localStorage.getItem(key) : null;
        if (raw && raw.includes('e2e-fake-jwt')) {
          setAuthed(true);
          setReady(true);
          return;
        }
      }
    } catch {}
    let cancelled = false;
    getSupabase().auth.getSession().then(({ data }) => {
      if (cancelled) return;
      if (!data.session) {
        router.replace(invoiceReturnPath('/login'));
      } else {
        setAuthed(true);
      }
      setReady(true);
    });
    const { data: sub } = getSupabase().auth.onAuthStateChange((event) => {
      if (event === 'SIGNED_OUT') router.replace(invoiceReturnPath('/login'));
    });
    return () => {
      cancelled = true;
      sub.subscription.unsubscribe();
    };
  }, [router]);

  if (!ready) {
    return (
      <div className="flex min-h-screen w-full items-center justify-center bg-background">
        <div className="flex flex-col items-center gap-3">
          <div className="h-8 w-8 animate-spin rounded-full motion-reduce:animate-none border-2 border-muted-foreground/30 border-t-primary" aria-label={t.common.shell.checkingSession} />
          <p className="text-sm text-muted-foreground">{t.common.shell.loading}</p>
        </div>
      </div>
    );
  }
  if (!authed) return null;
  return <>{children}</>;
}

// Reusable hook for reverse guard (login/signup sudah ber-session → tujuan
// onboarding-aware via resolvePostAuthPath; termasuk sesi yang baru lahir
// dari signUp autoconfirm — tanpa ini signup baru nyasar ke /dashboard).
// LR-07: sesi e2e fake-jwt (dev) dianggap anonim di sini — spec funnel/
// integration menyemai token SEBELUM halaman signup dimuat, dan form signup
// harus tetap bisa diisi; halaman app punya AuthGate/OnboardingGate sendiri.
export function useReverseAuthGate() {
  const router = useRouter();
  const [checking, setChecking] = useState(true);
  useEffect(() => {
    let cancelled = false;
    const isE2eFake = () => {
      if (process.env.NODE_ENV === 'production') return false;
      try {
        const url = process.env.NEXT_PUBLIC_SUPABASE_URL;
        const key = url ? `sb-${new URL(url).hostname.split('.')[0]}-auth-token` : '';
        return !!(key && (localStorage.getItem(key) || '').includes('e2e-fake-jwt'));
      } catch {
        return false;
      }
    };
    async function route() {
      if (isE2eFake()) {
        setChecking(false);
        return;
      }
      const dest = await resolvePostAuthPath();
      if (cancelled) return;
      if (!dest) {
        setChecking(false);
        return;
      }
      router.replace(dest);
    }
    route();
    const { data: sub } = getSupabase().auth.onAuthStateChange((_event, session) => {
      if (!session) return;
      route();
    });
    return () => {
      cancelled = true;
      sub.subscription.unsubscribe();
    };
  }, [router]);
  return checking;
}
