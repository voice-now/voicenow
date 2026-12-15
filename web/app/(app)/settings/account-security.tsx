'use client';

import { useEffect, useState } from 'react';
import { useRouter } from 'next/navigation';
import type { User } from '@supabase/supabase-js';
import { KeyRound, LogOut, ShieldCheck } from 'lucide-react';
import { toast } from 'sonner';
import { Button } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog';
import { Input } from '@/components/ui/input';
import { FieldError, focusFirstField } from '@/components/ui/field-error';
import { SectionHead } from '@/components/vn/section-head';
import { apiFetch } from '@/lib/api';
import { getSupabase } from '@/lib/supabase';
import { useT } from '@/lib/i18n/use-t';
import type { CommonDict } from '@/lib/i18n/dictionaries/common.id';

type Field = 'current' | 'next' | 'confirm';
type Problem = 'required' | 'short' | 'same' | 'mismatch';
const FIELDS: Field[] = ['current', 'next', 'confirm'];
const EMPTY: Record<Field, string> = { current: '', next: '', confirm: '' };

/** Same rules as /reset-password (min 8) plus: new differs from current, confirm matches new. */
export function passwordProblems(v: Record<Field, string>): Partial<Record<Field, Problem>> {
  const out: Partial<Record<Field, Problem>> = {};
  if (!v.current) out.current = 'required';
  if (!v.next) out.next = 'required';
  else if (v.next.length < 8) out.next = 'short';
  else if (v.next === v.current) out.next = 'same';
  if (!v.confirm) out.confirm = 'required';
  else if (v.confirm !== v.next) out.confirm = 'mismatch';
  return out;
}

/** OAuth-only accounts (signInWithOAuth, see components/auth/auth-brand.tsx) have no password to change. */
export function signInMethods(user: Pick<User, 'app_metadata' | 'identities'> | null | undefined) {
  const providers = new Set<string>();
  const meta = user?.app_metadata ?? {};
  if (typeof meta.provider === 'string') providers.add(meta.provider);
  if (Array.isArray(meta.providers)) for (const p of meta.providers) if (typeof p === 'string') providers.add(p);
  for (const i of user?.identities ?? []) providers.add(i.provider);
  const oauth = [...providers].filter((p) => p !== 'email' && p !== 'phone');
  // Unknown method → offer the form; verifying the current password still guards it.
  return { password: providers.has('email') || oauth.length === 0, oauth };
}

export type AuthFailure = 'wrongCurrent' | 'weak' | 'same' | 'rateLimited' | 'session' | 'network' | 'server' | 'generic';

/** Supabase auth error → kind. The UI shows only its own copy per kind, never the raw message. */
export function authFailure(e: unknown): AuthFailure {
  const { code, status, name } = (e ?? {}) as { code?: string; status?: number; name?: string };
  if (code === 'invalid_credentials' || code === 'invalid_grant') return 'wrongCurrent';
  if (code === 'weak_password' || name === 'AuthWeakPasswordError') return 'weak';
  if (code === 'same_password') return 'same';
  if (status === 429 || code === 'over_request_rate_limit' || code === 'over_email_send_rate_limit') return 'rateLimited';
  if (status === 401 || code === 'session_not_found' || code === 'reauthentication_needed' || name === 'AuthSessionMissingError') return 'session';
  if (status === 0) return 'network'; // auth-js wraps fetch failures as AuthRetryableFetchError(status 0)
  if (typeof status === 'number' && status >= 500) return 'server';
  return 'generic';
}

function failText(kind: AuthFailure, c: CommonDict): string {
  if (kind === 'rateLimited') return c.authError.rateLimited;
  if (kind === 'session') return c.httpError.unauthorized;
  if (kind === 'network') return c.httpError.network;
  if (kind === 'server') return c.httpError.server;
  return c.authError.generic;
}

/** Best-effort audit (POST /api/audit/client-event). Never throws and never holds the user up for long. */
function logClientEvent(action: 'account.password_changed' | 'account.signed_out_all'): Promise<void> {
  const sent = apiFetch('/api/audit/client-event', { method: 'POST', body: JSON.stringify({ action, rows: 0 }) }).then(() => {}, () => {});
  // ponytail: fixed 3 s cap; raise it only if audit rows go missing on slow networks.
  return Promise.race([sent, new Promise<void>((resolve) => setTimeout(resolve, 3000))]);
}

