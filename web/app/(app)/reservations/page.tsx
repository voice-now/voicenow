'use client';

import { SetupEmptyState } from '@/components/dashboard/setup-empty-state';
import { useQuery } from '@tanstack/react-query';
import { fetchTeamSelf } from '@/lib/team';
import { Suspense, useEffect, useMemo, useRef, useState, useSyncExternalStore } from 'react';
import Link from 'next/link';
import { useSearchParams } from 'next/navigation';
import { toast } from 'sonner';
import { CalendarDays, ChevronLeft, ChevronRight, Download } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';
import { EmptyState } from '@/components/ui/empty-state';
import { ConsoleIllustration } from '@/components/vn/console-state';
import { useActivation } from '@/lib/dashboard/use-activation';
import { ErrorState } from '@/components/ui/error-state';
import { Input } from '@/components/ui/input';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from '@/components/ui/sheet';
import { Skeleton } from '@/components/ui/skeleton';
import { StatusBadge, type StatusBadgeVariant } from '@/components/vn/status-badge';
import { apiFetch } from '@/lib/api';
import { getBookingPwaUrl } from '@/lib/booking-pwa-url';
import { csvDateTime, EXPORT_ROW_CAP, useCsvExport, zonedHeader } from '@/lib/csv';
import { Table } from 'antd';

import { useReservations, useUpdateTicket, type Reservation } from '@/lib/queries';
import { apiErrorMessage } from '@/lib/i18n/errors';
import { useT } from '@/lib/i18n/use-t';
import { useFmt } from '@/lib/i18n/use-fmt';
import { WaMessagesPanel } from '../operations/components/wa-messages-panel';
import { PromiseQueue, TicketPromise } from '@/components/operations/ticket-promise';

// `key` adalah kunci status kanonik — dipakai untuk filter DAN untuk lookup label.
function statusBadge(status?: string): { variant: StatusBadgeVariant; key: 'confirmed' | 'pending' | 'done' | 'cancelled' } {
  const s = (status ?? '').toLowerCase();
  if (s === 'dikonfirmasi' || s === 'confirmed') return { variant: 'green', key: 'confirmed' };
  if (s === 'selesai' || s === 'done' || s === 'completed') return { variant: 'gray', key: 'done' };
  if (s === 'dibatalkan' || s === 'cancelled' || s === 'canceled') return { variant: 'red', key: 'cancelled' };
  return { variant: 'amber', key: 'pending' };
}

