'use client';

import { useQuery } from '@tanstack/react-query';
import { apiFetch } from '@/lib/api';
import { useT } from '@/lib/i18n/use-t';
type Metrics = { due:number; final_recorded:number; final_on_time:number; customer_ack_reported:number; provider_received:number; confirmed_received_on_time:number; oldest_open_request:string|null; uncertain:number; oldest_deadline:string|null; no_turn_calls:number; no_turn_followed_up:number };
export function PromiseMetrics() {
  const en = useT().locale === 'en';
  const q = useQuery({ queryKey:['promise-metrics'],queryFn:()=>apiFetch<Metrics>('/api/ticket-promises/metrics'), refetchInterval:60000 });
  const m=q.data;
  if (!m || (!m.due && !m.oldest_deadline && !m.oldest_open_request && !m.no_turn_calls)) return null;
  const entries = [
    [en?'Receipt confirmed on time':'Terbukti diterima tepat waktu',m.due ? m.confirmed_received_on_time+' / '+m.due : '—'],
    [en?'Final sent or logged on time':'Jawaban dikirim atau dicatat tepat waktu',m.due ? m.final_on_time+' / '+m.due : '—'],
    [en?'Received by channel':'Diterima menurut kanal',m.provider_received],
    [en?'Customer receipt recorded by staff':'Pelanggan mengakui penerimaan lewat staf',m.customer_ack_reported],
    [en?'Uncertain sends':'Pengiriman belum pasti',m.uncertain],
    [en?'Oldest open request':'Permintaan terbuka tertua',m.oldest_open_request?new Date(m.oldest_open_request).toLocaleString(en?'en':'id'):'—'],
    [en?'Earliest open deadline':'Tenggat terbuka paling awal',m.oldest_deadline?new Date(m.oldest_deadline).toLocaleString(en?'en':'id'):'—'],
    [en?'Zero-turn calls followed up':'Panggilan tanpa giliran yang ditindaklanjuti',m.no_turn_followed_up+' / '+m.no_turn_calls],
  ];
  return <section className="space-y-3 rounded-lg border bg-card p-4" aria-label={en?'Follow-up performance':'Kinerja tindak lanjut'}>
    <h2 className="font-semibold">{en?'Follow-up · 30 days':'Tindak lanjut · 30 hari'}</h2>
    <dl className="grid grid-cols-2 gap-3 md:grid-cols-3">{entries.map(([label,value])=><div key={label}><dt className="text-sm text-muted-foreground">{label}</dt><dd className="text-lg font-medium">{value}</dd></div>)}</dl>
  </section>;
}
