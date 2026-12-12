'use client';
import { useState } from 'react';
import { useRouter } from 'next/navigation';
import Link from 'next/link';
import { ChevronDown, CircleAlert } from 'lucide-react';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Alert, AlertDescription } from '@/components/ui/alert';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Button } from '@/components/ui/button';
import { AuthAside, AuthBrand, AuthSocialButtons, GOOGLE_OAUTH_ENABLED } from '@/components/auth/auth-brand';
import { AuthBackdrop } from '@/components/auth/auth-backdrop';
import { AuthStepLine } from '@/components/auth/step-line';
import {
  FirstRunBanner,
  FirstRunBannerSlot,
  InstallChecks,
  shouldShowFirstRun,
  type InstallFacts,
} from '@/components/onboarding/first-run-banner';
import { focusFirstField, FieldError } from '@/components/ui/field-error';
import { getSupabase } from '@/lib/supabase';
import { useReverseAuthGate } from '@/components/auth/auth-gate';
import { useT } from '@/lib/i18n/use-t';
import { authErrorMessage } from '@/lib/i18n/errors';
import { resolvePostAuthPath } from '@/lib/post-auth-routing';
import { cn } from '@/lib/utils';

// Layar masuk. Alur auth identik dengan sebelumnya (signInWithPassword →
// resolvePostAuthPath); yang berubah hanya komposisinya.
//
// Dua keadaan, satu sistem:
// - instalasi belum punya pemilik → kolom kiri menjelaskan instalasi ini
//   (tiga pemeriksaan nyata dari mesin), kartu kanan memimpin dengan
//   "Start the setup"; masuk email jadi jalur kedua di kartu yang sama.
// - instalasi sudah punya pemilik → split panel --brand-strong + kartu masuk.
// Di bawah lg keduanya menjadi satu kolom: baris brand, ringkasan, lalu kartu.

const SKIP_LINK =
  'sr-only focus:not-sr-only focus:absolute focus:left-4 focus:top-4 focus:z-50 focus:rounded-md focus:border focus:border-border focus:bg-card focus:px-4 focus:py-2 focus:text-sm focus:font-medium focus:text-foreground';

export default function LoginPage() {
  return <FirstRunBannerSlot>{(install) => <LoginScreen install={install} />}</FirstRunBannerSlot>;
}