const COPY = {
  id: {
    eyebrow: 'Dari permintaan ke keputusan',
    subtitle: 'Tinjau permintaan yang dicatat agen, lalu putuskan dan kabari pelanggan. Voice Now tidak memeriksa ketersediaan — tim Anda yang memutuskan.',
    listTitle: 'Permintaan pelanggan',
    search: 'Cari nama, nomor, atau catatan',
    all: 'Semua status',
    count: (n: number, tz: string) => `${n} permintaan · waktu ${tz}`,
    cols: { customer: 'Pelanggan', when: 'Tanggal & jam', pax: 'Jumlah', origin: 'Asal', status: 'Status' },
    review: 'Tinjau',
    people: 'orang',
    waName: 'nama profil WhatsApp',
    said: (s: string) => `disebut “${s}”`,
    unclear: (s: string) => `“${s}” — perlu klarifikasi`,
    noDate: 'Tanggal belum tercatat',
    noTime: 'jam belum tercatat',
    origin: { call: 'Panggilan', chat: 'Chat WhatsApp', call_unlinked: 'Panggilan · catatan panggilan belum tersinkron', manual: 'Dicatat manual', legacy: 'Reservasi lama' },
    prev: 'Sebelumnya', next: 'Berikutnya', page: (p: number, n: number) => `Halaman ${p} dari ${n}`,
    emptyTitle: 'Belum ada permintaan reservasi',
    emptyDesc: 'Permintaan yang dicatat agen dari panggilan akan muncul di sini.',
    emptyFiltered: 'Tidak ada permintaan yang cocok dengan pencarian atau status ini.',
    clear: 'Hapus filter',
    rules: 'Aturan reservasi',
    sheetTitle: 'Tinjau permintaan',
    sheetDesc: 'Periksa detail, lalu tentukan tindak lanjut.',
    notFound: 'Permintaan ini tidak ditemukan atau bukan milik bisnis ini.',
    fields: { date: 'Tanggal', time: 'Jam', pax: 'Jumlah orang', origin: 'Asal', notes: 'Catatan pelanggan' },
    relativeNote: (said: string, at: string, tz: string) => `Pelanggan menyebut “${said}”; tanggal dihitung dari waktu permintaan dicatat (${at}, ${tz}).`,
    unclearNote: (said: string) => `Tanggal disebut “${said}” dan tidak dapat dipastikan. Minta klarifikasi sebelum mengonfirmasi.`,
    agentSummary: 'Ringkasan otomatis dari panggilan',
    agentSummaryNote: 'Dicatat apa adanya oleh agen; bisa berisi pengulangan ucapan. Pesan ke pelanggan tidak menyalin teks ini.',
    noFollowup: 'Tindak lanjut WhatsApp hanya tersedia untuk permintaan yang dicatat agen.',
    statusTitle: 'Ubah status tanpa mengirim pesan',
    statusHelp: 'Gunakan setelah Anda menghubungi pelanggan sendiri. Tidak ada pesan yang dikirim.',
    statusLabel: 'Status permintaan',
    statusOptions: { open: 'Perlu konfirmasi', confirmed: 'Dikonfirmasi', completed: 'Selesai', cancelled: 'Dibatalkan' } as Record<string, string>,
    save: 'Simpan status', saving: 'Menyimpan…', saved: 'Status disimpan. Pelanggan tidak menerima pesan.',
  },
  en: {
    eyebrow: 'From request to decision',
    subtitle: 'Review requests recorded by the agent, then decide and let the customer know. Voice Now does not check availability — your team decides.',
    listTitle: 'Customer requests',
    search: 'Search name, number, or notes',
    all: 'All statuses',
    count: (n: number, tz: string) => `${n} requests · times in ${tz}`,
    cols: { customer: 'Customer', when: 'Date & time', pax: 'Party', origin: 'Source', status: 'Status' },
    review: 'Review',
    people: 'people',
    waName: 'WhatsApp profile name',
    said: (s: string) => `said “${s}”`,
    unclear: (s: string) => `“${s}” — needs clarification`,
    noDate: 'No date recorded',
    noTime: 'no time recorded',
    origin: { call: 'Call', chat: 'WhatsApp chat', call_unlinked: 'Call · call record not synced yet', manual: 'Added manually', legacy: 'Legacy reservation' },
    prev: 'Previous', next: 'Next', page: (p: number, n: number) => `Page ${p} of ${n}`,
    emptyTitle: 'No reservation requests yet',
    emptyDesc: 'Requests the agent records from calls will appear here.',
    emptyFiltered: 'No requests match this search or status.',
    clear: 'Clear filters',
    rules: 'Reservation rules',
    sheetTitle: 'Review request',
    sheetDesc: 'Check the details, then choose the follow-up.',
    notFound: "This request wasn't found or doesn't belong to this business.",
    fields: { date: 'Date', time: 'Time', pax: 'Party size', origin: 'Source', notes: 'Customer notes' },
    relativeNote: (said: string, at: string, tz: string) => `The customer said “${said}”; the date is counted from when the request was recorded (${at}, ${tz}).`,
    unclearNote: (said: string) => `The date was given as “${said}” and can't be determined. Ask to clarify before confirming.`,
    agentSummary: 'Automatic call summary',
    agentSummaryNote: 'Recorded as-is by the agent; may repeat what was said. Messages to the customer never copy this text.',
    noFollowup: 'WhatsApp follow-up is only available for requests recorded by the agent.',
    statusTitle: 'Change status without sending a message',
    statusHelp: 'Use this after contacting the customer yourself. No message is sent.',
    statusLabel: 'Request status',
    statusOptions: { open: 'Needs confirmation', confirmed: 'Confirmed', completed: 'Completed', cancelled: 'Cancelled' } as Record<string, string>,
    save: 'Save status', saving: 'Saving…', saved: 'Status saved. The customer received no message.',
  },
};
type Copy = (typeof COPY)['id'];

function subscribeNarrow(cb: () => void) {
  const m = window.matchMedia('(max-width: 600px)');
  m.addEventListener('change', cb);
  return () => m.removeEventListener('change', cb);
}

