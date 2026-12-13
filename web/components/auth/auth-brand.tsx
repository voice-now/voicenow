'use client';
import { useState } from 'react';
import { Check, CircleAlert } from 'lucide-react';
import { Logo } from '@/components/brand/logo';
import { Button } from '@/components/ui/button';
import { Separator } from '@/components/ui/separator';
import { CONSOLE_EXTRA, CONSOLE_PALETTE } from '@/lib/design/tokens';
import { cn } from '@/lib/utils';
import { getSupabase } from '@/lib/supabase';
import { useT } from '@/lib/i18n/use-t';

/**
 * The Google provider lives in the deployment's own Supabase (GoTrue) config.
 * A self-hoster without those credentials would only get a button that fails
 * after the redirect, so it stays hidden unless this flag is set at build time.
 */
export const GOOGLE_OAUTH_ENABLED = process.env.NEXT_PUBLIC_GOOGLE_OAUTH_ENABLED === '1';

// DESIGN.md §2: raw brand hex is forbidden inside `web/components/`. The four
// Google strokes therefore map onto the nearest design tokens, keeping the
// multicolour read of the mark without shipping literals.
const GOOGLE_STROKE = {
  blue: CONSOLE_EXTRA.info,
  green: CONSOLE_PALETTE.primary,
  yellow: CONSOLE_EXTRA.warning,
  red: CONSOLE_PALETTE.destructive,
} as const;

function GoogleMark() {
  return (
    <svg width="16" height="16" viewBox="0 0 24 24" aria-hidden>
      <path fill={GOOGLE_STROKE.blue} d="M23.5 12.3c0-.9-.1-1.5-.3-2.3H12v4.3h6.5c-.1 1.1-.8 2.7-2.4 3.8l-.1.1 3.5 2.7.2.1c2.2-2 3.8-5 3.8-8.7z" />
      <path fill={GOOGLE_STROKE.green} d="M12 24c3.2 0 5.9-1.1 7.9-2.9l-3.8-2.9c-1 .7-2.4 1.2-4.1 1.2-3.1 0-5.8-2.1-6.8-5l-.1.1-3.6 2.8v.1C3.5 21.4 7.5 24 12 24z" />
      <path fill={GOOGLE_STROKE.yellow} d="M5.2 14.4c-.2-.7-.4-1.5-.4-2.4s.1-1.7.4-2.4l-.1-.1-3.6-2.8-.1.1C.5 8.6 0 10.2 0 12s.5 3.4 1.4 4.9l3.8-2.5z" />
      <path fill={GOOGLE_STROKE.red} d="M12 4.7c1.8 0 3 .8 3.7 1.4l3.3-3.2C17.9 1.1 15.2 0 12 0 7.5 0 3.5 2.6 1.4 6.8l3.8 2.9c1-2.9 3.7-5 6.8-5z" />
    </svg>
  );
}

/** Brand row shared by both auth screens; left-aligned so it lines up with the content below it. */
export function AuthBrand({ className }: { className?: string }) {
  return (
    <div className={cn('flex items-center', className)}>
      <Logo tone="navy" className="h-7 w-auto object-contain" />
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
      className="hidden bg-brand-strong text-primary-foreground lg:flex lg:flex-col lg:gap-10 lg:p-10 xl:p-12"
    >
      <div className="flex min-w-0 items-center gap-3 border-b border-primary-foreground/15 pb-6">
        <Logo tone="white" className="h-7 w-auto shrink-0 object-contain" />
        <span className="truncate text-sm text-primary-foreground/70">{tagline}</span>
      </div>

      <div className="my-auto min-w-0">
        <p className="max-w-[26rem] break-words text-2xl font-medium leading-snug tracking-[-0.011em]">
          {headline}
        </p>
        {features.length > 0 && (
          <ul className="mt-8 space-y-3.5">
            {features.map((f) => (
              <li key={f} className="flex items-start gap-3 text-sm leading-relaxed text-primary-foreground/80">
                <Check className="mt-0.5 h-4 w-4 shrink-0 text-primary-foreground/50" aria-hidden />
                <span>{f}</span>
              </li>
            ))}
          </ul>
        )}
      </div>

      {footnote ? <p className="max-w-[26rem] text-xs leading-relaxed text-primary-foreground/60">{footnote}</p> : null}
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
        className="h-11 w-full bg-card"
        onClick={onGoogle}
        disabled={loading || disabled}
      >
        {loading ? (
          <>
            <span className="h-4 w-4 animate-spin rounded-full border-2 border-muted-foreground/30 border-t-primary motion-reduce:animate-none" aria-hidden />
            {b.googleRedirecting}
          </>
        ) : (
          <>
            <GoogleMark /> {label}
          </>
        )}
      </Button>
      <div className="my-4 flex items-center gap-3" aria-hidden>
        <Separator className="flex-1" />
        <span className="text-xs text-muted-foreground">{b.divider}</span>
        <Separator className="flex-1" />
      </div>
    </div>
  );
}
