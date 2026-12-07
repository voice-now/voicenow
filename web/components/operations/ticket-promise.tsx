'use client';

import { useState } from 'react';
import Link from 'next/link';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { ApiError, apiFetch } from '@/lib/api';
import { useT } from '@/lib/i18n/use-t';
import { useTicketWaDraft } from '@/lib/queries';

type Status = 'unassigned' | 'awaiting' | 'ready' | 'sending' | 'queued' | 'unknown' | 'failed' | 'sent' | 'manual' | 'delivered';
type Item = { id: string; ticket_id: number; assignee_id: string; due_at: string; question: string; status: Status };
type Row = Item & { revision: number; checked_source: string | null; checked_at: string | null; answer: string | null;
  delivery_note: string | null;
  history: { kind: string; at: string; actor_id: string | null; note: string | null }[] };
type Member = { user_id: string; label: string; role: string };
type Team = { members: Member[]; actor: { user_id: string; role: string } };
const STATES: Record<Status, [string, string]> = {
  unassigned: ['Belum ditugaskan', 'Unassigned'], awaiting: ['Menunggu pengecekan', 'Waiting for a check'], ready: ['Jawaban siap dikirim', 'Answer ready'],
  sending: ['Memeriksa antrean pengiriman', 'Checking the send request'], queued: ['Menunggu pengiriman WhatsApp', 'Queued for WhatsApp'],
  unknown: ['Pengiriman perlu diperiksa', 'Dispatch needs review'], failed: ['Pengiriman gagal', 'Dispatch failed'],
  sent: ['Diteruskan ke WhatsApp', 'Dispatched to WhatsApp'], manual: ['Sudah dikabari oleh staf', 'Answered by staff'],
  delivered: ['Pelanggan mengakui penerimaan · dicatat staf', 'Customer acknowledged receipt · staff report'],
};
const ACTION = 'min-h-11 rounded-md border px-3 py-2 text-sm font-medium disabled:opacity-50';
const PRIMARY = ACTION + ' bg-primary text-primary-foreground';
const FIELD = 'block min-h-11 w-full rounded-md border bg-background px-3 py-2 text-sm text-foreground';
const CLOSED = new Set(['manual','sent','delivered']);
const OFFSETS: Record<string, number> = { WIB: 7, WITA: 8, WIT: 9 };
const ZONES: Record<string, string> = { WIB: 'Asia/Jakarta', WITA: 'Asia/Makassar', WIT: 'Asia/Jayapura' };

function displayTime(iso: string, en: boolean, zone?: string) {
  return new Intl.DateTimeFormat(en ? 'en-GB' : 'id-ID', {
    day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit', timeZoneName: 'short',
    ...(zone && ZONES[zone] ? { timeZone: ZONES[zone] } : {}),
  }).format(new Date(iso));
}

function inputTime(iso: string, zone?: string) {
  const date = new Date(iso);
  const offset = zone && zone in OFFSETS ? OFFSETS[zone] * 60 : -date.getTimezoneOffset();
  return new Date(date.getTime() + offset * 60000).toISOString().slice(0, 16);
}

function absoluteTime(input: string, zone?: string) {
  const suffix = zone && zone in OFFSETS ? '+0' + OFFSETS[zone] + ':00' : '';
  return new Date(input + suffix).toISOString();
}

function promiseError(error: unknown, en: boolean) {
  const detail = error instanceof ApiError ? error.detail : '';
  if (detail.includes('assignee_required')) return en ? 'Only the assignee or owner can change this promise.' : 'Perubahan hanya bisa dibuat penanggung jawab atau pemilik.';
  if (detail.includes('future_deadline')) return en ? 'Choose a future update time.' : 'Pilih tenggat kabar yang akan datang.';
  if (detail.includes('no_recipient') || detail.includes('recipient_unverified')) return en ? 'The recipient could not be verified. Check the original chat.' : 'Penerima belum terverifikasi. Periksa chat asal.';
  if (error instanceof ApiError && error.status === 409) return en ? 'This request changed. Review its latest status before trying again.' : 'Permintaan berubah. Periksa status terbaru sebelum mencoba lagi.';
  return en ? 'The result could not be confirmed. Check the status and try again.' : 'Hasilnya belum dapat dipastikan. Periksa status dan coba lagi.';
}