function customerName(r: Reservation): string {
  return r.customer_name || r.caller_label || (r.nama ? r.nama.replace(/^~\s*/, '') : '');
}

function displayName(r: Reservation): string {
  return customerName(r) || '-';
}

function originKey(r: Reservation): keyof Copy['origin'] {
  if (r.origin) return r.origin;
  return r.call_id && r.call_id !== 'dashboard' ? 'legacy' : 'manual';
}

/** Filter daftar = filter CSV: status kanonik + pencarian nama/nomor/catatan. */
function matchesRequest(r: Reservation, q: string, status: string): boolean {
  return (status === 'all' || statusBadge(r.status).key === status)
    && (!q || [displayName(r), r.nama, r.caller_label, r.catatan, r.kebutuhan].some((v) => v?.toLocaleLowerCase().includes(q)));
}

/** SQLite `datetime('now')` = UTC tanpa penanda zona; tandai agar browser mengonversinya. */
function asUtc(s: string): string {
  return `${s.replace(' ', 'T')}${/Z|[+-]\d\d:?\d\d$/.test(s) ? '' : 'Z'}`;
}

// ponytail: mirrors the 500-ticket window of _project_tickets_as_reservations
// (src/storage.py, ORDER BY id DESC LIMIT 500); /api/reservations has no paging,
// so reaching it means older requests may be missing. Real paging needs a backend change.
const TICKET_WINDOW = 500;
// ponytail: the screen holds the newest LIST_CAP rows; one extra row is fetched only to
// know whether older ones exist (then the note says so). Real paging needs a backend change.
const LIST_CAP = 200;

export default function ReservationsPage() {
  const { t } = useT();
  const team = useQuery({ queryKey: ['team-self'], queryFn: fetchTeamSelf, retry: false });
  if (team.data?.actor?.role === 'staff') return <Suspense fallback={null}><ReservationsWorkspace /></Suspense>;
  if (team.data?.actor?.role === 'owner') return <Suspense fallback={null}><OwnerReservations /></Suspense>;
  return <p role="status">{team.isPending ? t.common.shell.loading : t.common.httpError.forbidden}</p>;
}

function OwnerReservations() {
  const {t} = useT();
  const { setup, loading } = useActivation();
  if (setup) return <SetupEmptyState kind="requests" pageTitle={t.common.nav.items.reservations} />;
  return <ReservationsWorkspace setupLoading={loading} />;
}

