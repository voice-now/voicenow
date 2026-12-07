'use client';
import { TRIAL_D24 } from '@/lib/d24';
import { usePrelaunch } from '@/components/prelaunch-state';
import { Suspense, useEffect, useState } from 'react';
import { ComingSoon } from '@/components/marketing/prelaunch';
import { useRouter, useSearchParams } from 'next/navigation';
import Link from 'next/link';
import { Check, CircleAlert } from 'lucide-react';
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
import { signupVisit } from '@/lib/outreach-visit';
import { trackSignupCompleted } from '@/lib/analytics';

const VALID_PLANS = ['trial', 'starter', 'pro', 'business'] as const;
type Plan = typeof VALID_PLANS[number];

function isValidPlan(v: string | null): v is Plan {
  return !!v && (VALID_PLANS as readonly string[]).includes(v);
}

// UI-P02: register 3 field (docs16 v3) — profil bisnis pindah ke onboarding langkah 1.
function SignupInner() {
  const router = useRouter();
  const { t } = useT();
  const ts = t.auth.signup;
  const trialTerms = ts.trial.replace('{credits}', String(TRIAL_D24.credits)).replace('{days}', String(TRIAL_D24.days));
  const searchParams = useSearchParams();
  const checking = useReverseAuthGate();
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [username, setUsername] = useState('');
  const [err, setErr] = useState('');
  const [msg, setMsg] = useState('');
  const [loading, setLoading] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  // FORM-UX: error per-field (klik submit dengan field kosong/salah →
  // semua field bermasalah ditandai + fokus ke yang pertama).
  const [fieldErrs, setFieldErrs] = useState<{ username?: string; email?: string; password?: string }>({});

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

  // Marketing passes a display preference. Signup still starts the normal trial flow.
  useEffect(() => {
    const plan = searchParams.get('plan')?.toLowerCase() ?? null;
    if (!isValidPlan(plan)) return;
    const cycle = searchParams.get('cycle');
    try {
      localStorage.setItem('plan_intent', plan);
      if (plan !== 'trial' && (cycle === 'monthly' || cycle === 'annual')) {
        localStorage.setItem('plan_billing_cycle', cycle);
      } else {
        localStorage.removeItem('plan_billing_cycle');
      }
    } catch { /* Storage is optional for signup. */ }
  }, [searchParams]);

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (submitting) return;
    setErr(''); setMsg('');
    if (!validateFields()) return;
    setLoading(true); setSubmitting(true);
    try {
      const visit = signupVisit();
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
          data: { full_name: username, ...(visit ? { vn_outreach_visit: visit } : {}) },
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
      if (typeof window !== 'undefined') {
        localStorage.removeItem('onboarding_business_name');
        localStorage.removeItem('onboarding_business_address');
      }
      setMsg(ts.redirecting);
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

  if (checking) {
    return (
      <div className="flex min-h-dvh items-center justify-center px-4">
        <div className="flex flex-col items-center gap-3">
          <div className="h-6 w-6 animate-spin motion-reduce:animate-none rounded-full border-2 border-muted-foreground/30 border-t-primary" aria-label={ts.loadingAria} />
          <p className="text-sm text-muted-foreground">{t.common.state.loading}</p>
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
        footnote={trialTerms}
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
            <p className="mt-3 text-sm leading-relaxed text-muted-foreground lg:hidden">{trialTerms}</p>
            <div className="mt-6 space-y-5">
              <AuthSocialButtons mode="signup" />
            </div>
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
  const prelaunch = usePrelaunch();
  const { t } = useT();
  if (prelaunch) return <ComingSoon />;
  return (
    <Suspense fallback={
      <div className="flex min-h-dvh items-center justify-center px-4"><div className="flex flex-col items-center gap-3"><div className="h-6 w-6 animate-spin motion-reduce:animate-none rounded-full border-2 border-muted-foreground/30 border-t-primary" aria-label={t.auth.signup.loadingAria} /><p className="text-sm text-muted-foreground">{t.common.state.loading}</p></div></div>
    }>
      <SignupInner />
    </Suspense>
  );
}