const providerName = (p: string) => (p === 'google' ? 'Google' : p.charAt(0).toUpperCase() + p.slice(1));

/** Change password + sign out everywhere. Applies immediately; never part of the "Simpan pengaturan" draft. */
export function AccountSecurity() {
  const { t } = useT();
  const s = t.account.settings.security;
  const [user, setUser] = useState<User | null | undefined>(undefined);

  useEffect(() => {
    let alive = true;
    (async () => {
      try {
        const { data } = await getSupabase().auth.getSession();
        if (alive) setUser(data.session?.user ?? null);
      } catch {
        if (alive) setUser(null);
      }
    })();
    return () => { alive = false; };
  }, []);

  const methods = signInMethods(user);

  return (
    <Card className="shadow-none" data-testid="account-security">
      <CardContent className="p-5 xl:p-6">
        <SectionHead icon={ShieldCheck} title={s.title} className="mb-4" />
        <section aria-labelledby="sec-password-title" className="space-y-3">
          <h3 id="sec-password-title" className="flex items-center gap-2 text-sm font-semibold">
            <KeyRound className="size-4 text-muted-foreground" aria-hidden />
            {s.password.title}
          </h3>
          {user === undefined ? (
            <p role="status" className="text-[13px] text-muted-foreground">{t.common.state.loading}</p>
          ) : user === null ? (
            <p role="alert" className="text-[13px] text-destructive">{s.sessionError}</p>
          ) : methods.password ? (
            <PasswordForm email={user.email ?? ''} />
          ) : (
            <p className="text-[13px] leading-5 text-muted-foreground" data-testid="password-oauth-only">
              {s.password.oauthOnly.split('{provider}').join(methods.oauth.map(providerName).join(', '))}
            </p>
          )}
        </section>
        <div className="my-4 border-t" />
        <SignOutEverywhere />
      </CardContent>
    </Card>
  );
}

function PasswordForm({ email }: { email: string }) {
  const { t } = useT();
  const p = t.account.settings.security.password;
  const [values, setValues] = useState(EMPTY);
  const [errors, setErrors] = useState<Partial<Record<Field, string>>>({});
  const [formError, setFormError] = useState('');
  const [busy, setBusy] = useState(false);
  const label: Record<Field, string> = { current: p.current, next: p.next, confirm: p.confirm };
  const problemText: Record<Problem, string> = {
    required: t.common.formErrors.fieldRequired,
    short: t.common.formErrors.passwordShort,
    same: t.common.authError.samePassword,
    mismatch: p.mismatch,
  };

  function fieldError(field: Field, message: string) {
    setErrors({ [field]: message });
    focusFirstField([`sec-${field}`]);
  }

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (busy) return;
    setFormError('');
    const problems = passwordProblems(values);
    const invalid = FIELDS.filter((f) => problems[f]);
    setErrors(Object.fromEntries(invalid.map((f) => [f, problemText[problems[f]!]])));
    if (invalid.length) {
      focusFirstField(invalid.map((f) => `sec-${f}`));
      return;
    }
    setBusy(true);
    try {
      const auth = getSupabase().auth;
      // 1. Verify the current password (this also gives this browser a fresh session).
      const verify = await auth.signInWithPassword({ email, password: values.current });
      if (verify.error) {
        const kind = authFailure(verify.error);
        // Older auth servers answer a wrong password with a bare 400 and no error code.
        if (kind === 'wrongCurrent' || (kind === 'generic' && verify.error.status === 400 && !verify.error.code)) fieldError('current', p.wrongCurrent);
        else setFormError(failText(kind, t.common));
        return;
      }
      // 2. Set the new password.
      const update = await auth.updateUser({ password: values.next });
      if (update.error) {
        const kind = authFailure(update.error);
        if (kind === 'weak') fieldError('next', p.weak);
        else if (kind === 'same') fieldError('next', t.common.authError.samePassword);
        else setFormError(failText(kind, t.common));
        return;
      }
      // 3. Audit, best-effort; this session stays valid, so no need to wait for it.
      void logClientEvent('account.password_changed');
      // 4. End every other session. The password is already changed, so a failure here only changes the message.
      const others = await auth.signOut({ scope: 'others' }).catch(() => ({ error: true }));
      setValues(EMPTY);
      if (others.error) toast.warning(p.doneOthersFailed);
      else toast.success(p.done, { description: p.doneDesc });
    } catch (err) {
      setFormError(failText(authFailure(err), t.common));
    } finally {
      setBusy(false);
    }
  }

  return (
    <form noValidate onSubmit={onSubmit} className="min-w-0 space-y-3" data-testid="password-form" aria-busy={busy}>
      {/* Lets password managers update the saved login for this account. */}
      <input type="email" name="username" autoComplete="username" value={email} readOnly hidden />
      <div className="grid gap-3 lg:grid-cols-3">
        {FIELDS.map((f) => {
          const describedBy = [f === 'next' ? 'sec-next-help' : '', errors[f] ? `sec-${f}-err` : ''].filter(Boolean).join(' ');
          return (
            <div key={f} className="space-y-1.5">
              <label htmlFor={`sec-${f}`} className="block text-xs font-medium text-muted-foreground">{label[f]}</label>
              <Input
                id={`sec-${f}`}
                type="password"
                className="h-11 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2"
                // readOnly, not disabled: a disabled field cannot take focus when an error lands on it.
                readOnly={busy}
                value={values[f]}
                autoComplete={f === 'current' ? 'current-password' : 'new-password'}
                aria-invalid={!!errors[f]}
                aria-describedby={describedBy || undefined}
                onChange={(e) => {
                  const value = e.target.value;
                  setValues((v) => ({ ...v, [f]: value }));
                  if (errors[f]) setErrors((x) => ({ ...x, [f]: undefined }));
                }}
              />
              {f === 'next' ? <p id="sec-next-help" className="text-xs text-muted-foreground">{p.nextHelper}</p> : null}
              {errors[f] ? <FieldError id={`sec-${f}-err`}>{errors[f]}</FieldError> : null}
            </div>
          );
        })}
      </div>
      {formError ? <p role="alert" className="text-sm text-destructive">{formError}</p> : null}
      <Button type="submit" className="min-h-11" loading={busy}>{busy ? p.submitting : p.submit}</Button>
    </form>
  );
}

