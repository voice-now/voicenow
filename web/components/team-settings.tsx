'use client';

import { useQuery } from '@tanstack/react-query';
import { useState, type FormEvent } from 'react';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { useT } from '@/lib/i18n/use-t';
import {
  inviteStaff,
  reissueInviteLink,
  type InvitationLink,
  type TeamRoster,
} from '@/lib/team';
import { apiFetch } from '@/lib/api';

/**
 * One-business membership management. Owners invite staff by email; because a
 * self-hosted install usually has no email provider, the single-use invitation
 * link is always returned and copyable. Staff see who they are and can ask the
 * owner for access, but cannot manage the team.
 */
export function TeamSettings() {
  const { locale } = useT();
  const en = locale === 'en';
  const roster = useQuery({ queryKey: ['team-roster'], queryFn: () => apiFetch<TeamRoster>('/api/team/members', { cache: 'no-store' }), retry: false });
  const [email, setEmail] = useState('');
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');
  const [link, setLink] = useState<InvitationLink | null>(null);
  const [revokeId, setRevokeId] = useState<string | null>(null);

  const roleLabel = (role: string) => role === 'owner' ? (en ? 'Owner' : 'Pemilik') : (en ? 'Staff' : 'Staf');

  async function copy(value: string) {
    try {
      await navigator.clipboard.writeText(value);
      setMessage(en ? 'Invitation link copied.' : 'Tautan undangan disalin.');
    } catch {
      setMessage(en ? 'Copy the link manually.' : 'Salin tautan secara manual.');
    }
  }

  async function revoke(id: string) {
    setBusy(true);
    try {
      await apiFetch('/api/team/invitations/' + id, { method: 'DELETE' });
      await roster.refetch();
      setRevokeId(null);
      setMessage(en ? 'Access revoked.' : 'Akses telah dicabut.');
    } catch {
      setMessage(en ? 'Could not revoke. Try again.' : 'Belum tercabut. Coba lagi.');
    } finally { setBusy(false); }
  }

  async function invite(event: FormEvent) {
    event.preventDefault();
    if (!email.trim()) return;
    setBusy(true); setMessage(''); setLink(null);
    try {
      const result = await inviteStaff(email);
      setLink(result);
      setEmail('');
      await roster.refetch();
      setMessage(result.email_sent
        ? (en ? 'Invitation emailed and link ready below.' : 'Undangan dikirim lewat email dan tautannya siap di bawah.')
        : (en ? 'Email delivery is not configured on this install — copy the link and share it.' : 'Pengiriman email belum dikonfigurasi — salin tautan lalu bagikan.'));
    } catch {
      setMessage(en ? 'Could not create the invitation. Check the email and try again.' : 'Undangan belum dibuat. Periksa email lalu coba lagi.');
    } finally { setBusy(false); }
  }

  async function reissue(id: string) {
    setBusy(true); setMessage(''); setLink(null);
    try {
      const result = await reissueInviteLink(id);
      setLink(result);
      await roster.refetch();
      setMessage(en ? 'New link ready. The previous link no longer works.' : 'Tautan baru siap. Tautan sebelumnya tidak berlaku lagi.');
    } catch {
      setMessage(en ? 'Could not create a new link for this invitation.' : 'Belum bisa membuat tautan baru.');
    } finally { setBusy(false); }
  }

  if (roster.isError) return <Button variant="outline" onClick={() => void roster.refetch()}>{en ? 'Retry loading team' : 'Muat ulang tim'}</Button>;
  if (!roster.data?.actor) return <p role="status">{en ? 'Loading team…' : 'Memuat tim…'}</p>;

  const { actor, business, members, invitations } = roster.data;
  return (
    <div className="space-y-4">
      <p className="text-sm">
        <span className="font-semibold">{business || (en ? 'This business' : 'Bisnis ini')}</span>
        {' · '}
        <span className="text-muted-foreground">{roleLabel(actor.role)}</span>
      </p>
      <ul className="divide-y" data-testid="settings-member-list">
        {members.map(member => (
          <li className="flex items-center justify-between gap-3 py-2 text-sm" key={`${member.role}:${member.user_id}`}>
            <span className="break-all">{member.label}</span>
            <span className="shrink-0 text-muted-foreground">{roleLabel(member.role)}</span>
          </li>
        ))}
      </ul>

      {actor.role === 'owner' && (
        <>
          {invitations && invitations.length > 0 && (
            <ul className="divide-y border-t pt-1">
              {invitations.filter(inv => inv.state === 'invited').map(inv => (
                <li className="flex flex-wrap items-center justify-between gap-2 py-2 text-sm" key={inv.id}>
                  <span className="break-all">{inv.email} · {en ? 'Invited' : 'Diundang'}</span>
                  <span className="flex flex-wrap gap-2">
                    <Button size="sm" variant="outline" disabled={busy} onClick={() => void reissue(inv.id)}>
                      {en ? 'Copy link' : 'Salin tautan'}
                    </Button>
                    {revokeId === inv.id ? (
                      <>
                        <Button size="sm" variant="destructive" disabled={busy} onClick={() => void revoke(inv.id)}>{en ? 'Confirm revoke' : 'Ya, cabut'}</Button>
                        <Button size="sm" variant="outline" onClick={() => setRevokeId(null)}>{en ? 'Cancel' : 'Batal'}</Button>
                      </>
                    ) : (
                      <Button size="sm" variant="outline" onClick={() => setRevokeId(inv.id)}>{en ? 'Revoke' : 'Cabut akses'}</Button>
                    )}
                  </span>
                </li>
              ))}
            </ul>
          )}

          <form onSubmit={invite} className="space-y-2 border-t pt-4">
            <Label htmlFor="staff-email">{en ? 'Staff email' : 'Email staf'}</Label>
            <Input id="staff-email" type="email" required maxLength={254} value={email} onChange={e => setEmail(e.target.value)} placeholder={en ? 'teammate@business.com' : 'rekan@bisnis.com'} />
            <Button disabled={busy || !email.trim()} type="submit">{en ? 'Invite staff' : 'Undang staf'}</Button>
          </form>

          {link && (
            <div className="space-y-2 rounded-md border bg-muted/30 p-3">
              <Label htmlFor="invite-link">{en ? 'Invitation link' : 'Tautan undangan'}</Label>
              <Input id="invite-link" readOnly value={link.invite_url} onFocus={e => e.currentTarget.select()} />
              <Button size="sm" variant="outline" onClick={() => void copy(link.invite_url)}>{en ? 'Copy link' : 'Salin tautan'}</Button>
            </div>
          )}
        </>
      )}

      {message && <p role="status" className="text-sm">{message}</p>}
      {actor.role !== 'owner' && (
        <p className="text-sm text-muted-foreground">{en ? 'Ask the owner if you need someone added to this business.' : 'Hubungi pemilik jika perlu menambah anggota bisnis ini.'}</p>
      )}
    </div>
  );
}
