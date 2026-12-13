'use client';

import Link from 'next/link';
import { useParams, useRouter } from 'next/navigation';
import { useRef, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Button } from '@/components/ui/button';
import { ApiError } from '@/lib/api';
import { randomUuid } from '@/lib/uuid';
import { blankContact, readDraft, saveDraft, simulate, type Contact, type Counts, type Draft } from '@/lib/broadcasts';
import { apiErrorMessage } from '@/lib/i18n/errors';
import { useT } from '@/lib/i18n/use-t';

const inputClass = 'block min-h-11 w-full rounded-lg border border-input bg-background px-3 py-2 text-base';
const labelClass = 'grid min-w-0 gap-1 text-sm font-medium';

export default function BroadcastDraft() {
  const { id } = useParams<{ id: string }>();
  const { t, locale } = useT();
  const query = useQuery({ queryKey: ['broadcast-draft', id], queryFn: () => readDraft(id), enabled: id !== 'new' });
  if (id === 'new') return <Editor key="new" initial={{ id: '', revision: 0, name: '', message: '', segment: '', entries: [] }} />;
  if (query.isError) return <p role="alert">{apiErrorMessage(query.error, t.common.httpError)} <Button onClick={() => void query.refetch()}>{locale === 'en' ? 'Retry' : 'Coba lagi'}</Button></p>;
  if (!query.data) return <p role="status">{t.common.shell.loading}</p>;
  return <Editor key={id} initial={query.data} />;
}

