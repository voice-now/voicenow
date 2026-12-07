'use client';
import { usePrelaunch } from '@/components/prelaunch-state';
import { useState } from 'react';
import { ComingSoon } from '@/components/marketing/prelaunch';
import { useRouter } from 'next/navigation';
import Link from 'next/link';
import { CircleAlert } from 'lucide-react';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Button } from '@/components/ui/button';
import { AuthAside, AuthBrand, AuthSocialButtons } from '@/components/auth/auth-brand';
import { focusFirstField, FieldError } from '@/components/ui/field-error';
import { getSupabase } from '@/lib/supabase';
import { useReverseAuthGate } from '@/components/auth/auth-gate';
import { useT } from '@/lib/i18n/use-t';
import { authErrorMessage } from '@/lib/i18n/errors';
import { resolvePostAuthPath } from '@/lib/post-auth-routing';

// INT-12: restyle layar masuk (split panel hijau + feature bullets).
// Dibangun ulang dengan React + shadcn — bukan salinan HTML rujukan.
// Alur auth identik dengan sebelumnya (signInWithPassword → redirect role).

export default function LoginPage() {
  const prelaunch = usePrelaunch();
  const [existing, setExisting] = useState(false);
  if (prelaunch && !existing) return <ComingSoon existingAccess={() => setExisting(true)} />;
  return <ExistingLogin />;
}