export function PromiseQueue({ onOpen }: { onOpen?: (id: number) => void }) {
  const en = useT().locale === 'en';
  const [all, setAll] = useState(false);
  const [view, setView] = useState('all');
  const [page, setPage] = useState(0);
  const q = useQuery({ queryKey: ['ticket-promises', view, page], queryFn: () => apiFetch<{ items: (Item & { my_reminder: boolean; overdue: boolean })[]; more: boolean }>('/api/ticket-promises', {params: {view, offset: String(page * 100)}}), refetchInterval: 30000 });
  if (q.isError) return <p role="status" className="text-sm text-muted-foreground">{en ? 'Unable to load promised updates.' : 'Janji kabar belum dapat dimuat.'} <button className="underline" onClick={() => void q.refetch()}>{en ? 'Retry' : 'Coba lagi'}</button></p>;
  const rows = q.data?.items || [];
  return <section className="space-y-2 rounded-xl border bg-card p-4" aria-label={en ? 'Promised updates' : 'Janji kabar'}>
    <h2 className="text-base font-semibold">{en ? 'Promised updates' : 'Janji kabar'}</h2>
    <label className="flex flex-wrap items-center gap-2 text-sm">{en ? 'Queue' : 'Antrean'}
      <select className={FIELD + ' md:w-auto'} value={view} onChange={e=>{setView(e.target.value);setPage(0);}}>
        {[[ 'all', 'Semua janji', 'All promises'],['mine','Milik saya','Mine'],['unassigned','Belum ditugaskan','Unassigned'],
          ['overdue','Jatuh tempo','Overdue'],['ready','Siap dikabari','Ready to send']].map(([key,id,english])=><option key={key} value={key}>{en?english:id}</option>)}
      </select>
    </label>
    {!rows.length && <p className="text-sm text-muted-foreground">{en?'No requests in this queue.':'Belum ada permintaan di antrean ini.'}</p>}
    <ul className="divide-y">{(all ? rows : rows.slice(0, 4)).map(row => {
      const content = <><span className="font-medium">{row.question}</span><span className="text-xs text-muted-foreground">
        {row.my_reminder ? (en ? 'Your customer is still waiting for an update' : 'Pengingat untuk Anda · pelanggan masih menunggu kabar') : STATES[row.status][en ? 1 : 0]}{row.due_at ? ' · ' + displayTime(row.due_at, en) : ''}</span></>;
      const cls = 'flex min-h-11 flex-col justify-center gap-0.5 py-2 text-left';
      return <li key={row.id}>{onOpen ? <button className={cls} onClick={() => onOpen(row.ticket_id)}>{content}</button> :
        <Link className={cls} href={'/reservations?ticket=' + row.ticket_id}>{content}</Link>}</li>;
    })}</ul>
    {rows.length > 4 && <button type="button" className="min-h-11 text-sm underline" onClick={() => setAll(!all)}>
      {all ? (en ? 'Show fewer' : 'Ringkas') : (en ? 'Show more' : 'Tampilkan lainnya')}</button>}
    {page > 0 && <button className={ACTION} onClick={() => setPage(page - 1)}>{en ? 'Previous' : 'Sebelumnya'}</button>}
    {all && q.data?.more && <button className={ACTION} onClick={() => setPage(page + 1)}>{en ? 'Next' : 'Berikutnya'}</button>}
  </section>;
}

export function ThreadPromiseLinks({ conversation }: { conversation: string }) {
  const en = useT().locale === 'en';
  const q = useQuery({ queryKey: ['ticket-promise-thread', conversation],
    queryFn: () => apiFetch<{ items: { ticket_id: number; question: string; created_at: string }[] }>('/api/ticket-promises/thread', { params: { conversation_id: conversation } }) });
  if (!q.data?.items?.length) return null;
  return <div className="flex flex-wrap items-center gap-x-3 border-b px-3 py-1 text-sm">
    {q.data.items.map(r => <Link key={r.ticket_id} className="inline-flex min-h-11 items-center text-primary underline"
      href={'/reservations?ticket=' + r.ticket_id}>{en ? 'Follow up' : 'Tindak lanjuti'} · {r.question || '#' + r.ticket_id}</Link>)}</div>;
}