function Editor({ initial }: { initial: Draft }) {
  const { t, locale } = useT();
  const router = useRouter();
  const cache = useQueryClient();
  const en = locale === 'en';
  const [form, setForm] = useState(initial);
  const [dirty, setDirty] = useState(!initial.id);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [conflict, setConflict] = useState(false);
  const [counts, setCounts] = useState<Counts | null>(null);
  const [saved, setSaved] = useState(false);
  const id = useRef(initial.id);

  const change = (patch: Partial<Draft>) => {
    setForm(old => ({ ...old, ...patch }));
    setDirty(true); setSaved(false); setCounts(null); setError('');
  };
  const editContact = (i: number, patch: Partial<Contact>) =>
    change({ entries: form.entries.map((entry, index) => index === i ? { ...entry, ...patch } : entry) });

  async function run(action: 'save' | 'simulate' | 'reload') {
    setBusy(true); setError(''); setSaved(false); setCounts(null);
    try {
      if (action === 'reload') {
        setForm(await readDraft(id.current)); setDirty(false); setConflict(false);
      } else if (action === 'save') {
        id.current ||= randomUuid();
        const row = await saveDraft({ ...form, id: id.current });
        cache.setQueryData(['broadcast-draft', row.id], row);
        await cache.invalidateQueries({ queryKey: ['broadcast-drafts'] });
        setForm(row); setDirty(false); setConflict(false); setSaved(true);
        if (!initial.id) router.replace(`/broadcasts/${row.id}`);
      } else {
        const result = await simulate(form.id, form.revision);
        setCounts(result.counts);
      }
    } catch (err) {
      setError(apiErrorMessage(err, t.common.httpError));
      if (err instanceof ApiError && err.status === 409) setConflict(true);
    } finally { setBusy(false); }
  }

  const segments = [...new Set(form.entries.map(entry => entry.segment.trim()).filter(Boolean))];
  if (form.segment && !segments.includes(form.segment)) segments.push(form.segment);
  const metrics: [keyof Counts, string][] = [
    ['rows_in_segment', en ? 'Rows in selected segment' : 'Baris dalam segmen'],
    ['invalid', en ? 'Invalid numbers' : 'Nomor tidak valid'],
    ['duplicates', en ? 'Duplicate rows' : 'Baris duplikat'],
    ['unique_contacts', en ? 'Distinct valid numbers' : 'Nomor valid unik'],
    ['opted_out', en ? 'Withdrawn or stopped' : 'Menolak atau sudah berhenti'],
    ['missing_consent', en ? 'No permission reference' : 'Tanpa referensi izin promosi'],
    ['candidates', en ? 'Potential recipients' : 'Calon penerima'],
    ['sent', en ? 'Messages sent' : 'Pesan terkirim'],
  ];
  return <div className="mx-auto max-w-4xl space-y-5">
    <header className="space-y-2">
      <Link className="inline-flex min-h-11 items-center text-sm underline" href="/broadcasts">{en ? 'All drafts' : 'Semua draf'}</Link>
      <h2 className="vn-page-title">{en ? 'Broadcast draft' : 'Draf broadcast'}</h2>
      <p className="text-sm text-muted-foreground">{en ? 'Simulation only. WhatsApp sends zero messages.' : 'Mode simulasi. Jumlah pesan yang dikirim ke WhatsApp selalu nol.'}</p>
    </header>
    <fieldset disabled={busy} className="space-y-4 rounded-xl border border-border bg-card p-4 sm:p-6">
      <label className={labelClass}>{en ? 'Draft name' : 'Nama draf'}
        <input className={inputClass} maxLength={100} value={form.name} onChange={e => change({name: e.target.value})} />
      </label>
      <label className={labelClass}>{en ? 'Message preview' : 'Isi pesan'}
        <textarea className={inputClass} rows={3} maxLength={4096} value={form.message} onChange={e => change({message: e.target.value})} />
      </label>
      <h2 className="font-semibold">{en ? 'Audience' : 'Audiens'}</h2>
      <p className="text-sm text-muted-foreground">{en ? 'Use a reference to recorded permission for WhatsApp promotions, such as a form receipt ID. An incoming call or chat does not grant marketing permission.' : 'Gunakan referensi izin promosi WhatsApp, misalnya ID formulir persetujuan. Panggilan atau chat pelanggan saja belum memberikan izin promosi.'}</p>
      {form.entries.map((entry, i) => <fieldset key={i} className="grid gap-3 rounded-lg border border-border p-3 sm:grid-cols-2">
        <legend className="px-1 text-sm font-medium">{en ? 'Contact' : 'Kontak'} {i + 1}</legend>
        <label className={labelClass}>{en ? 'WhatsApp number' : 'Nomor WhatsApp'}
          <input className={inputClass} inputMode="tel" maxLength={48} value={entry.number} onChange={e => editContact(i, {number: e.target.value})} /></label>
        <label className={labelClass}>{en ? 'Segment label' : 'Label segmen'}
          <input className={inputClass} maxLength={80} value={entry.segment} onChange={e => editContact(i, {segment: e.target.value})} /></label>
        <label className={labelClass}>{en ? 'Marketing permission' : 'Izin promosi'}
          <select className={inputClass} value={entry.consent} onChange={e => editContact(i, {consent: e.target.value as Contact['consent']})}>
            <option value="unknown">{en ? 'Unknown' : 'Belum diketahui'}</option>
            <option value="yes">{en ? 'Permission recorded' : 'Ada catatan persetujuan'}</option>
            <option value="withdrawn">{en ? 'Declined or withdrawn' : 'Menolak atau mencabut izin'}</option>
          </select></label>
        {entry.consent === 'yes' && <label className={labelClass}>{en ? 'Permission reference' : 'Referensi persetujuan'}
          <input className={inputClass} maxLength={160} value={entry.reference} onChange={e => editContact(i, {reference: e.target.value})} /></label>}
        <Button variant="outline" className="min-h-11 justify-self-start" onClick={() => change({ entries: form.entries.filter((_, index) => i !== index) })}>{en ? 'Remove contact' : 'Hapus kontak'}</Button>
      </fieldset>)}
      <Button variant="outline" className="min-h-11" disabled={form.entries.length >= 1000} onClick={() => change({ entries: [...form.entries, { ...blankContact }] })}>
        {en ? 'Add contact' : 'Tambah kontak'}
      </Button>
      <label className={labelClass}>{en ? 'Simulate segment' : 'Segmen untuk simulasi'}
        <select className={inputClass} value={form.segment} onChange={e => change({segment: e.target.value})}>
          <option value="">{en ? 'All contacts in draft' : 'Semua kontak dalam draf'}</option>
          {segments.map(tag => <option key={tag}>{tag}</option>)}
        </select>
      </label>
      <div className="flex flex-wrap gap-2">
        <Button className="min-h-11" disabled={!dirty || conflict || !form.name.trim() || !form.message.trim()} onClick={() => void run('save')}>{en ? 'Save draft' : 'Simpan draf'}</Button>
        <Button className="min-h-11" variant="outline" disabled={!form.id || dirty || conflict} onClick={() => void run('simulate')}>{en ? 'Simulate audience' : 'Simulasikan audiens'}</Button>
      </div>
    </fieldset>
    {saved && <p role="status">{en ? 'Draft saved.' : 'Draf tersimpan.'}</p>}
    {error && <p role="alert">{error} {conflict && <Button onClick={() => void run('reload')}>{en ? 'Load saved version' : 'Muat versi tersimpan'}</Button>}</p>}
    {counts && <section role="status" className="space-y-3 rounded-xl border border-border bg-card p-4">
      <h2 className="font-semibold">{en ? 'Simulation results' : 'Hasil simulasi'}</h2>
      <p className="text-sm text-muted-foreground">{en ? 'Based on your permission references and the opt-outs recorded by Voice Now.' : 'Berdasarkan referensi izin dari bisnis Anda dan opt-out yang tercatat di Voice Now.'}</p>
      <dl className="grid gap-3 sm:grid-cols-2">{metrics.map(([key, label]) => <div key={key} className="flex justify-between gap-3 border-b border-border py-1 text-sm"><dt>{label}</dt><dd className="font-semibold tabular-nums">{counts[key]}</dd></div>)}</dl>
    </section>}
  </div>;
}
