'use client';

import { Button } from '@/components/ui/button';
import { Textarea } from '@/components/ui/textarea';
import { useEffect, useRef, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { apiFetch } from '@/lib/api';
import { randomUuid } from '@/lib/uuid';
import { getSupabase } from '@/lib/supabase';
import { useT } from '@/lib/i18n/use-t';

type Followup = { id: number; outcome: string; note: string; created_at: string };

/** Records staff-reported results; this component does not initiate a call. */
export function ManualCallFollowups({ ticketId }: { ticketId: number }) {
  const { locale } = useT();
  const en = locale === 'en';
  const [identity, setIdentity] = useState<{ id: string; token: string } | null>(null);
  const [outcome, setOutcome] = useState('connected');
  const [note, setNote] = useState('');
  const [uncertain, setUncertain] = useState(false);
  const token = useRef('');
  const owner = useRef<string | null>(null);
  const qc = useQueryClient();
  useEffect(() => {
    let active = true;
    let changes = 0;
    const auth = getSupabase().auth;
    const apply = (session: { user?: { id?: string }; access_token?: string } | null) => {
      if (!active) return;
      const nextOwner = session?.user?.id || null;
      if (nextOwner !== owner.current) {
        owner.current = nextOwner; setNote(''); setUncertain(false); token.current = '';
      }
      setIdentity(nextOwner && session?.access_token ? { id: nextOwner, token: session.access_token } : null);
    };
    const { data } = auth.onAuthStateChange((_event, session) => { changes += 1; apply(session); });
    void auth.getSession().then(({ data: initial }) => { if (changes === 0) apply(initial.session); }).catch(() => { if (changes === 0) apply(null); });
    return () => { active = false; data.subscription.unsubscribe(); };
  }, [ticketId]);
  const key = ['manual-call-followups', identity?.id, ticketId];
  const path = `/api/tickets/${ticketId}/manual-call-followups`;
  const headers: Record<string, string> = identity ? { Authorization: `Bearer ${identity.token}` } : {};
  const query = useQuery({ queryKey: key, enabled: !!identity, queryFn: () => apiFetch<Followup[]>(path, { headers }) });
  const save = useMutation({
    mutationFn: () => {
      if (!token.current) token.current = randomUuid();
      return apiFetch<Followup>(path, { method: 'POST', headers, body: JSON.stringify({ outcome, note, idempotency_key: token.current }) });
    },
    onSuccess: () => { token.current = ''; setUncertain(false); setNote(''); void qc.invalidateQueries({ queryKey: key }); },
    onError: () => setUncertain(true),
  });
  const labels: Record<string, string> = en
    ? { connected: 'Connected', no_answer: 'No answer', failed: 'Call failed', other: 'Other' }
    : { connected: 'Terhubung', no_answer: 'Tidak dijawab', failed: 'Panggilan gagal', other: 'Lainnya' };
  return <details className="rounded-lg border p-3" data-testid="manual-call-followups">
    <summary className="cursor-pointer text-sm font-medium">{en ? 'Manual call follow-up' : 'Tindak lanjut panggilan manual'}</summary>
    <p className="mt-2 text-xs text-muted-foreground">{en ? 'Call using your own phone, then record the outcome here. This does not place a call.' : 'Hubungi dengan telepon Anda, lalu catat hasilnya di sini. Aplikasi tidak memulai panggilan.'}</p>
    {query.isError ? <p role="alert" className="mt-2 text-xs text-destructive">{en ? 'History could not be loaded.' : 'Riwayat tidak dapat dimuat.'} <button type="button" className="underline" onClick={() => query.refetch()}>{en ? 'Retry' : 'Coba lagi'}</button></p> : query.data?.map(item => <div className="mt-2 rounded border p-2 text-xs" key={item.id}>
      <p className="font-medium">{labels[item.outcome] || item.outcome} · {en ? 'Recorded' : 'Dicatat'} {new Date(item.created_at).toLocaleString(en ? 'en-US' : 'id-ID')}</p><p className="mt-1 whitespace-pre-wrap break-words">{item.note}</p>
    </div>)}
    <form className="mt-3 space-y-2" onSubmit={event => { event.preventDefault(); if (!save.isPending && identity) save.mutate(); }}>
      <label className="block text-xs" htmlFor="manual-call-outcome">{en ? 'Outcome' : 'Hasil panggilan'}</label>
      <select id="manual-call-outcome" className="w-full rounded-md border bg-background p-2 text-sm" value={outcome} onChange={event => setOutcome(event.target.value)} disabled={uncertain || save.isPending}>
        {Object.entries(labels).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
      </select>
      <label className="block text-xs" htmlFor="manual-call-note">{en ? 'Notes' : 'Catatan'}</label>
      <Textarea id="manual-call-note" value={note} onChange={event => setNote(event.target.value)} maxLength={2000} required rows={3} disabled={uncertain || save.isPending} />
      {uncertain && <p role="alert" className="text-xs text-destructive">{en ? 'Save could not be confirmed. Retry the same record.' : 'Penyimpanan belum dapat dipastikan. Coba lagi catatan yang sama.'}</p>}
      <Button type="submit" size="sm" className="focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2" disabled={!identity || !note.trim() || save.isPending}>{save.isPending ? (en ? 'Saving…' : 'Menyimpan…') : uncertain ? (en ? 'Retry save' : 'Coba simpan lagi') : (en ? 'Save call result' : 'Simpan hasil panggilan')}</Button>
    </form>
  </details>;
}
