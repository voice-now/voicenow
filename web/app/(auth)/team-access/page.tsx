'use client';

import { useQuery } from '@tanstack/react-query';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { useEffect, useState } from 'react';
import { Button } from '@/components/ui/button';
import { apiFetch } from '@/lib/api';
import { useT } from '@/lib/i18n/use-t';
import { fetchTeamSelf } from '@/lib/team';

export default function TeamAccessPage() {
  const { locale } = useT();
  const en = locale === 'en';
  const router = useRouter();
  const team = useQuery({ queryKey: ['team-self'], queryFn: fetchTeamSelf, retry: false });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(false);
  useEffect(() => {
    if (team.data?.actor) router.replace(team.data.actor.role === 'staff' ? '/reservations' : '/dashboard');
  }, [router, team.data]);

  async function accept(id: string) {
    setBusy(true);
    setError(false);
    try {
      await apiFetch('/api/team/invitations/' + id + '/accept', { method: 'POST' });
      await team.refetch();
    } catch {
      setError(true);
      await team.refetch();
    } finally {
      setBusy(false);
    }
  }
  return (
    <main className="mx-auto max-w-lg space-y-4 px-5 py-12">
      <h1 className="text-2xl font-semibold">{en ? 'Team invitations' : 'Undangan tim'}</h1>
      {team.isPending && <p role="status">{en ? 'Checking access…' : 'Memeriksa akses…'}</p>}
      {team.isError && <p role="alert">{en ? 'Sign in with the verified email your business invited.' : 'Masuk dengan email terverifikasi yang diundang oleh bisnis Anda.'}</p>}
      {team.data?.invitations?.map(inv => (
        <div key={inv.id} className="flex items-center justify-between gap-3 rounded-lg border p-4">
          <span>{inv.business}</span>
          <Button disabled={busy} onClick={() => void accept(inv.id)}>{en ? 'Join team' : 'Gabung tim'}</Button>
        </div>
      ))}
      {team.data && !team.data.actor && !team.data.invitations?.length && <p>{en ? 'No pending invitations for this account.' : 'Belum ada undangan untuk akun ini.'}</p>}
      {error && <p role="alert">{en ? 'This invitation could not be accepted.' : 'Undangan ini belum dapat diterima.'}</p>}
      <div className="flex flex-wrap items-center gap-4">
        <Button variant="outline" onClick={() => void team.refetch()}>{en ? 'Check again' : 'Periksa lagi'}</Button>
        <Link className="underline" href="/login">{en ? 'Sign in' : 'Masuk'}</Link>
        {team.data && !team.data.actor && !team.data.invitations?.length &&
          <Link className="underline" href="/start">{en ? 'Create a business' : 'Buat bisnis'}</Link>}
      </div>
    </main>
  );
}