function SignOutEverywhere() {
  const { t } = useT();
  const so = t.account.settings.security.signOutAll;
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  async function confirm() {
    if (busy) return;
    setBusy(true);
    setError('');
    try {
      // Audit first: after sign-out this browser has no session left to send it with.
      await logClientEvent('account.signed_out_all');
      const { error: signOutError } = await getSupabase().auth.signOut({ scope: 'global' });
      if (signOutError) throw signOutError;
      router.replace('/login');
    } catch (e) {
      // supabase-js keeps the local session when the global sign-out call fails, so nothing changed.
      setError(`${so.failed} ${failText(authFailure(e), t.common)}`);
      setBusy(false);
    }
  }

  return (
    <section aria-labelledby="sec-signout-title" className="space-y-2">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h3 id="sec-signout-title" className="flex items-center gap-2 text-sm font-semibold">
          <LogOut className="size-4 text-muted-foreground" aria-hidden />
          {so.title}
        </h3>
        <Button variant="outline" className="min-h-10 shrink-0" onClick={() => setOpen(true)} data-testid="sign-out-all">
          {so.button}
        </Button>
      </div>
      <Dialog
        open={open}
        onOpenChange={(next) => {
          if (next || busy) return;
          setOpen(false);
          setError('');
        }}
      >
        <DialogContent>
          <DialogHeader>
            <DialogTitle>{so.dialogTitle}</DialogTitle>
            <DialogDescription className="sr-only">{so.dialogDesc}</DialogDescription>
          </DialogHeader>
          <p className="text-sm text-[hsl(var(--muted-foreground))]">{so.dialogDesc}</p>
          {error ? <p role="alert" className="mt-3 text-sm text-[hsl(var(--destructive))]">{error}</p> : null}
          <DialogFooter className="gap-2">
            <Button variant="outline" className="min-h-11" disabled={busy} onClick={() => { setOpen(false); setError(''); }}>
              {t.common.actions.cancel}
            </Button>
            <Button variant="destructive" className="min-h-11" loading={busy} onClick={() => void confirm()}>
              {so.confirm}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </section>
  );
}
