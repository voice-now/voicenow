'use client';

import { useEffect, useState } from 'react';
import Link from 'next/link';
import { useParams, useRouter } from 'next/navigation';
import { Button } from '@/components/ui/button';
import { ApiError, apiFetch } from '@/lib/api';
import { getSupabase } from '@/lib/supabase';
import { useT } from '@/lib/i18n/use-t';

type Preview = { status: 'pending'; business: string | null; invited_email: string };

/**
 * Token invitation acceptance. A self-hosted install has no email provider by
 * default, so the owner copies this link; the token is single use and bound to
 * the invited address.
 */
export default function InvitePage() {
  const params = useParams<{ token: string }>();
  const token = typeof params?.token === 'string' ? params.token : '';
  const router = useRouter();
  const { locale } = useT();
  const en = locale === 'en';
  const [preview, setPreview] = useState<Preview | null>(null);
  const [state, setState] = useState<'loading' | 'ready' | 'invalid' | 'unavailable'>('loading');
  const [signedIn, setSignedIn] = useState<boolean | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    let cancelled = false;
    if (!token) { setState('invalid'); return; }
    (async () => {
      const { data } = await getSupabase().auth.getSession();
      if (cancelled) return;
      setSignedIn(Boolean(data.session));
      try {
        const data = await apiFetch<Preview>(`/api/invite/${encodeURIComponent(token)}`, { cache: 'no-store' });
        if (cancelled) return;
        setPreview(data);
        setState('ready');
      } catch (err) {
        if (cancelled) return;
        setState(err instanceof ApiError && err.status === 404 ? 'invalid' : 'unavailable');
      }
    })();
    return () => { cancelled = true; };
  }, [token]);

  async function accept() {
    if (busy) return;
    setBusy(true); setError('');
    try {
      await apiFetch(`/api/invite/${encodeURIComponent(token)}/accept`, { method: 'POST' });
      router.push('/reservations');
    } catch (err) {
      setError(err instanceof ApiError && err.status === 403
        ? (en ? 'Sign in with the email address this invitation was sent to.' : 'Masuk dengan alamat email yang menerima undangan ini.')
        : (en ? 'This invitation could not be accepted. Ask the owner for a new link.' : 'Undangan ini belum dapat diterima. Minta tautan baru dari pemilik.'));
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="mx-auto w-full max-w-md px-5 py-12">
      <div className="rounded-xl border bg-card p-6 shadow-sm sm:p-8">
        <h1 className="text-2xl font-semibold leading-tight tracking-tight">{en ? 'Join this business' : 'Gabung bisnis ini'}</h1>
        {state === 'loading' && <p role="status" className="mt-3 text-sm text-muted-foreground">{en ? 'Checking invitation…' : 'Memeriksa undangan…'}</p>}
        {state === 'invalid' && (
          <p role="alert" className="mt-3 text-sm text-destructive">{en ? 'This invitation link is invalid, used or expired. Ask the owner for a new one.' : 'Tautan undangan ini tidak berlaku, sudah dipakai, atau kedaluwarsa. Minta tautan baru dari pemilik.'}</p>
        )}
        {state === 'unavailable' && (
          <p role="alert" className="mt-3 text-sm text-destructive">{en ? 'The invitation service is unavailable right now. Try again in a moment.' : 'Layanan undangan sedang tidak tersedia. Coba lagi sebentar.'}</p>
        )}
        {state === 'ready' && preview && (
          <>
            <p className="mt-3 text-sm leading-relaxed text-muted-foreground">
              <span className="font-medium text-foreground">{preview.business || (en ? 'This business' : 'Bisnis ini')}</span>
              {' '}{en ? 'as staff.' : 'sebagai staf.'}
            </p>
            {preview.invited_email && <p className="mt-1 text-sm text-muted-foreground">{preview.invited_email}</p>}
            {signedIn === false ? (
              <div className="mt-6 space-y-3">
                <Button asChild className="h-11 w-full">
                  <Link href={`/signup?invite=${encodeURIComponent(token)}`}>{en ? 'Create an account with the invited email' : 'Buat akun dengan email yang diundang'}</Link>
                </Button>
                <Button asChild variant="outline" className="h-11 w-full">
                  <Link href={`/login?next=${encodeURIComponent(`/invite/${token}`)}`}>{en ? 'Sign in instead' : 'Masuk saja'}</Link>
                </Button>
              </div>
            ) : signedIn ? (
              <Button className="mt-6 h-11 w-full" loading={busy} onClick={() => void accept()}>
                {en ? 'Accept invitation' : 'Terima undangan'}
              </Button>
            ) : null}
            {error && <p role="alert" className="mt-3 text-sm text-destructive">{error}</p>}
          </>
        )}
      </div>
    </main>
  );
}
