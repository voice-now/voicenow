'use client';
import { useState } from 'react';
import { Check, CircleAlert } from 'lucide-react';
import { Logo } from '@/components/brand/logo';
import { Button } from '@/components/ui/button';
import { getSupabase } from '@/lib/supabase';
import { useT } from '@/lib/i18n/use-t';

/**
 * The Google provider lives in the deployment's own Supabase (GoTrue) config.
 * A self-hoster without those credentials would only get a button that fails
 * after the redirect, so it stays hidden unless this flag is set at build time.
 */
export const GOOGLE_OAUTH_ENABLED = process.env.NEXT_PUBLIC_GOOGLE_OAUTH_ENABLED === '1';

function GoogleMark() {
  return (
    <svg width="16" height="16" viewBox="0 0 24 24" aria-hidden>
      <path fill="#4285F4" d="M23.5 12.3c0-.9-.1-1.5-.3-2.3H12v4.3h6.5c-.1 1.1-.8 2.7-2.4 3.8l-.1.1 3.5 2.7.2.1c2.2-2 3.8-5 3.8-8.7z" />
      <path fill="#34A853" d="M12 24c3.2 0 5.9-1.1 7.9-2.9l-3.8-2.9c-1 .7-2.4 1.2-4.1 1.2-3.1 0-5.8-2.1-6.8-5l-.1.1-3.6 2.8v.1C3.5 21.4 7.5 24 12 24z" />
      <path fill="#FBBC05" d="M5.2 14.4c-.2-.7-.4-1.5-.4-2.4s.1-1.7.4-2.4l-.1-.1-3.6-2.8-.1.1C.5 8.6 0 10.2 0 12s.5 3.4 1.4 4.9l3.8-2.5z" />
      <path fill="#EA4335" d="M12 4.7c1.8 0 3 .8 3.7 1.4l3.3-3.2C17.9 1.1 15.2 0 12 0 7.5 0 3.5 2.6 1.4 6.8l3.8 2.9c1-2.9 3.7-5 6.8-5z" />
    </svg>
  );
}

export function AuthBrand() {
  return (
    <div className="mb-6 flex justify-center">
      <Logo tone="navy" className="h-9 w-auto object-contain" />
    </div>
  );
}

// OPS-05 (21 Nov 2026): panel kiri login/signup memakai teal gelap Operational
// (--brand-strong), bukan gradient forest lama. Warna diambil dari token scope
// .vn-onboard, jadi admin/marketing tidak ikut berubah. Panel ini murni brand +
// janji produk; tidak ada data tenant atau state palsu di dalamnya.
export function AuthAside({
  ariaLabel,
  tagline,
  headline,
  features,
  footnote,
}: {
  ariaLabel: string;
  tagline: string;
  headline: string;
  features: string[];
  /** Optional: a self-hosted signup promises no trial, so no footnote is required. */
  footnote?: string;
}) {
  return (
    <aside
      aria-label={ariaLabel}
      className="relative hidden overflow-hidden bg-[hsl(var(--brand-strong))] text-white lg:flex lg:flex-col lg:justify-between lg:gap-10 lg:p-10 xl:p-12"
    >
      {/* Aksen garis + cincin tipis: memberi struktur tanpa gradient dekoratif. */}
      <span aria-hidden className="absolute inset-x-0 top-0 h-px bg-white/20" />
      <span
        aria-hidden
        className="pointer-events-none absolute -right-28 top-1/4 h-80 w-80 rounded-full border border-white/10"
      />
      <span
        aria-hidden
        className="pointer-events-none absolute -bottom-24 -left-20 h-64 w-64 rounded-full border border-white/10"
      />

      <div className="relative flex items-center gap-3">
        <Logo tone="white" className="h-8 w-auto object-contain" />
        <span aria-hidden className="h-5 w-px bg-white/25" />
        <span className="text-xs font-medium tracking-wide text-white/70">{tagline}</span>
      </div>

      <div className="relative min-w-0">
        <p className="max-w-[27rem] text-[1.75rem] font-semibold leading-[1.25] tracking-[-0.011em]">{headline}</p>
        {features.length > 0 && <ul className="mt-8 space-y-4">
          {features.map((f) => (
            <li key={f} className="flex items-start gap-3 text-sm leading-relaxed text-white/85">
              <Check className="mt-0.5 h-4 w-4 shrink-0 text-white/60" aria-hidden />
              <span>{f}</span>
            </li>
          ))}
        </ul>}
      </div>

      {footnote ? <p className="relative text-xs leading-relaxed text-white/70">{footnote}</p> : null}
    </aside>
  );
}

// Login Google via Supabase OAuth (PKCE). Setelah redirect balik ke
// /auth/callback, session ditukar dan user dialihkan sesuai role.
export function AuthSocialButtons({ mode, disabled = false }: { mode: 'login' | 'signup'; disabled?: boolean }) {
  const { t } = useT();
  const b = t.auth.brand;
  const [loading, setLoading] = useState(false);
  const [err, setErr] = useState('');
  const label = mode === 'login' ? b.googleLogin : b.googleSignup;

  async function onGoogle() {
    setErr('');
    setLoading(true);
    try {
      const redirectTo = `${window.location.origin}/auth/callback`;
      const { error } = await getSupabase().auth.signInWithOAuth({
        provider: 'google',
        options: { redirectTo },
      });
      if (error) throw error;
      // Sukses: browser meninggalkan halaman ini menuju Google — biarkan loading.
    } catch (e: any) {
      const msg = String(e?.message || e);
      setErr(msg.toLowerCase().includes('not enabled') ? b.googleDisabled : msg);
      setLoading(false);
    }
  }

  if (!GOOGLE_OAUTH_ENABLED) return null;

  return (
    <div>
      {err && (
        <p role="alert" className="mb-3 flex items-start gap-2 text-sm text-destructive">
          <CircleAlert className="mt-0.5 h-4 w-4 shrink-0" aria-hidden />
          <span>{err}</span>
        </p>
      )}
      <Button
        type="button"
        variant="outline"
        className="w-full bg-card min-h-[44px]"
        onClick={onGoogle}
        disabled={loading || disabled}
      >
        {loading ? (
          <>
            <span className="h-4 w-4 animate-spin rounded-full border-2 border-muted-foreground/30 border-t-primary" aria-hidden />
            {b.googleRedirecting}
          </>
        ) : (
          <>
            <GoogleMark /> {label}
          </>
        )}
      </Button>
      <div className="my-4 flex items-center gap-3" aria-hidden>
        <span className="h-px flex-1 bg-border" />
        <span className="text-xs text-muted-foreground">{b.divider}</span>
        <span className="h-px flex-1 bg-border" />
      </div>
    </div>
  );
}