export function TicketPromise({ ticketId, question, zone, initiallyOpen = false, onRecorded }: { ticketId: number; question: string; zone?: string; initiallyOpen?: boolean; onRecorded?:()=>void }) {
  const en = useT().locale === 'en';
  const key = ['ticket-promise', ticketId];
  const q = useQuery({ queryKey: key, queryFn: () => apiFetch<{ promise: Row | null }>('/api/tickets/' + ticketId + '/promise'),
    refetchInterval: q => ['queued','unknown','sending'].includes(q.state.data?.promise?.status ?? '') ? 10000 : false });
  const team = useQuery({ queryKey: ['promise-team'], queryFn: () => apiFetch<Team>('/api/team/members') });
  const [expanded, expand] = useState(initiallyOpen);
  const client = useQueryClient();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const row = q.data?.promise;
  const recipient = useTicketWaDraft(String(ticketId), 'confirm', '', row?.status === 'ready');
  async function change(path: string, payload: object) {
    if (busy) return;
    setBusy(true); setError('');
    try {
      const result = await apiFetch<Row>('/api/tickets/' + ticketId + '/promise' + path, {
        method: path ? 'POST' : 'PUT', body: JSON.stringify(payload),
      });
      client.setQueryData(key, { promise: result });
      if (!path && result.status === 'awaiting') onRecorded?.();
      await client.invalidateQueries({ queryKey: ['ticket-promises'] });
    } catch (e) {
      setError(promiseError(e, en));
      await q.refetch();
    } finally { setBusy(false); }
  }
  if (q.isError || team.isError) return <p role="alert" className="text-sm">{en ? 'Unable to load promised updates.' : 'Janji kabar belum dapat dimuat.'} <button className="underline" onClick={() => { void q.refetch(); void team.refetch(); }}>{en ? 'Retry' : 'Coba lagi'}</button></p>;
  if (!q.data || !team.data) return <p role="status" className="text-xs text-muted-foreground">{en ? 'Loading follow-up…' : 'Memuat tindak lanjut…'}</p>;
  if (!row && !expanded) return <button type="button" className={ACTION} onClick={() => expand(true)}>{en ? 'Promise an update' : 'Buat janji kabar'}</button>;
  return <section className="space-y-3 rounded-xl border p-4" data-testid="ticket-promise">
    <h3 className="text-sm font-semibold">{en ? 'Promised update' : 'Janji kabar'}</h3>
    {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
    {onRecorded && row?.status==='awaiting' && <button type="button" className={PRIMARY} onClick={onRecorded}>{en?'Use this promise':'Gunakan janji ini'}</button>}
    <PromiseForm key={String(row?.id || 'new') + ':' + (row?.revision ?? 0)} en={en} row={row ?? null}
      team={team.data} question={question} zone={zone} busy={busy} change={change}
      windowClosed={recipient.data?.send_blocker === 'official_window_closed'}
      verifiedRecipient={recipient.data?.recipient_status === 'verified' && !recipient.data.send_blocker ? recipient.data.recipient || '' : ''} />
  </section>;
}

function PromiseForm({ en, row, team, question, zone, busy, change, verifiedRecipient, windowClosed }: {
  en: boolean; row: Row | null; team: Team; question: string; zone?: string; busy: boolean;
  change: (path: string, payload: object) => Promise<void>; verifiedRecipient: string; windowClosed: boolean;
}) {
  const [editing, setEditing] = useState(!row);
  const [ask, setAsk] = useState(row?.question || question);
  const [pic, setPic] = useState(row?.assignee_id || team.actor.user_id);
  const [deadline, setDeadline] = useState(row ? inputTime(row.due_at, zone) : '');
  const [source, setSource] = useState(row?.checked_source || '');
  const [answer, setAnswer] = useState(row?.answer || '');
  const [revising, revise] = useState(false);
  const [manual, setManual] = useState(false);
  const [ack, setAck] = useState('');
  const revision = row?.revision ?? 0;
  const actorCanEdit = !row || row.assignee_id === team.actor.user_id || team.actor.role === 'owner';
  const localeZone = zone && ZONES[zone] ? zone : Intl.DateTimeFormat().resolvedOptions().timeZone;
  const assignee = team.members.find(m => m.user_id === pic)?.label || (en ? 'Previous team member' : 'Anggota tim sebelumnya');
  if (editing) return <form className="space-y-3" onSubmit={e => { e.preventDefault(); void change('', { revision, assignee_id: pic, question: ask, due_at: absoluteTime(deadline, zone) }); }}>
    <label className="block text-sm">{en ? 'What are we checking?' : 'Apa yang perlu dicek?'}<input className={FIELD} value={ask} onChange={e => setAsk(e.target.value)} required maxLength={1000} readOnly={!!row && row.status !== 'awaiting'} /></label>
    <label className="block text-sm">{en ? 'Assignee' : 'Penanggung jawab'}<select className={FIELD} value={pic} onChange={e => setPic(e.target.value)} required>
      {team.members.map(m => <option key={m.user_id} value={m.user_id}>{m.label}</option>)}</select></label>
    <label className="block text-sm">{en ? 'Update due' : 'Batas memberi kabar'} · {localeZone}<input className={FIELD} type="datetime-local" required value={deadline} onChange={e => setDeadline(e.target.value)} /></label>
    <button className={PRIMARY} disabled={busy || !ask.trim() || !deadline}>{en ? 'Save promise' : 'Simpan janji kabar'}</button>
    {row && <button type="button" className={ACTION} onClick={() => setEditing(false)}>{en ? 'Cancel' : 'Batal'}</button>}
  </form>;
  if (!row) return null;
  const text = (id: string, english: string) => en ? english : id;
  const canPlan = actorCanEdit && ['awaiting','ready','failed'].includes(row.status);
  return <div className="space-y-3 text-sm">
    <p className="font-medium">{row.question}</p>
    <p>{row.status === 'delivered' && row.delivery_note?.startsWith('provider_') ? text('Diterima pelanggan · bukti WhatsApp','Delivered · WhatsApp receipt') : STATES[row.status][en ? 1 : 0]} · {assignee} · {displayTime(row.due_at, en, zone)}</p>
    {canPlan && <button className="min-h-11 text-primary underline" onClick={() => setEditing(true)}>{text('Ubah tenggat atau penanggung jawab','Edit deadline or assignee')}</button>}
    {canPlan && (row.status === 'awaiting' || row.status === 'failed' || revising) ? <form className="space-y-2"
      onSubmit={e => { e.preventDefault(); void change('/answer', { revision, checked_source: source, answer }); }}>
      <label className="block">{text('Sumber yang sudah dicek','Source checked')}<input className={FIELD} value={source} maxLength={300} required onChange={e => setSource(e.target.value)} /></label>
      <label className="block">{text('Jawaban untuk pelanggan','Answer for the customer')}<textarea className={FIELD} rows={3} value={answer} maxLength={1000} required onChange={e => setAnswer(e.target.value)} /></label>
      <button className={PRIMARY} disabled={busy || !answer.trim() || !source.trim()}>{text('Simpan untuk ditinjau','Save for review')}</button>
    </form> : row.answer && <div className="rounded-md bg-muted p-3">
      <p className="whitespace-pre-wrap break-words">{row.answer}</p>
      <p className="mt-1 text-xs text-muted-foreground">{row.checked_source} · {row.checked_at && displayTime(row.checked_at, en, zone)}</p>
    </div>}
    {actorCanEdit && row.status === 'ready' && !revising && <div className="flex flex-wrap gap-2">
      <p className="w-full text-xs">{windowClosed ? text('Jendela layanan WhatsApp 24 jam sudah berakhir. Catat hasil jika pelanggan telah dihubungi sendiri.', 'The 24-hour service window ended. Record the outcome if you contacted the customer yourself.') : verifiedRecipient ? text('Penerima terverifikasi','Verified recipient') + ' · ' + verifiedRecipient :
        text('Penerima WhatsApp belum terverifikasi. Anda bisa menghubungi pelanggan sendiri.', 'The WhatsApp recipient is unverified. You can contact the customer yourself.')}</p>
      <button className={PRIMARY} disabled={busy || !verifiedRecipient} onClick={() => void change('/send', {revision})}>{text('Kirim jawaban ke WhatsApp','Send answer to WhatsApp')}</button>
      <button className={ACTION} disabled={busy} onClick={() => revise(true)}>{text('Edit jawaban','Edit answer')}</button>
      <button className={ACTION} disabled={busy} onClick={() => setManual(!manual)}>{text('Sudah saya sampaikan sendiri','I answered separately')}</button>
      {manual && <p className="w-full">{text('Anda sudah menyampaikan jawaban di atas kepada pelanggan ini?', 'Have you given this customer the answer above?')} <button className={ACTION} disabled={busy} onClick={() => void change('/manual', {revision})}>{text('Ya, catat','Yes, record it')}</button></p>}
    </div>}
    {actorCanEdit && row.status === 'sending' && <button className={ACTION} disabled={busy} onClick={() => void change('/send', {revision})}>{text('Periksa pengiriman yang sama','Verify this send request')}</button>}
    {row.status === 'unknown' && <p>{text('Periksa chat dan tinjau kiriman pada bagian Pesan WhatsApp di bawah.', 'Check the chat and review this dispatch in the WhatsApp messages section below.')}</p>}
    {actorCanEdit && ['sent','manual'].includes(row.status) && <details><summary className="min-h-11 cursor-pointer content-center">{text('Catat pengakuan pelanggan','Record customer acknowledgment')}</summary>
      <form className="space-y-2" onSubmit={e => { e.preventDefault(); void change('/receipt', {revision, note: ack}); }}>
        <label className="block">{text('Bagaimana pelanggan mengonfirmasi penerimaan jawaban ini?', 'How did the customer acknowledge this answer?')}<input className={FIELD} maxLength={400} required value={ack} onChange={e => setAck(e.target.value)} /></label>
        <button className={ACTION} disabled={busy || !ack.trim()}>{text('Simpan catatan','Save acknowledgment')}</button>
      </form></details>}
    {(row.history.length > 1 || CLOSED.has(row.status)) && <details><summary className="min-h-11 cursor-pointer content-center">{text('Riwayat janji','Promise history')}</summary><ol className="space-y-1 text-xs">
      {row.history.map((e, i) => <li key={i}>{displayTime(e.at, en, zone)} · {e.kind in STATES ? STATES[e.kind as Status][en ? 1 : 0]
        : ({created: text('Dibuat','Created'), updated: text('Diperbarui','Updated'), overdue: text('Pengingat penanggung jawab','Assignee reminder'), customer_ack_reported_by_staff: STATES.delivered[en ? 1 : 0], provider_read: text('Dibaca · bukti WhatsApp','Read · WhatsApp receipt'), provider_delivered: text('Diterima · bukti WhatsApp','Delivered · WhatsApp receipt')} as Record<string,string>)[e.kind] || e.kind}
        {e.note ? ' · ' + e.note : ''}</li>)}</ol></details>}
  </div>;
}

export function PromiseReplySetup({ conversation, incoming, onReady, onSkip }: {
  conversation:string; incoming?:{message_id:string;content:string}; onReady:(ticketId:number)=>void; onSkip:()=>void;
}) {
  const en = useT().locale==='en';
  const [selected,select] = useState<number|null>(null);
  const [busy,setBusy] = useState(false);
  const [notice,setNotice] = useState('');
  const thread = useQuery({queryKey:['ticket-promise-thread',conversation],
    queryFn:()=>apiFetch<{items:{ticket_id:number;question:string}[]}>('/api/ticket-promises/thread',{params:{conversation_id:conversation}})});
  const items=thread.data?.items ?? [];
  async function create() {
    if (!incoming) return;
    setBusy(true);
    try {
      const result=await apiFetch<{ticket_id?:number;sync_pending:boolean}>('/api/ticket-promises/from-chat',{method:'POST',
        body:JSON.stringify({conversation_id:conversation,message_id:incoming.message_id.replace(/^in:/,'')})});
      if (result.ticket_id) select(result.ticket_id);
      else setNotice(en?'Request recorded. Refresh the list once it has synced.':'Permintaan tercatat. Muat ulang daftar setelah tersinkron.');
      await thread.refetch();
    } catch {
      setNotice(en?'The request could not be linked to this verified message.':'Permintaan belum dapat ditautkan ke pesan terverifikasi ini.');
    } finally { setBusy(false); }
  }
  return <section aria-label={en?'Record promised update':'Catat janji kabar'} className="space-y-2 border-t bg-card px-3 py-2 text-sm">
    <p className="font-medium">{en?'Which request will you check, and when will you reply?':'Permintaan mana yang akan dicek dan kapan pelanggan dikabari?'}</p>
    {items.map(item=><button type="button" className={ACTION} key={item.ticket_id} onClick={()=>select(item.ticket_id)}>{item.question || '#'+item.ticket_id}</button>)}
    {incoming && <div className="space-y-1">
      <p className="break-words text-xs text-muted-foreground">{incoming.content.slice(0,180)}</p>
      <button type="button" disabled={busy} className={ACTION} onClick={()=>void create()}>{en?'Use latest customer message':'Gunakan pesan terakhir pelanggan'}</button>
    </div>}
    {selected && <TicketPromise key={selected} ticketId={selected} question={items.find(x=>x.ticket_id===selected)?.question || incoming?.content || ''} initiallyOpen onRecorded={() => onReady(selected)} />}
    {notice && <p role="status">{notice} <button type="button" className="underline" onClick={()=>void thread.refetch()}>{en?'Refresh':'Muat ulang'}</button></p>}
    <button type="button" className="min-h-11 underline" onClick={onSkip}>{en?'Send this message without adding a promise':'Kirim pesan ini tanpa menambah janji'}</button>
  </section>;
}