function LoginScreen({ install }: { install: InstallFacts }) {
  const router = useRouter();
  const { t } = useT();
  const tl = t.auth.login;
  const checking = useReverseAuthGate();
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [err, setErr] = useState('');
  const [loading, setLoading] = useState(false);
  // First-run only: the email path is the second route in this card, so it
  // stays collapsed until asked for. The claimed screen keeps it expanded.
  const [signInOpen, setSignInOpen] = useState(false);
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

  if (checking || !install.checked) {
    return (
      <div className="flex min-h-dvh items-center justify-center px-4">
        <div className="flex flex-col items-center gap-3">
          <div className="h-6 w-6 animate-spin rounded-full border-2 border-muted-foreground/30 border-t-primary motion-reduce:animate-none" aria-hidden />
          <p className="text-sm text-muted-foreground" role="status">{t.common.state.loading}</p>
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
    } finally {
      setLoading(false);
    }
  }

  const firstRun = shouldShowFirstRun(install.state);
  const firstRunCopy = tl.firstRun;

  const signIn = (
    <SignInBlock
      email={email}
      password={password}
      err={err}
      loading={loading}
      fieldErrs={fieldErrs}
      firstRun={firstRun}
      onEmail={(value) => {
        setEmail(value);
        setFieldErrs((p) => ({ ...p, email: undefined }));
      }}
      onPassword={(value) => {
        setPassword(value);
        setFieldErrs((p) => ({ ...p, password: undefined }));
      }}
      onSubmit={onSubmit}
    />
  );

  return (
    <>
      <a href={firstRun ? '#sign-in-toggle' : '#email'} className={SKIP_LINK}>
        {tl.skipToForm}
      </a>

      {firstRun ? (
        <div className="relative isolate min-h-dvh bg-background">
          <AuthBackdrop />
          <div className="relative z-10 mx-auto flex min-h-dvh w-full max-w-[1120px] flex-col px-5 py-6 sm:px-8 sm:py-8 lg:px-12 lg:py-10">
            <header className="shrink-0">
              <AuthBrand />
            </header>

            <div className="my-auto py-8 sm:py-10">
              <div className="grid grid-cols-1 gap-x-12 gap-y-8 md:grid-cols-[minmax(0,1fr)_minmax(0,24rem)] md:items-start lg:grid-cols-[minmax(0,1fr)_minmax(0,27rem)] lg:gap-x-16">
                <div className="min-w-0 md:col-span-2">
                  <h1 className="max-w-[38rem] text-pretty break-words text-[1.625rem] font-medium leading-[1.15] tracking-tight text-foreground sm:text-[1.75rem]">
                    {firstRunCopy.lead}
                  </h1>
                  <AuthStepLine label={t.auth.step.label} trail={t.auth.step.trail} className="mt-3" />
                </div>

                <div className="min-w-0">
                  <InstallChecks state={install.state} containers={install.containers} />
                </div>

                <main className="min-w-0">
                  <Card className="vn-auth-card shadow-sm">
                    <CardContent className="p-6 sm:p-7">
                      <FirstRunBanner state={install.state} containers={install.containers} showChecks={false}>
                        <div className="mt-6 border-t border-border">
                          <button
                            type="button"
                            id="sign-in-toggle"
                            aria-expanded={signInOpen}
                            aria-controls="sign-in-panel"
                            onClick={() => setSignInOpen((open) => !open)}
                            className="flex min-h-[44px] w-full items-center justify-between gap-3 text-left text-sm font-medium text-foreground"
                          >
                            <span>{firstRunCopy.signInHeading}</span>
                            <ChevronDown
                              className={cn(
                                'h-4 w-4 shrink-0 text-muted-foreground transition-transform motion-reduce:transition-none',
                                signInOpen && 'rotate-180',
                              )}
                              aria-hidden
                            />
                          </button>
                          <div id="sign-in-panel" hidden={!signInOpen} className="pb-1">
                            <p className="mb-4 text-sm leading-relaxed text-muted-foreground">{firstRunCopy.signInLead}</p>
                            {GOOGLE_OAUTH_ENABLED && (
                              <div className="mb-5">
                                <AuthSocialButtons mode="login" />
                              </div>
                            )}
                            {signIn}
                          </div>
                        </div>
                      </FirstRunBanner>
                    </CardContent>
                  </Card>
                </main>
              </div>
            </div>

            <p className="shrink-0 text-xs text-muted-foreground">{firstRunCopy.footnote}</p>
          </div>
        </div>
      ) : (
        <div className="relative isolate grid min-h-dvh lg:grid-cols-2">
          <AuthBackdrop />
          <AuthAside
            ariaLabel={tl.asideLabel}
            tagline={t.auth.brand.tagline}
            headline={tl.asideHeadline}
            features={tl.features}
            footnote={tl.trust}
          />

          <main className="relative z-10 flex min-h-dvh bg-transparent px-4 py-8 sm:px-8 sm:py-12">
            <div className="m-auto w-full max-w-none lg:max-w-[460px]">
              <div className="mb-8 lg:hidden">
                <AuthBrand />
              </div>
              <Card className="vn-auth-card shadow-sm">
                <CardHeader className="p-6 pb-0 sm:p-8 sm:pb-0">
                  <CardTitle role="heading" aria-level={1} className="break-words text-pretty text-2xl font-medium leading-tight tracking-tight">
                    {tl.title}
                  </CardTitle>
                  <CardDescription className="pt-2 leading-relaxed">{tl.subtitle}</CardDescription>
                </CardHeader>
                <CardContent className="p-6 pt-5 sm:p-8 sm:pt-5">
                  {GOOGLE_OAUTH_ENABLED && (
                    <div className="mb-5">
                      <AuthSocialButtons mode="login" />
                    </div>
                  )}
                  {signIn}
                </CardContent>
              </Card>
            </div>
          </main>
        </div>
      )}
    </>
  );
}

