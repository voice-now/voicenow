'use client';
import { useEffect, useState } from 'react';
import Link from 'next/link';
import { CircleAlert, Check } from 'lucide-react';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Button } from '@/components/ui/button';
import { AuthBrand } from '@/components/auth/auth-brand';
import { focusFirstField, FieldError } from '@/components/ui/field-error';
import { getSupabase } from '@/lib/supabase';
import { useT } from '@/lib/i18n/use-t';
import { authErrorMessage } from '@/lib/i18n/errors';

// LR-11/D3: halaman tujuan tautan recovery dari email. supabase-js memproses token
// di URL hash saat client init (detectSessionInUrl) → lanjut updateUser({password}).
export default function ResetPasswordPage() {
  const { t } = useT();
  const tr = t.auth.reset;
  const [checking, setChecking] = useState(true);
  const [recovered, setRecovered] = useState(false);
  const [password, setPassword] = useState('');
  const [done, setDone] = useState(false);
  const [err, setErr] = useState('');
  const [loading, setLoading] = useState(false);
  // FORM-UX: error per-field.
  const [passwordErr, setPasswordErr] = useState('');

  function validateFields(): boolean {
    let invalid = '';
    if (!password) invalid = t.common.formErrors.fieldRequired;
    else if (password.length < 8) invalid = t.common.formErrors.passwordShort;
    setPasswordErr(invalid);
    if (invalid) focusFirstField(['password']);
    return !invalid;
  }

  useEffect(() => {
    let alive = true;
    (async () => {
      try {
        // beri supabase-js waktu memproses hash recovery lalu cek sesi
        for (let i = 0; i < 10 && alive; i++) {
          const { data } = await getSupabase().auth.getSession();
          if (data.session) { setRecovered(true); break; }
          await new Promise(r => setTimeout(r, 300));
        }
      } finally {
        if (alive) setChecking(false);
      }
    })();
    return () => { alive = false; };
  }, []);

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    setErr('');
    if (!validateFields()) return;
    setLoading(true);
    try {
      const { error } = await getSupabase().auth.updateUser({ password });
      if (error) throw error;
      setDone(true);
    } catch (e: unknown) {
      setErr(authErrorMessage(e, t.common.authError));
    } finally { setLoading(false); }
  }

  return (
    <div className="flex min-h-screen items-center justify-center bg-background px-4 py-12">
      <div className="w-full max-w-md">
        <AuthBrand />
        <h1 className="text-2xl font-bold tracking-tight">{tr.title}</h1>
        {checking ? (
          <p className="mt-3 text-sm text-muted-foreground" data-testid="reset-checking">{tr.checking}</p>
        ) : done ? (
          <div className="mt-6 space-y-4" data-testid="reset-done">
            <p className="flex items-start gap-2 rounded-xl border border-emerald-200 bg-emerald-50 px-3 py-2.5 text-sm text-emerald-900">
              <Check className="mt-0.5 h-4 w-4 shrink-0" aria-hidden />
              <span>{tr.done}</span>
            </p>
            <Link href="/login" className="inline-block min-h-[44px] text-sm text-primary hover:underline focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2">{tr.signInNow}</Link>
          </div>
        ) : !recovered ? (
          <div className="mt-6 space-y-4" data-testid="reset-invalid">
            <p role="alert" className="text-sm text-destructive">
              {tr.invalid}
            </p>
            <Link href="/forgot-password" className="inline-block min-h-[44px] text-sm text-primary hover:underline">{tr.requestNew}</Link>
          </div>
        ) : (
          <form onSubmit={onSubmit} noValidate className="mt-6 space-y-4" data-testid="reset-form">
            <div className="space-y-2">
              <Label htmlFor="password">{tr.passwordLabel} <span className="text-destructive" aria-hidden>*</span></Label>
              <Input id="password" type="password" value={password} onChange={e=>{ setPassword(e.target.value); if (passwordErr) setPasswordErr(''); }} aria-invalid={!!passwordErr} aria-describedby={passwordErr ? 'password-err' : undefined} minLength={8} placeholder={tr.passwordPlaceholder} autoComplete="new-password" />
              {passwordErr ? <FieldError id="password-err">{passwordErr}</FieldError> : null}
            </div>
            {err && <p role="alert" className="flex items-start gap-2 text-sm text-destructive"><CircleAlert className="mt-0.5 h-4 w-4 shrink-0" aria-hidden /><span>{err}</span></p>}
            <Button type="submit" size="lg" className="min-h-[44px] w-full" disabled={loading}>
              {loading ? tr.processing : tr.submit}
            </Button>
          </form>
        )}
      </div>
    </div>
  );
}
