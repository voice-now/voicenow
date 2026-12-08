'use client';
import { Suspense, useEffect, useState } from 'react';
import { useRouter, useSearchParams } from 'next/navigation';
import Link from 'next/link';
import { Check, CircleAlert } from 'lucide-react';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Button } from '@/components/ui/button';
import { AuthAside, AuthBrand, AuthSocialButtons, GOOGLE_OAUTH_ENABLED } from '@/components/auth/auth-brand';
import { focusFirstField, FieldError } from '@/components/ui/field-error';
import { getSupabase } from '@/lib/supabase';
import { useReverseAuthGate } from '@/components/auth/auth-gate';
import { useT } from '@/lib/i18n/use-t';
import { authErrorMessage } from '@/lib/i18n/errors';
import { resolvePostAuthPath } from '@/lib/post-auth-routing';
import { trackSignupCompleted } from '@/lib/analytics';
import {
  ensureInstallIdentity,
  fetchInstallState,
  installRefusalMessage,
  signOutLocally,
  type InstallState,
} from '@/lib/install';

// UI-P02: register 3 field (docs16 v3) — profil bisnis pindah ke onboarding langkah 1.
function SignupInner() {
  const router = useRouter();
  const params = useSearchParams();
  const { t } = useT();
  const ts = t.auth.signup;
  const checking = useReverseAuthGate();
  const inviteToken = params.get('invite') || '';
  const errorCode = params.get('error') || '';
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [username, setUsername] = useState('');
  const [err, setErr] = useState('');
  const [msg, setMsg] = useState('');
  const [loading, setLoading] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  // Single-business install: know who owns the install before creating an
  // account, so a second signup gets a clear message instead of a dead end.
  const [install, setInstall] = useState<InstallState | null>(null);
  const [installChecked, setInstallChecked] = useState(false);
  // FORM-UX: error per-field (klik submit dengan field kosong/salah →
  // semua field bermasalah ditandai + fokus ke yang pertama).
  const [fieldErrs, setFieldErrs] = useState<{ username?: string; email?: string; password?: string }>({});

  useEffect(() => {
    let cancelled = false;
    fetchInstallState()
      .then(state => { if (!cancelled) setInstall(state); })
      .finally(() => { if (!cancelled) setInstallChecked(true); });
    return () => { cancelled = true; };
  }, []);

  function validateFields(): boolean {
    const errs: typeof fieldErrs = {};
    if (!username.trim()) errs.username = t.common.formErrors.fieldRequired;
    if (!email.trim()) errs.email = t.common.formErrors.fieldRequired;
    else if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email.trim())) errs.email = t.common.formErrors.invalidEmail;
    if (!password) errs.password = t.common.formErrors.fieldRequired;
    else if (password.length < 8) errs.password = t.common.formErrors.passwordShort;
    setFieldErrs(errs);
    const firstId = errs.username ? 'username' : errs.email ? 'email' : errs.password ? 'password' : '';
    if (firstId) focusFirstField([firstId]);
    return Object.keys(errs).length === 0;
  }

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (submitting) return;
    setErr(''); setMsg('');
    if (!validateFields()) return;
    setLoading(true); setSubmitting(true);
    try {
      // Keep the confirmation and PKCE verifier in the same local browser origin.
      const localEmailRedirect = process.env.NODE_ENV === 'development' &&
        ['localhost', '127.0.0.1'].includes(window.location.hostname)
        ? `${window.location.origin}/auth/callback`
        : undefined;
      const { data, error } = await getSupabase().auth.signUp({
        email,
        password,
        options: {
          emailRedirectTo: localEmailRedirect,
          data: { full_name: username },
        },
      });
      if (error) throw error;
      // POSTHOG-01: akun baru saja; identities kosong = email sudah terdaftar (respons samaran Supabase).
      if (data?.user?.id && (data.user.identities?.length ?? 0) > 0) trackSignupCompleted(data.user.id, 'email', !data.session);
      // D3: konfirmasi email ON → tanpa session; user harus klik tautan di email dulu
      if (data && !data.session) {
        setMsg(ts.confirmSent);
        setLoading(false); setSubmitting(false);
        return;
      }
      // Single-business install: the server decides whether this account owns
      // the business, joins as staff, or is refused. An invited account skips
      // the install claim and is bound by its invitation token instead.
      if (inviteToken) {
        setMsg(ts.redirecting);
        router.push(`/invite/${encodeURIComponent(inviteToken)}`);
        return;
      }
      const ensured = await ensureInstallIdentity();
      if (ensured && ['refused', 'disabled', 'needs_email'].includes(ensured.status)) {
        await signOutLocally();
        setErr(installRefusalMessage(ensured, install));
        setLoading(false); setSubmitting(false);
        return;
      }
      if (typeof window !== 'undefined') {
        localStorage.removeItem('onboarding_business_name');
        localStorage.removeItem('onboarding_business_address');
      }
      setMsg(ts.redirecting);
      if (ensured?.status === 'staff') { router.push('/reservations'); return; }
      if (ensured?.status === 'invited') { router.push('/team-access'); return; }
      // email confirmation OFF → session returned directly; tujuan via
      // resolvePostAuthPath supaya sepakat dengan reverse gate (signup baru
      // tanpa agen → /onboarding, bukan /dashboard).
      setTimeout(async () => { router.push((await resolvePostAuthPath()) ?? '/login'); }, 800);
    } catch (e: any) {
      setErr(authErrorMessage(e, t.common.authError));
      setTimeout(()=> { setSubmitting(false); setLoading(false); }, 1000);
      return;
    }
    setTimeout(()=> { setSubmitting(false); setLoading(false); }, 1000);
  }

  const blockedMessage = !installChecked || checking ? '' : inviteToken ? '' :
    errorCode === 'install_claimed' ? (install?.refusal_message || ts.closedBody) :
    errorCode === 'signup_disabled' ? (install?.disabled_message || ts.closedDisabledBody) :
    install && !install.signup_open
      ? (install.signup_mode === 'disabled' ? ts.closedDisabledBody : ts.closedBody)
      : '';

  if (checking || !installChecked) {
    return (
      <div className="flex min-h-dvh items-center justify-center px-4">
        <div className="flex flex-col items-center gap-3">
          <div className="h-6 w-6 animate-spin motion-reduce:animate-none rounded-full border-2 border-muted-foreground/30 border-t-primary" aria-label={ts.loadingAria} />
          <p className="text-sm text-muted-foreground">{t.common.state.loading}</p>
        </div>
      </div>
    );
  }

  if (blockedMessage) {
    return (
      <div className="grid min-h-dvh place-items-center bg-background px-4 py-10">
        <div className="w-full max-w-md rounded-xl border bg-card p-6 shadow-sm sm:p-8">
          <h1 className="text-2xl font-semibold leading-tight tracking-tight">{ts.closedTitle}</h1>
          <p className="mt-3 text-sm leading-relaxed text-muted-foreground">{blockedMessage}</p>
          {install?.business_name && (
            <p className="mt-3 text-sm font-medium">{install.business_name}</p>
          )}
          <div className="mt-6 space-y-3">
            <Link href="/login" className="block text-sm font-medium text-primary hover:underline">{ts.haveAccount}</Link>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="grid min-h-dvh lg:grid-cols-2">
      <a href="#username" className="sr-only focus:not-sr-only focus:absolute focus:left-4 focus:top-4 focus:z-50 focus:rounded-md focus:bg-white focus:px-4 focus:py-2 focus:text-sm focus:font-medium focus:text-primary">
        {ts.skipToForm}
      </a>
      <AuthAside
        ariaLabel={ts.asideLabel}
        tagline={t.auth.brand.tagline}
        headline={ts.headline}
        features={ts.features}
      />

      <main className="flex min-h-dvh bg-background px-4 py-8 sm:px-8 sm:py-12">
        {/* OPS-05: kartu putih radius 16 + padding 24/32; field dan CTA 44px. */}
        <div className="m-auto w-full max-w-md">
          <div className="lg:hidden">
            <AuthBrand />
          </div>
          <div className="rounded-xl border bg-card p-6 shadow-sm sm:p-8">
            <h1 className="text-2xl font-semibold leading-tight tracking-tight">{ts.title}</h1>
            <p className="mt-2 text-sm leading-relaxed text-muted-foreground">{ts.subtitle}</p>
            {inviteToken ? (
              <p className="mt-3 rounded-md border border-primary/30 bg-primary/5 px-3 py-2 text-sm text-foreground">{ts.inviteNote}</p>
            ) : install?.claimed && install.signup_mode === 'staff' ? (
              <p className="mt-3 rounded-md border bg-muted/40 px-3 py-2 text-sm text-foreground">{ts.staffNote}</p>
            ) : null}
            {GOOGLE_OAUTH_ENABLED && (
              <div className="mt-6 space-y-5">
                <AuthSocialButtons mode="signup" />
              </div>
            )}
            <form onSubmit={onSubmit} noValidate className="space-y-5">
              <div className="space-y-2.5">
                <Label htmlFor="username">{ts.nameLabel} <span className="text-destructive" aria-hidden>*</span></Label>
                <Input id="username" className="h-11" type="text" value={username} onChange={e=>{ setUsername(e.target.value); setFieldErrs(p => ({ ...p, username: undefined })); }} aria-invalid={!!fieldErrs.username} aria-describedby={fieldErrs.username ? 'username-err' : undefined} placeholder={ts.namePlaceholder} autoComplete="name" />
                {fieldErrs.username ? <FieldError id="username-err">{fieldErrs.username}</FieldError> : null}
              </div>
              <div className="space-y-2.5">
                <Label htmlFor="email">{ts.emailLabel} <span className="text-destructive" aria-hidden>*</span></Label>
                <Input id="email" className="h-11" type="email" value={email} onChange={e=>{ setEmail(e.target.value); setFieldErrs(p => ({ ...p, email: undefined })); }} aria-invalid={!!fieldErrs.email} aria-describedby={fieldErrs.email ? 'email-err' : undefined} placeholder={ts.emailPlaceholder} autoComplete="email" />
                {fieldErrs.email ? <FieldError id="email-err">{fieldErrs.email}</FieldError> : null}
                <p className="text-xs leading-relaxed text-muted-foreground">{ts.emailHint}</p>
              </div>
              <div className="space-y-2.5">
                <Label htmlFor="password">{ts.passwordLabel} <span className="text-destructive" aria-hidden>*</span></Label>
                <Input id="password" className="h-11" type="password" value={password} onChange={e=>{ setPassword(e.target.value); setFieldErrs(p => ({ ...p, password: undefined })); }} aria-invalid={!!fieldErrs.password} aria-describedby={fieldErrs.password ? 'password-err' : undefined} minLength={8} placeholder={ts.passwordPlaceholder} autoComplete="new-password" />
                {fieldErrs.password ? <FieldError id="password-err">{fieldErrs.password}</FieldError> : null}
              </div>
              {err && <p role="alert" className="flex items-start gap-2 text-sm text-destructive"><CircleAlert className="mt-0.5 h-4 w-4 shrink-0" aria-hidden /><span>{err}</span></p>}
              {msg && <p role="status" className="flex items-start gap-2 text-sm text-primary"><Check className="mt-0.5 h-4 w-4 shrink-0" aria-hidden /><span>{msg}</span></p>}
              <Button type="submit" className="h-11 w-full text-sm font-semibold" disabled={loading || submitting}>{loading ? ts.processing : ts.submit}</Button>
              <p className="flex min-h-[44px] items-center justify-center text-sm"><Link href="/login" className="font-medium text-primary hover:underline">{ts.haveAccount}</Link></p>
            </form>
          </div>
        </div>
      </main>
    </div>
  );
}

export default function SignupPage() {
  const { t } = useT();
  return (
    <Suspense fallback={
      <div className="flex min-h-dvh items-center justify-center px-4"><div className="flex flex-col items-center gap-3"><div className="h-6 w-6 animate-spin motion-reduce:animate-none rounded-full border-2 border-muted-foreground/30 border-t-primary" aria-label={t.auth.signup.loadingAria} /><p className="text-sm text-muted-foreground">{t.common.state.loading}</p></div></div>
    }>
      <SignupInner />
    </Suspense>
  );
}