function ReservationsWorkspace({ setupLoading = false }: { setupLoading?: boolean }) {
  const { t, locale } = useT();
  const c = COPY[locale === 'en' ? 'en' : 'id'];
  const fmt = useFmt();
  const sp = useSearchParams();
  // Drawer = state lokal (dibaca dari URL saat mount) yang dicerminkan ke URL
  // via history.replaceState: reload/tautan Inbox membuka tinjauan yang sama,
  // tanpa navigasi router berturut-turut yang kadang tidak memperbarui state.
  const requestedChallenge = sp.get('booking_challenge');
  const issuedChallenge = useRef('');
  useEffect(() => {
    if (!requestedChallenge || !/^[a-f0-9]{64}$/.test(requestedChallenge) || issuedChallenge.current === requestedChallenge) return;
    issuedChallenge.current = requestedChallenge;
    void apiFetch<{code: string; booking_pwa_url: string}>('/api/booking/handoff', {
      method: 'POST', body: JSON.stringify({ challenge: requestedChallenge }),
    }).then(data => {
      const target = new URL('/login', data.booking_pwa_url);
      target.hash = new URLSearchParams({ booking_code: data.code }).toString();
      window.location.replace(target.toString());
    }).catch(() => toast.error('Sesi Booking belum dapat dibuka. Silakan masuk kembali.'));
  }, [requestedChallenge]);
  const [review, setReview] = useState(() => ({ ticket: Number(sp.get('ticket')) || null, call: sp.get('call') }));
  const [query, setQuery] = useState('');
  const [statusFilter, setStatusFilter] = useState('all');
  const [page, setPage] = useState(1);
  const narrow = useSyncExternalStore(subscribeNarrow, () => window.matchMedia('(max-width: 600px)').matches, () => false);
  const { data, isPending, isError, refetch } = useReservations({ limit: String(LIST_CAP + 1) });
  const bookingAddon = useQuery({
    queryKey: ['booking-addon-status'],
    queryFn: () => apiFetch<{ entitled: boolean; booking_pwa_url: string }>('/api/booking/status'),
    retry: false,
  });
  const listCapped = (data?.length ?? 0) > LIST_CAP;
  const capNote = (s: string) => s.replace('{n}', fmt.num(LIST_CAP));

  const all = useMemo(() => {
    const rank = (r: Reservation) => (statusBadge(r.status).key === 'pending' ? 0 : 1);
    // API = terbaru dulu; potong sebelum diurutkan ulang agar yang tersisa tetap LIST_CAP terbaru.
    return (data ?? []).slice(0, LIST_CAP).sort((a, b) => rank(a) - rank(b) || String(b.created_at ?? '').localeCompare(String(a.created_at ?? '')));
  }, [data]);
  const counts = useMemo(() => {
    const out: Record<string, number> = { all: all.length, pending: 0, confirmed: 0, done: 0, cancelled: 0 };
    for (const r of all) out[statusBadge(r.status).key] += 1;
    return out;
  }, [all]);
  const q = query.trim().toLocaleLowerCase();
  const rows = useMemo(() => all.filter((r) => matchesRequest(r, q, statusFilter)), [all, q, statusFilter]);
  const size = narrow ? 4 : 8;
  const pages = Math.max(1, Math.ceil(rows.length / size));
  const current = Math.min(page, pages);
  const visible = rows.slice((current - 1) * size, current * size);
  const tz = all.find((r) => r.tz)?.tz ?? 'WITA';

  const inList = review.ticket
    ? all.find((r) => r.ticket_id === review.ticket)
    : review.call ? all.find((r) => r.call_id === review.call) : undefined;
  // LF-081: a deep-linked request that is not in the list (older than the newest
  // LIST_CAP rows, or not a booking) is fetched on its own instead of "not found".
  const single = useReservations(
    review.ticket ? { ticket: String(review.ticket), limit: '1' } : { call: review.call ?? '', limit: '1' },
    !!(review.ticket || review.call) && !isPending && !isError && !inList);
  const selected = inList ?? single.data?.[0];
  const sheetOpen = !!(review.ticket || review.call);
  const returnFocus = useRef<number | null>(null);
  const openReview = (r: Reservation) => {
    returnFocus.current = r.ticket_id ?? null;
    setReview({ ticket: r.ticket_id ?? null, call: null });
    window.history.replaceState(null, '', `/reservations?ticket=${r.ticket_id}`);
  };
  const closeReview = () => {
    setReview({ ticket: null, call: null });
    window.history.replaceState(null, '', '/reservations');
  };

  const when = (r: Reservation) => {
    if (r.date) {
      const day = fmt.date(`${r.date}T00:00:00`, { weekday: 'short', day: 'numeric', month: 'short', year: 'numeric' });
      return { main: `${day} · ${r.time ? `${r.time} ${r.tz ?? ''}`.trim() : c.noTime}`, sub: r.date_basis === 'relative' && r.date_said ? c.said(r.date_said) : '', warn: false };
    }
    if (r.date_basis === 'unclear' && r.date_said) return { main: c.unclear(r.date_said), sub: r.time ? `${r.time} ${r.tz ?? ''}` : '', warn: true };
    if (r.date_basis === 'missing') return { main: c.noDate, sub: r.time ? `${r.time} ${r.tz ?? ''}` : '', warn: true };
    return { main: r.tanggal || '-', sub: '', warn: false }; // reservasi lama (tabel reservations)
  };
  const statusLabel = (key: string) => (t.common.reservationStatus as Record<string, string>)[key] ?? key;
  const filtered = !!query || statusFilter !== 'all';
  const showEmptyIllustration = !setupLoading && !filtered && data?.length === 0;

  // CSV = semua permintaan yang cocok dengan pencarian + status saat klik (bukan halaman
  // aktif; daftar di layar memuat 200 terbaru), data segar dari /api/reservations.
  const exportCsv = useCsvExport('tickets', async (signal) => {
    const source = await apiFetch<Reservation[]>('/api/reservations', { params: { limit: String(EXPORT_ROW_CAP + 1) }, signal });
    const fetched = Array.isArray(source) ? source : [];
    const list = fetched.slice(0, EXPORT_ROW_CAP);
    const matched = list.filter((r) => matchesRequest(r, q, statusFilter));
    const k = t.ops.reservations.csv;
    return {
      header: [k.id, zonedHeader(k.recordedAt), k.customer, k.date, k.time, k.said, k.pax, k.origin, k.status, k.notes, k.summary],
      rows: matched.map((r) => [
        r.ticket_id ?? r.id, // nomor permintaan; `id` tiket proyeksi = kunci internal 'ticket:<n>'
        r.created_at ? csvDateTime(asUtc(r.created_at)) : '',
        !r.customer_name && r.caller_label ? `${r.caller_label} (${c.waName})` : customerName(r),
        r.date ?? '', // tanggal lokal bisnis, tidak digeser zona
        r.time ? `${r.time} ${r.tz ?? ''}`.trim() : '',
        r.tanggal ?? '', // kata-kata pelanggan apa adanya ("besok 18.00")
        r.pax ?? null,
        c.origin[originKey(r)],
        statusLabel(statusBadge(r.status).key),
        r.catatan ?? '',
        r.kebutuhan ?? '',
      ]),
      // Sumber terpotong (5000 baris / 500 tiket): pemberitahuan menyebut baris yang benar-benar
      // ada di file — bukan angka batasnya (filter, dan baris reservasi lama di luar jendela tiket).
      capped: fetched.length > EXPORT_ROW_CAP || list.filter((r) => r.ticket_id).length >= TICKET_WINDOW
        ? matched.length : undefined,
    };
  });

  // Empty state 17 Nov: selama tenant belum aktif, halaman kerja menunjuk ke langkah persiapan.


  return (
    <div className="min-w-0 space-y-4 xl:space-y-5">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0 max-w-2xl">
          <p className="text-sm leading-relaxed text-muted-foreground">{c.subtitle}</p>
        </div>
        <Button variant="outline" className="min-h-11" asChild><Link href="/agents/config">{c.rules}</Link></Button>
      </div>

      <PromiseQueue onOpen={ticket => {
        setReview({ ticket, call: null });
        window.history.replaceState(null, '', '/reservations?ticket=' + ticket);
      }} />
      <Card className="shadow-none">
        <CardContent className="space-y-4 p-5 xl:p-6">
          <h2 className="text-[17px] font-semibold">{c.listTitle}</h2>
          {bookingAddon.data?.entitled ? (
            <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-teal-200 bg-teal-50/70 px-4 py-3 text-sm">
              <span className="text-foreground">
                Add-on <strong>Buku Reservasi</strong> aktif. Kelola jadwal, kapasitas, dan persetujuan reservasi di Buku Reservasi.
              </span>
              <a
                href={new URL('/login?from=voice', bookingAddon.data.booking_pwa_url || getBookingPwaUrl()).toString()}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center rounded-lg bg-teal-700 px-3 py-1.5 text-xs font-medium text-white no-underline hover:bg-teal-800"
              >
                Buka Buku Reservasi
              </a>
            </div>
          ) : null}
          <div className="flex flex-col gap-3 sm:flex-row sm:items-center">
            <Input type="search" className="min-h-11 text-base sm:min-w-0 sm:flex-1 sm:text-sm focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[hsl(var(--ring))]" placeholder={c.search} aria-label={c.search} value={query} onChange={(e) => { setQuery(e.target.value); setPage(1); }} />
            <Select value={statusFilter} onValueChange={(v) => { setStatusFilter(v); setPage(1); }}>
              <SelectTrigger aria-label={t.ops.reservations.filterLabel} className="min-h-11 sm:w-[220px] sm:shrink-0"><SelectValue /></SelectTrigger>
              <SelectContent>
                <SelectItem value="all">{c.all} ({counts.all})</SelectItem>
                {(['pending', 'confirmed', 'done', 'cancelled'] as const).map((k) => <SelectItem key={k} value={k}>{statusLabel(k)} ({counts[k]})</SelectItem>)}
              </SelectContent>
            </Select>
            <Button variant="outline" className="min-h-11 sm:shrink-0" onClick={() => void exportCsv.start()} loading={exportCsv.busy}
              disabled={isPending || isError || rows.length === 0} aria-describedby="reservations-export-hint">
              {!exportCsv.busy && <Download aria-hidden />}
              {exportCsv.busy ? t.ops.csvExport.busy : t.ops.csvExport.button}
            </Button>
          </div>
          <div className="space-y-1 text-xs leading-relaxed text-muted-foreground">
            {!isPending && !isError && <p aria-live="polite">{c.count(rows.length, tz)}</p>}
            {!isPending && !isError && listCapped && <p>{capNote(t.ops.reservations.listCapped)}</p>}
            <p id="reservations-export-hint">{t.ops.reservations.exportHint}</p>
            <p role="status" className="font-medium text-foreground">{exportCsv.notice}</p>
          </div>

          {isPending ? (
            <div className="space-y-2" aria-label={t.ops.reservations.loadingLabel}>{Array.from({ length: 4 }).map((_, i) => <Skeleton key={i} className="h-16 w-full rounded-xl" />)}</div>
          ) : isError ? (
            <ErrorState message={t.ops.reservations.error} onRetry={() => refetch()} />
          ) : rows.length === 0 ? (
            <EmptyState icon={CalendarDays} title={filtered ? c.emptyFiltered : c.emptyTitle} description={filtered ? '' : c.emptyDesc}
              illustration={showEmptyIllustration ? <ConsoleIllustration kind="requests-waiting" animate className="mb-4" /> : undefined}
              action={filtered ? <Button variant="outline" className="min-h-11" onClick={() => { setQuery(''); setStatusFilter('all'); }}>{c.clear}</Button> : undefined} />
          ) : narrow ? (
            <ul className="space-y-2.5">
              {visible.map((r) => {
                const b = statusBadge(r.status); const w = when(r);
                return (
                  <li key={r.id} className="rounded-xl border p-4">
                    <div className="flex items-start justify-between gap-2">
                      <div className="min-w-0">
                        <p className="break-words font-medium">{displayName(r)}</p>
                        {!r.customer_name && r.caller_label && <p className="text-xs text-muted-foreground">{c.waName}</p>}
                      </div>
                      <StatusBadge variant={b.variant}>{statusLabel(b.key)}</StatusBadge>
                    </div>
                    <p className={`mt-2 text-sm ${w.warn ? 'text-warning' : ''}`}>{w.main}</p>
                    <p className="flex flex-wrap gap-x-2 text-xs text-muted-foreground">
                      {[w.sub, r.pax ? `${r.pax} ${c.people}` : '', c.origin[originKey(r)]].filter(Boolean).map((m, i) => <span key={i}>{m}</span>)}
                    </p>
                    {r.ticket_id ? <Button id={`review-${r.ticket_id}`} variant="outline" className="mt-3 min-h-11 w-full" onClick={() => openReview(r)}>{c.review}</Button> : null}
                  </li>
                );
              })}
            </ul>
          ) : (
            <Table<Reservation>
              rowKey="id"
              size="middle"
              dataSource={visible}
              pagination={false}
              scroll={{ x: 720 }}
              rowClassName={(r) =>
                [selected?.id === r.id ? 'bg-[hsl(var(--accent))]' : '', "cursor-pointer focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[hsl(var(--ring))]"].join(' ')
              }
              onRow={(r) => ({
                // OPS-06a — baris list 64px sebagai tinggi minimum; sel dua baris
                // (nama + catatan/tanggal) tetap boleh lebih tinggi.
                style: { height: 64 },
                onClick: () => openReview(r),
                onKeyDown: (e) => {
                  if (e.key === 'Enter' || e.key === ' ') {
                    e.preventDefault();
                    openReview(r);
                  }
                },
                tabIndex: 0,
                role: 'button',
                'aria-label': displayName(r),
              })}
              columns={[
                {
                  title: c.cols.customer,
                  key: 'customer',
                  render: (_: unknown, r: Reservation) => (
                    <div className="min-w-0">
                      <p className="font-medium">{displayName(r)}</p>
                      {!r.customer_name && r.caller_label ? (
                        <p className="text-xs text-muted-foreground">{c.waName}</p>
                      ) : r.catatan ? (
                        <p className="max-w-[260px] truncate text-xs text-muted-foreground">{r.catatan}</p>
                      ) : null}
                    </div>
                  ),
                },
                {
                  title: c.cols.when,
                  key: 'when',
                  render: (_: unknown, r: Reservation) => {
                    const w = when(r);
                    return (
                      <div>
                        <p className={w.warn ? 'text-[hsl(var(--warning))]' : ''}>{w.main}</p>
                        {w.sub ? <p className="text-xs text-muted-foreground">{w.sub}</p> : null}
                      </div>
                    );
                  },
                },
                {
                  title: c.cols.pax,
                  key: 'pax',
                  render: (_: unknown, r: Reservation) => (r.pax ? `${r.pax} ${c.people}` : null),
                },
                {
                  title: c.cols.origin,
                  key: 'origin',
                  render: (_: unknown, r: Reservation) => (
                    <span className="text-xs">{c.origin[originKey(r)]}</span>
                  ),
                },
                {
                  title: c.cols.status,
                  key: 'status',
                  render: (_: unknown, r: Reservation) => {
                    const b = statusBadge(r.status);
                    return <StatusBadge variant={b.variant}>{statusLabel(b.key)}</StatusBadge>;
                  },
                },
                {
                  title: <span className="sr-only">{c.review}</span>,
                  key: 'action',
                  align: 'right',
                  render: (_: unknown, r: Reservation) =>
                    r.ticket_id ? (
                      <Button
                        id={`review-${r.ticket_id}`}
                        variant="outline"
                        className="min-h-11"
                        onClick={(e) => {
                          e.stopPropagation();
                          openReview(r);
                        }}
                      >
                        {c.review}
                      </Button>
                    ) : null,
                },
              ]}
            />
          )}
          {pages > 1 && (
            <nav className="flex items-center justify-between gap-3" aria-label={c.page(current, pages)}>
              <Button variant="outline" className="min-h-11" disabled={current <= 1} onClick={() => setPage(current - 1)}><ChevronLeft aria-hidden />{c.prev}</Button>
              <span className="text-xs text-muted-foreground">{c.page(current, pages)}</span>
              <Button variant="outline" className="min-h-11" disabled={current >= pages} onClick={() => setPage(current + 1)}>{c.next}<ChevronRight aria-hidden /></Button>
            </nav>
          )}
        </CardContent>
      </Card>

      <Sheet open={sheetOpen} onOpenChange={(open) => { if (!open) closeReview(); }}>
        <SheetContent
          className="vn-console !bg-card flex w-full flex-col gap-0 overflow-y-auto p-0 sm:w-[560px] sm:max-w-[560px]"
          onCloseAutoFocus={(e) => {
            const target = document.getElementById(`review-${returnFocus.current ?? selected?.ticket_id}`);
            if (target) { e.preventDefault(); target.focus(); }
          }}
        >
          <SheetHeader className="border-b px-5 pb-4 pt-5 text-left sm:px-6">
            <SheetTitle>{c.sheetTitle}</SheetTitle>
            <SheetDescription className="text-xs">{c.sheetDesc}</SheetDescription>
          </SheetHeader>
          <div className="space-y-5 px-5 py-5 sm:px-6">
            {isPending || single.isLoading ? <Skeleton className="h-40 w-full" />
              : selected ? <ReviewBody r={selected} c={c} when={when(selected)} />
              : isError ? <ErrorState message={t.ops.reservations.error} onRetry={() => refetch()} />
              : single.isError ? <ErrorState message={t.ops.reservations.error} onRetry={() => single.refetch()} />
              : <p role="alert" className="text-sm">{c.notFound}</p>}
          </div>
        </SheetContent>
      </Sheet>
    </div>
  );
}