/**
 * The email path. `firstRun` demotes it to the secondary route in the same
 * card: outline submit, no duplicate signup link (the claim action sits right
 * above it), and no second page heading.
 */
function SignInBlock({
  email,
  password,
  err,
  loading,
  fieldErrs,
  firstRun,
  onEmail,
  onPassword,
  onSubmit,
}: {
  email: string;
  password: string;
  err: string;
  loading: boolean;
  fieldErrs: { email?: string; password?: string };
  firstRun: boolean;
  onEmail: (value: string) => void;
  onPassword: (value: string) => void;
  onSubmit: (e: React.FormEvent) => void;
}) {
  const { t } = useT();
  const tl = t.auth.login;

  return (
    <form onSubmit={onSubmit} noValidate className="space-y-5">
        <div className="space-y-2">
          <Label htmlFor="email">
            {tl.emailLabel} <span className="text-destructive" aria-hidden>*</span>
          </Label>
          <Input
            id="email"
            className="h-11"
            type="email"
            value={email}
            onChange={(e) => onEmail(e.target.value)}
            aria-invalid={!!fieldErrs.email}
            aria-describedby={fieldErrs.email ? 'email-err' : undefined}
            placeholder={tl.emailPlaceholder}
            autoComplete="email"
          />
          {fieldErrs.email ? <FieldError id="email-err">{fieldErrs.email}</FieldError> : null}
        </div>
        <div className="space-y-2">
          <Label htmlFor="password">
            {tl.passwordLabel} <span className="text-destructive" aria-hidden>*</span>
          </Label>
          <Input
            id="password"
            className="h-11"
            type="password"
            value={password}
            onChange={(e) => onPassword(e.target.value)}
            aria-invalid={!!fieldErrs.password}
            aria-describedby={fieldErrs.password ? 'password-err' : undefined}
            placeholder="••••••••"
            autoComplete="current-password"
          />
          {fieldErrs.password ? <FieldError id="password-err">{fieldErrs.password}</FieldError> : null}
        </div>
        {err && (
          <Alert variant="destructive">
            <CircleAlert className="h-4 w-4" aria-hidden />
            <AlertDescription>{err}</AlertDescription>
          </Alert>
        )}
        <Button
          type="submit"
          variant={firstRun ? 'outline' : 'default'}
          className={firstRun ? 'h-11 w-full bg-transparent' : 'h-11 w-full'}
          disabled={loading}
          loading={loading}
        >
          {loading ? tl.processing : tl.submit}
        </Button>
        <div className="flex min-h-[44px] flex-wrap items-center justify-center gap-x-5 gap-y-1 text-sm">
          <Link href="/forgot-password" className="font-medium text-foreground underline decoration-border underline-offset-4 hover:decoration-foreground" data-testid="forgot-password-link">
            {tl.forgot}
          </Link>
          {firstRun ? null : (
            <Link href="/signup" className="font-medium text-foreground underline decoration-border underline-offset-4 hover:decoration-foreground">
              {tl.noAccount}
            </Link>
          )}
          {firstRun ? null : (
            <button
              type="button"
              onClick={async () => {
                await getSupabase().auth.signOut({ scope: 'local' });
                location.reload();
              }}
              className="min-h-[44px] text-muted-foreground underline-offset-4 hover:text-foreground hover:underline"
            >
              {t.common.shell.logout}
            </button>
          )}
        </div>
    </form>
  );
}
