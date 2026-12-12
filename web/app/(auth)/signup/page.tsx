'use client';
import { Suspense, useEffect, useState } from 'react';
import { useRouter, useSearchParams } from 'next/navigation';
import Link from 'next/link';
import { Check, CircleAlert } from 'lucide-react';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Alert, AlertDescription } from '@/components/ui/alert';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Button } from '@/components/ui/button';
import { AuthAside, AuthBrand, AuthSocialButtons, GOOGLE_OAUTH_ENABLED } from '@/components/auth/auth-brand';
import { AuthBackdrop } from '@/components/auth/auth-backdrop';
import { AuthStepLine } from '@/components/auth/step-line';
import { shouldShowFirstRun } from '@/components/onboarding/first-run-banner';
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
//
// Shell yang sama dengan /login: panel brand kuat di kiri (lg), satu kartu aksi
// di kanan. State instalasi (tertutup / undangan / staf) memakai Card dan Alert
// yang sama, bukan div berbingkai buatan sendiri.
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
  const firstRun = shouldShowFirstRun(install);

  if (checking || !installChecked) {
    return (
      <div className="flex min-h-dvh items-center justify-center px-4">
        <div className="flex flex-col items-center gap-3">
          <div className="h-6 w-6 animate-spin rounded-full border-2 border-muted-foreground/30 border-t-primary motion-reduce:animate-none" aria-hidden />
          <p className="text-sm text-muted-foreground" role="status">{t.common.state.loading}</p>
        </div>
      </div>
    );
  }

  const aside = (
    <AuthAside
      ariaLabel={ts.asideLabel}
      tagline={t.auth.brand.tagline}
      headline={ts.headline}
      features={ts.features}
    />
  );

  if (blockedMessage) {
    return (
      <div className="relative isolate grid min-h-dvh lg:grid-cols-2">
        <AuthBackdrop />
        {aside}
        <main className="relative z-10 flex min-h-dvh bg-transparent px-4 py-8 sm:px-8 sm:py-12">
          <div className="m-auto w-full max-w-none lg:max-w-[460px]">
            <div className="mb-8 lg:hidden">
              <AuthBrand />
            </div>
            <Card className="vn-auth-card shadow-sm">
              <CardHeader className="p-6 pb-0 sm:p-8 sm:pb-0">
                <CardTitle role="heading" aria-level={1} className="break-words text-pretty text-2xl font-medium leading-tight tracking-tight">
                  {ts.closedTitle}
                </CardTitle>
                <CardDescription className="pt-2 leading-relaxed">{blockedMessage}</CardDescription>
              </CardHeader>
              <CardContent className="space-y-6 p-6 pt-6 sm:p-8 sm:pt-6">
                {install?.business_name ? (
                  <p className="text-sm font-medium text-foreground">{install.business_name}</p>
                ) : null}
                <Button asChild className="h-11 w-full">
                  <Link href="/login">{ts.haveAccount}</Link>
                </Button>
              </CardContent>
            </Card>
          </div>
        </main>
      </div>
    );
  }

  return (
    <div className="relative isolate grid min-h-dvh lg:grid-cols-2">
      <AuthBackdrop />
      <a href="#username" className="sr-only focus:not-sr-only focus:absolute focus:left-4 focus:top-4 focus:z-50 focus:rounded-md focus:border focus:border-border focus:bg-card focus:px-4 focus:py-2 focus:text-sm focus:font-medium focus:text-foreground">
        {ts.skipToForm}
      </a>
      {aside}

      <main className="relative z-10 flex min-h-dvh bg-transparent px-4 py-8 sm:px-8 sm:py-12">
        <div className="m-auto w-full max-w-none lg:max-w-[460px]">
          <div className="mb-8 lg:hidden">
            <AuthBrand />
          </div>
          {firstRun ? (
            <AuthStepLine label={t.auth.step.label} trail={t.auth.step.trail} className="mb-4" />
          ) : null}
          <Card className="vn-auth-card shadow-sm">
            <CardHeader className="p-6 pb-0 sm:p-8 sm:pb-0">
              <CardTitle role="heading" aria-level={1} className="break-words text-pretty text-2xl font-medium leading-tight tracking-tight">
                {ts.title}
              </CardTitle>
              <CardDescription className="pt-2 leading-relaxed">{ts.subtitle}</CardDescription>
            </CardHeader>
            <CardContent className="p-6 pt-5 sm:p-8 sm:pt-5">
              {inviteToken ? (
                <Alert className="mb-5 border-border bg-muted/40">
                  <AlertDescription className="text-sm leading-relaxed text-foreground">{ts.inviteNote}</AlertDescription>
                </Alert>
              ) : install?.claimed && install.signup_mode === 'staff' ? (
                <Alert className="mb-5 border-border bg-muted/40">
                  <AlertDescription className="text-sm leading-relaxed text-foreground">{ts.staffNote}</AlertDescription>
                </Alert>
              ) : null}
              {GOOGLE_OAUTH_ENABLED && (
                <div className="mb-5">
                  <AuthSocialButtons mode="signup" />
                </div>
              )}
              <form onSubmit={onSubmit} noValidate className="space-y-5">
                <div className="space-y-2">
                  <Label htmlFor="username">{ts.nameLabel} <span className="text-destructive" aria-hidden>*</span></Label>
                  <Input id="username" className="h-11" type="text" value={username} onChange={e=>{ setUsername(e.target.value); setFieldErrs(p => ({ ...p, username: undefined })); }} aria-invalid={!!fieldErrs.username} aria-describedby={fieldErrs.username ? 'username-err' : undefined} placeholder={ts.namePlaceholder} autoComplete="name" />
                  {fieldErrs.username ? <FieldError id="username-err">{fieldErrs.username}</FieldError> : null}
                </div>
                <div className="space-y-2">
                  <Label htmlFor="email">{ts.emailLabel} <span className="text-destructive" aria-hidden>*</span></Label>
                  <Input id="email" className="h-11" type="email" value={email} onChange={e=>{ setEmail(e.target.value); setFieldErrs(p => ({ ...p, email: undefined })); }} aria-invalid={!!fieldErrs.email} aria-describedby={fieldErrs.email ? 'email-err' : undefined} placeholder={ts.emailPlaceholder} autoComplete="email" />
                  {fieldErrs.email ? <FieldError id="email-err">{fieldErrs.email}</FieldError> : null}
                  <p className="text-xs leading-relaxed text-muted-foreground">{ts.emailHint}</p>
                </div>
                <div className="space-y-2">
                  <Label htmlFor="password">{ts.passwordLabel} <span className="text-destructive" aria-hidden>*</span></Label>
                  <Input id="password" className="h-11" type="password" value={password} onChange={e=>{ setPassword(e.target.value); setFieldErrs(p => ({ ...p, password: undefined })); }} aria-invalid={!!fieldErrs.password} aria-describedby={fieldErrs.password ? 'password-err' : undefined} minLength={8} placeholder={ts.passwordPlaceholder} autoComplete="new-password" />
                  {fieldErrs.password ? <FieldError id="password-err">{fieldErrs.password}</FieldError> : null}
                </div>
                {err && (
                  <Alert variant="destructive">
                    <CircleAlert className="h-4 w-4" aria-hidden />
                    <AlertDescription>{err}</AlertDescription>
                  </Alert>
                )}
                {msg && (
                  <p role="status" className="flex items-start gap-2 text-sm text-success">
                    <Check className="mt-0.5 h-4 w-4 shrink-0" aria-hidden />
                    <span>{msg}</span>
                  </p>
                )}
                <Button type="submit" className="h-11 w-full" disabled={loading || submitting} loading={loading}>
                  {loading ? ts.processing : ts.submit}
                </Button>
                <p className="flex min-h-[44px] items-center justify-center text-sm">
                  <Link href="/login" className="font-medium text-foreground underline decoration-border underline-offset-4 hover:decoration-foreground">{ts.haveAccount}</Link>
                </p>
              </form>
            </CardContent>
          </Card>
        </div>
      </main>
    </div>
  );
}

export default function SignupPage() {
  const { t } = useT();
  return (
    <Suspense fallback={
      <div className="flex min-h-dvh items-center justify-center px-4">
        <div className="flex flex-col items-center gap-3">
          <div className="h-6 w-6 animate-spin rounded-full border-2 border-muted-foreground/30 border-t-primary motion-reduce:animate-none" aria-hidden />
          <p className="text-sm text-muted-foreground" role="status">{t.common.state.loading}</p>
        </div>
      </div>
    }>
      <SignupInner />
    </Suspense>
  );
}