function ReviewBody({ r, c, when }: { r: Reservation; c: Copy; when: { main: string; sub: string; warn: boolean } }) {
  const { t } = useT();
  const fmt = useFmt();
  const b = statusBadge(r.status);
  const update = useUpdateTicket();
  const base = r.ticket_status ?? 'open';
  // LF-080: a pick made against an older status (e.g. before a WhatsApp confirmation
  // landed) is dropped, so "Save status" can never silently revert the newer decision.
  const [pick, setPick] = useState<{ base: string; value: string } | null>(null);
  const status = pick?.base === base ? pick.value : base;
  const setStatus = (value: string) => setPick({ base, value });
  const date = r.date ? fmt.date(`${r.date}T00:00:00`, { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' }) : when.main;
  const origin = c.origin[originKey(r)] + (r.origin === 'call' && r.call_started_at ? ` · ${fmt.dateTime(asUtc(r.call_started_at))}` : '');
  // LF-044: the note is labelled with the business zone, so format it in that zone (not the browser's).
  const zone = ({ WIB: 'Asia/Jakarta', WITA: 'Asia/Makassar', WIT: 'Asia/Jayapura' } as Record<string, string>)[r.tz ?? ''];
  const recordedAt = r.created_at
    ? fmt.dateTime(asUtc(r.created_at), { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit', ...(zone ? { timeZone: zone } : {}) })
    : '';

  return (
    <>
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="break-words text-base font-semibold">{displayName(r)}</p>
          {!r.customer_name && r.caller_label && <p className="text-xs text-muted-foreground">{c.waName}</p>}
        </div>
        <StatusBadge variant={b.variant}>{(t.common.reservationStatus as Record<string, string>)[b.key]}</StatusBadge>
      </div>
      <dl className="grid grid-cols-2 gap-x-4 gap-y-4 text-sm">
        <div className="col-span-2 sm:col-span-1"><dt className="text-xs text-muted-foreground">{c.fields.date}</dt><dd className={when.warn ? 'text-warning' : ''}>{date}</dd></div>
        <div><dt className="text-xs text-muted-foreground">{c.fields.time}</dt><dd className="tabular-nums">{r.time ? `${r.time} ${r.tz ?? ''}` : r.time_said || '-'}</dd></div>
        <div><dt className="text-xs text-muted-foreground">{c.fields.pax}</dt><dd className="tabular-nums">{r.pax ? `${r.pax} ${c.people}` : '-'}</dd></div>
        <div className="col-span-2 sm:col-span-1"><dt className="text-xs text-muted-foreground">{c.fields.origin}</dt><dd>{origin}</dd></div>
        {r.catatan && <div className="col-span-2"><dt className="text-xs text-muted-foreground">{c.fields.notes}</dt><dd className="whitespace-pre-wrap break-words">{r.catatan}</dd></div>}
      </dl>
      {r.date_basis === 'relative' && r.date_said && <p className="text-xs text-muted-foreground">{c.relativeNote(r.date_said, recordedAt, r.tz ?? '')}</p>}
      {r.date_basis === 'unclear' && r.date_said && <p className="rounded-xl bg-warning-soft px-4 py-2.5 text-xs text-warning">{c.unclearNote(r.date_said)}</p>}
      {r.kebutuhan && (
        <details className="rounded-xl border px-4 py-3 text-sm">
          <summary className="min-h-11 cursor-pointer content-center font-medium">{c.agentSummary}</summary>
          <p className="mt-1 text-xs text-muted-foreground">{c.agentSummaryNote}</p>
          <p className="mt-2 whitespace-pre-wrap break-words">{r.kebutuhan}</p>
        </details>
      )}
      {r.ticket_id && <TicketPromise key={'promise-' + r.ticket_id} ticketId={r.ticket_id} question={r.kebutuhan || ''} zone={r.tz} />}
      {r.ticket_id ? <WaMessagesPanel key={r.ticket_id} ticketId={r.ticket_id} ticketStatus={r.ticket_status} /> : <p className="text-sm text-muted-foreground">{c.noFollowup}</p>}
      {r.ticket_id ? (
        <details className="rounded-xl border px-4 py-3 text-sm">
          <summary className="min-h-11 cursor-pointer content-center font-medium">{c.statusTitle}</summary>
          <p className="mt-1 text-xs text-muted-foreground">{c.statusHelp}</p>
          <div className="mt-3 flex flex-col gap-2 sm:flex-row sm:items-end">
            <label className="flex-1 text-xs text-muted-foreground">{c.statusLabel}
              <Select value={status} onValueChange={setStatus}>
                <SelectTrigger className="mt-1 min-h-11"><SelectValue /></SelectTrigger>
                <SelectContent>{Object.entries(c.statusOptions).map(([k, v]) => <SelectItem key={k} value={k}>{v}</SelectItem>)}</SelectContent>
              </Select>
            </label>
            <Button className="min-h-11" disabled={update.isPending || status === (r.ticket_status ?? 'open')} loading={update.isPending}
              onClick={() => r.ticket_id && update.mutate({ id: r.ticket_id, payload: { status } }, {
                onSuccess: () => toast.success(c.saved),
                onError: (e) => toast.error(apiErrorMessage(e, t.common.httpError)),
              })}>
              {update.isPending ? c.saving : c.save}
            </Button>
          </div>
        </details>
      ) : null}
    </>
  );
}
