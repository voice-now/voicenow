'use client';

import { useQuery } from '@tanstack/react-query';
import { useState, type FormEvent } from 'react';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { apiFetch } from '@/lib/api';
import { useT } from '@/lib/i18n/use-t';
import type { TeamRoster } from '@/lib/team';

export function TeamSettings() {
  const { locale } = useT();
  const en = locale === 'en';
  const roster = useQuery({ queryKey: ['team-roster'], queryFn: () => apiFetch<TeamRoster>('/api/team/members'), retry: false });
  const [email, setEmail] = useState('');
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');
  const [revokeId, setRevokeId] = useState<string | null>(null);

  async function update(path: string, method: string, body?: string) {
    setBusy(true);
    try {
      await apiFetch(path, { method, body });
      await roster.refetch();
      setEmail('');
      setRevokeId(null);
      setMessage(method === 'POST'
        ? (en ? 'Invitation ready. Ask your teammate to sign in using this email.' : 'Undangan siap. Minta staf masuk menggunakan email ini.')
        : (en ? 'Access revoked.' : 'Akses telah dicabut.'));
    } catch {
      setMessage(en ? 'Could not save. Check the team list and try again.' : 'Belum tersimpan. Periksa daftar tim lalu coba lagi.');
    } finally { setBusy(false); }
  }
  function invite(event: FormEvent) {
    event.preventDefault();
    if (email.trim()) void update('/api/team/invitations', 'POST', JSON.stringify({ email: email.trim() }));
  }
  if (roster.isError) return <Button variant="outline" onClick={() => void roster.refetch()}>{en ? 'Retry loading team' : 'Muat ulang tim'}</Button>;
  if (!roster.data?.actor) return <p role="status">{en ? 'Loading team…' : 'Memuat tim…'}</p>;
  return (
    <div className="space-y-4">
      <ul className="divide-y">
        {roster.data.members.filter(member => member.role === 'owner').map(member => (
          <li className="py-2 text-sm" key={member.user_id}>{member.label} · {en ? 'Owner' : 'Pemilik'}</li>
        ))}
        {roster.data.invitations?.map(inv => (
          <li className="flex flex-wrap items-center justify-between gap-2 py-2 text-sm" key={inv.id}>
            <span className="break-all">{inv.email} · {inv.state === 'active' ? (en ? 'Staff' : 'Staf') : (en ? 'Invited' : 'Diundang')}</span>
            {revokeId === inv.id ? <span className="flex gap-2">
              <Button size="sm" variant="destructive" disabled={busy} onClick={() => void update('/api/team/invitations/' + inv.id, 'DELETE')}>{en ? 'Confirm revoke' : 'Ya, cabut'}</Button>
              <Button size="sm" variant="outline" onClick={() => setRevokeId(null)}>{en ? 'Cancel' : 'Batal'}</Button>
            </span> : <Button size="sm" variant="outline" onClick={() => setRevokeId(inv.id)}>{en ? 'Revoke' : 'Cabut akses'}</Button>}
          </li>
        ))}
      </ul>
      {roster.data.actor.role === 'owner' && <form onSubmit={invite} className="space-y-2">
        <Label htmlFor="staff-email">{en ? 'Staff email' : 'Email staf'}</Label>
        <Input id="staff-email" type="email" required maxLength={254} value={email} onChange={e => setEmail(e.target.value)} />
        <Button disabled={busy || !email.trim()} type="submit">{en ? 'Invite staff' : 'Undang staf'}</Button>
      </form>}
      {message && <p role="status" className="text-sm">{message}</p>}
    </div>
  );
}