function ExistingLogin() {
  const prelaunch = usePrelaunch();
  const router = useRouter();
  const { t, locale } = useT();
  const tl = t.auth.login;
  const prelaunchFeatures = locale === 'en'
    ? ['The voice demo remains available.', 'Registration and customer trials are not open yet.', 'This sign-in is for existing accounts.']
    : ['Demo suara tetap dapat dicoba.', 'Pendaftaran dan trial pelanggan belum dibuka.', 'Jalur masuk ini untuk akun yang sudah ada.'];
  const checking = useReverseAuthGate();
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [err, setErr] = useState('');
  const [loading, setLoading] = useState(false);
  // FORM-UX: error per-field saat submit kosong/salah.
  const [fieldErrs, setFieldErrs] = useState<{ email?: string; password?: string }>({});

  function validateFields(): boolean {
    const errs: typeof fieldErrs = {};
    if (!email.trim()) errs.email = t.common.formErrors.fieldRequired;
    else if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email.trim())) errs.email = t.common.formErrors.invalidEmail;
    if (!password) errs.password = t.common.formErrors.fieldRequired;
    setFieldErrs(errs);
    const firstId = errs.email ? 'email' : errs.password ? 'password' : '';
    if (firstId) focusFirstField([firstId]);
    return Object.keys(errs).length === 0;
  }

  if (checking) {
    return (
      <div className="flex min-h-screen items-center justify-center px-4">
        <div className="flex flex-col items-center gap-3">
          <div className="h-6 w-6 animate-spin motion-reduce:animate-none rounded-full border-2 border-muted-foreground/30 border-t-primary" aria-label={tl.loadingAria} />
          <p className="text-sm text-muted-foreground">{t.common.state.loading}</p>
        </div>
      </div>
    );
  }

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    setErr('');
    if (!validateFields()) return;
    setLoading(true);
    try {
      const { error } = await getSupabase().auth.signInWithPassword({ email, password });
      if (error) throw error;
      // Tujuan onboarding-aware: admin → /admin, belum ada agen aktif → /onboarding.
      const dest = await resolvePostAuthPath();
      router.push(dest ?? '/login');
    } catch (e: any) {
      setErr(authErrorMessage(e, t.common.authError));
    } finally { setLoading(false); }
  }

  return (
    <div className="grid min-h-dvh lg:grid-cols-2">
      <a href="#email" className="sr-only focus:not-sr-only focus:absolute focus:left-4 focus:top-4 focus:z-50 focus:rounded-md focus:bg-white focus:px-4 focus:py-2 focus:text-sm focus:font-medium focus:text-primary">
        {tl.skipToForm}
      </a>
      <AuthAside
        ariaLabel={tl.asideLabel}
        tagline={t.auth.brand.tagline}
        headline={prelaunch ? (locale === 'en' ? 'Voice Now is being prepared.' : 'Voice Now sedang disiapkan.') : tl.quote}
        features={prelaunch ? prelaunchFeatures : tl.features}
        footnote={prelaunch ? (locale === 'en' ? 'Coming Soon' : 'Segera Hadir') : tl.trust}
      />

      <main className="flex min-h-dvh bg-background px-4 py-8 sm:px-8 sm:py-12">
        {/* OPS-05: form = kartu putih radius 16, padding 24/32; panel kiri teal gelap. */}
        <div className="m-auto w-full max-w-md">
          <div className="lg:hidden">
            <AuthBrand />
          </div>
          <div className="rounded-xl border bg-card p-6 shadow-sm sm:p-8">
            <h1 className="text-2xl font-semibold leading-tight tracking-tight">{tl.title}</h1>
            <p className="mt-2 text-sm leading-relaxed text-muted-foreground">{tl.subtitle}</p>
            {prelaunch && <p className="mt-3 text-sm leading-relaxed text-muted-foreground">{locale === 'en' ? 'Sign in with an existing account. New accounts are not open yet.' : 'Masuk dengan akun yang sudah ada. Akun baru belum dibuka.'}</p>}
            <div className="mt-7">
              <AuthSocialButtons mode="login" />
            </div>
            <form onSubmit={onSubmit} noValidate className="space-y-5">
              <div className="space-y-2.5">
                <Label htmlFor="email">{tl.emailLabel} <span className="text-destructive" aria-hidden>*</span></Label>
                <Input id="email" className="h-11" type="email" value={email} onChange={e=>{ setEmail(e.target.value); setFieldErrs(p => ({ ...p, email: undefined })); }} aria-invalid={!!fieldErrs.email} aria-describedby={fieldErrs.email ? 'email-err' : undefined} placeholder={tl.emailPlaceholder} autoComplete="email" />
                {fieldErrs.email ? <FieldError id="email-err">{fieldErrs.email}</FieldError> : null}
              </div>
              <div className="space-y-2.5">
                <Label htmlFor="password">{tl.passwordLabel} <span className="text-destructive" aria-hidden>*</span></Label>
                <Input id="password" className="h-11" type="password" value={password} onChange={e=>{ setPassword(e.target.value); setFieldErrs(p => ({ ...p, password: undefined })); }} aria-invalid={!!fieldErrs.password} aria-describedby={fieldErrs.password ? 'password-err' : undefined} placeholder="••••••••" autoComplete="current-password" />
                {fieldErrs.password ? <FieldError id="password-err">{fieldErrs.password}</FieldError> : null}
              </div>
              {err && <p role="alert" className="flex items-start gap-2 text-sm text-destructive"><CircleAlert className="mt-0.5 h-4 w-4 shrink-0" aria-hidden /><span>{err}</span></p>}
              <Button type="submit" className="h-11 w-full text-sm font-semibold" disabled={loading}>{loading ? tl.processing : tl.submit}</Button>
              <div className="flex min-h-[44px] flex-wrap items-center justify-center gap-x-5 gap-y-1 text-sm">
                <Link href="/forgot-password" className="font-medium text-primary hover:underline" data-testid="forgot-password-link">{tl.forgot}</Link>
                {!prelaunch && <Link href="/signup" className="font-medium text-primary hover:underline">{tl.noAccount}</Link>}
                <button type="button" onClick={async()=>{ await getSupabase().auth.signOut({ scope: 'local' }); location.reload(); }} className="min-h-[44px] text-muted-foreground hover:underline">{t.common.shell.logout}</button>
              </div>
            </form>
          </div>
        </div>
      </main>
    </div>
  );
}
