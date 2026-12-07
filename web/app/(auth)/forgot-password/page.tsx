'use client';
import { useState } from 'react';
import Link from 'next/link';
import { AudioWaveform, CircleAlert, MailCheck } from 'lucide-react';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Button } from '@/components/ui/button';
import { AuthBrand } from '@/components/auth/auth-brand';
import { focusFirstField, FieldError } from '@/components/ui/field-error';
import { getSupabase } from '@/lib/supabase';
import { useT } from '@/lib/i18n/use-t';
import { authErrorMessage } from '@/lib/i18n/errors';

// LR-11/D3: alur lupa password — resetPasswordForEmail kirim link recovery;
// link mendarat di /reset-password (redirectTo origin ini).
export default function ForgotPasswordPage() {
  const { t } = useT();
  const tf = t.auth.forgot;
  const [email, setEmail] = useState('');
  const [sent, setSent] = useState(false);
  const [err, setErr] = useState('');
  const [loading, setLoading] = useState(false);
  // FORM-UX: error per-field.
  const [emailErr, setEmailErr] = useState('');

  function validateFields(): boolean {
    let invalid = '';
    if (!email.trim()) invalid = t.common.formErrors.fieldRequired;
    else if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email.trim())) invalid = t.common.formErrors.invalidEmail;
    setEmailErr(invalid);
    if (invalid) focusFirstField(['email']);
    return !invalid;
  }

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    setErr('');
    if (!validateFields()) return;
    setLoading(true);
    try {
      const redirectTo = `${window.location.origin}/reset-password`;
      const { error } = await getSupabase().auth.resetPasswordForEmail(email, { redirectTo });
      if (error) throw error;
      setSent(true);
    } catch (e: unknown) {
      setErr(authErrorMessage(e, t.common.authError));
    } finally { setLoading(false); }
  }

  return (
    <div className="flex min-h-screen items-center justify-center bg-background px-4 py-12">
      <div className="w-full max-w-md">
        <AuthBrand />
        <h1 className="text-2xl font-bold tracking-tight">{tf.title}</h1>
        <p className="mt-1.5 text-sm text-muted-foreground">
          {tf.subtitle}
        </p>
        {sent ? (
          <div className="mt-6 space-y-4" data-testid="reset-email-sent">
            <p className="flex items-start gap-2 rounded-xl border border-emerald-200 bg-emerald-50 px-3 py-2.5 text-sm text-emerald-900">
              <MailCheck className="mt-0.5 h-4 w-4 shrink-0" aria-hidden />
              <span>{tf.sentBefore}<strong>{email}</strong>{tf.sentAfter}</span>
            </p>
            <Link href="/login" className="inline-block min-h-[44px] text-sm text-primary hover:underline focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2">{tf.backToLogin}</Link>
          </div>
        ) : (
          <form onSubmit={onSubmit} noValidate className="mt-6 space-y-4">
            <div className="space-y-2">
              <Label htmlFor="email">{tf.emailLabel} <span className="text-destructive" aria-hidden>*</span></Label>
              <Input id="email" type="email" value={email} onChange={e=>{ setEmail(e.target.value); if (emailErr) setEmailErr(''); }} aria-invalid={!!emailErr} aria-describedby={emailErr ? 'email-err' : undefined} placeholder={tf.emailPlaceholder} autoComplete="email" />
              {emailErr ? <FieldError id="email-err">{emailErr}</FieldError> : null}
            </div>
            {err && <p role="alert" className="flex items-start gap-2 text-sm text-destructive"><CircleAlert className="mt-0.5 h-4 w-4 shrink-0" aria-hidden /><span>{err}</span></p>}
            <Button type="submit" size="lg" className="min-h-[44px] w-full" disabled={loading}>
              {loading ? tf.processing : tf.submit}
            </Button>
            <div className="flex min-h-[44px] items-center justify-center text-sm">
              <Link href="/login" className="text-primary hover:underline">{tf.backToLogin}</Link>
            </div>
          </form>
        )}
      </div>
    </div>
  );
}
