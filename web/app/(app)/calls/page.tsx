'use client';

import { SetupEmptyState } from '@/components/dashboard/setup-empty-state';
import { Suspense, useEffect, useMemo, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { useSearchParams } from 'next/navigation';
import { Download, Phone, RefreshCw, Search } from 'lucide-react';
import { Dialog, DialogContent, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import { EmptyState } from '@/components/ui/empty-state';
import { ErrorState } from '@/components/ui/error-state';
import { ConsoleEmptyIllustration } from '@/components/vn/console-state';
import { apiFetch } from '@/lib/api';
import { collectPages, csvDateTime, EXPORT_ROW_CAP, useCsvExport, zonedHeader } from '@/lib/csv';
import { apiErrorMessage } from '@/lib/i18n/errors';
import { useActivation } from '@/lib/dashboard/use-activation';
import { useFmt } from '@/lib/i18n/use-fmt';
import { useT } from '@/lib/i18n/use-t';

import { useAnalyticsSummary, useCallDetail, useCallsList, useCredits, type CallSource, type CallItem, type CallsPage as CallsResponse } from '@/lib/queries';

const PAGE_SIZE = 10;
/** Server membatasi limit=100 per respons; arsip pencarian & CSV berjalan per 100. */
const CALLS_PAGE = 100;

function fetchCallsPage(offset: number, result: string, source: CallSource, signal: AbortSignal): Promise<CallItem[]> {
  const params: Record<string, string> = { limit: String(CALLS_PAGE), source, offset: String(offset), ...(result !== 'all' ? { result } : {}) };
  return apiFetch<CallsResponse>('/api/calls', { params, signal }).then((page) => page?.items ?? []);
}

/** Pencarian = nomor/label penelepon atau ID panggilan — sama untuk daftar dan CSV. */
function matchesCall(x: CallItem, q: string): boolean {
  return !q || (x.caller ?? '').toLowerCase().includes(q) || x.call_id.toLowerCase().includes(q);
}

/** Nilai dikirim ke backend sebagai query `result` — jangan pernah diterjemahkan. */
const RESULT_VALUES = ['all', 'reservasi', 'terjawab', 'tidak_terjawab'] as const;

const RESULT_TONE: Record<CallItem['result'], 'success' | 'info' | 'neutral'> = {
  reservasi: 'success',
  terjawab: 'info',
  tidak_terjawab: 'neutral',
};

/** Panel detail kanan di desktop; dialog hanya di bawah 900px. */
function useIsDesktop(): boolean {
  const [desktop, setDesktop] = useState(false);
  useEffect(() => {
    const mq = window.matchMedia('(min-width: 901px)');
    const apply = () => setDesktop(mq.matches);
    apply();
    mq.addEventListener('change', apply);
    return () => mq.removeEventListener('change', apply);
  }, []);
  return desktop;
}

/** fmt.duration() memberi "0 dtk" untuk kosong; tabel ini tetap ingin em dash. */
function durasi(fmt: ReturnType<typeof useFmt>, sec: number | null | undefined): string {
  return sec && sec > 0 ? fmt.duration(sec) : '-';
}

export default function CallsPage() {
  return <Suspense fallback={null}><CallsWorkspace /></Suspense>;
}

function CallsWorkspace() {
  const { setup: setupPhase, loading: activationLoading } = useActivation();
  const { t } = useT();
  const c = t.ops.calls;
  const fmt = useFmt();
  const sp = useSearchParams();
  const client = useQueryClient();
  const [source, setSource] = useState<CallSource>(() => sp.get('source') === 'archive' ? 'archive' : 'elevenlabs');
  const [result, setResult] = useState<string>('all');
  const [query, setQuery] = useState('');
  const [offset, setOffset] = useState(0);
  // LF-028: tautan dashboard `/calls?call=<id>` langsung membuka detail panggilan itu.
  const [selectedId, setSelectedId] = useState<string | null>(() => sp.get('call'));
  function selectCall(id: string | null, historySource: CallSource = source) {
    setSelectedId(id);
    const params = new URLSearchParams();
    if (historySource === 'archive' || id) params.set('source', historySource);
    if (id) params.set('call', id);
    window.history.replaceState(null, '', params.size ? `/calls?${params}` : '/calls');
  }
  const closeDetail = () => selectCall(null);
  const detailSource = sp.get('call') && !sp.get('source') ? 'auto' : source;
  const listParams = useMemo(
    () => ({ limit: String(PAGE_SIZE), source, offset: String(offset), ...(result !== 'all' ? { result } : {}) }),
    [offset, result, source],
  );
  const list = useCallsList(listParams);
  const { data, isPending, isError, error, refetch } = list;
  const summary = useAnalyticsSummary('30d');

  // INT-UI-03: search mencakup SELURUH arsip (bukan hanya halaman aktif):
  // fetch semua halaman (limit 100) lalu filter client-side — dataset sama
  // dengan CSV. Tanpa query: pakai paging server normal (hemat data).
  const [archive, setArchive] = useState<CallItem[] | null>(null);
  const [archivePending, setArchivePending] = useState(false);
  const [archiveErr, setArchiveErr] = useState<unknown>(null);
  // FUP-06: nonce fetch — Retry harus benar-benar memicu request baru
  // (dulu setQuery(v=>v) tidak pernah mengubah deps effect → retry mati).
  const [fetchNonce, setFetchNonce] = useState(0);
  const q = query.trim().toLowerCase();
  // FUP-06: debounce ketikan — mengunduh seluruh arsip untuk TIAP keystroke
  // boros; result/nonce tetap langsung (filter & retry tanpa jeda).
  const [debouncedQ, setDebouncedQ] = useState(q);
  useEffect(() => {
    const t = setTimeout(() => setDebouncedQ(q), 300);
    return () => clearTimeout(t);
  }, [q]);
  useEffect(() => {
    if (!debouncedQ) {
      setArchive(null);
      setArchiveErr(null);
      setArchivePending(false);
      return;
    }
    // Ketikan/filter baru membatalkan request usang (respons lama tidak disimpan).
    const ctl = new AbortController();
    setArchivePending(true);
    setArchiveErr(null);
    collectPages((off) => fetchCallsPage(off, result, source, ctl.signal), CALLS_PAGE, () => true, (x) => x.call_id, Infinity)
      .then(({ items: all }) => { if (!ctl.signal.aborted) setArchive(all); })
      .catch((e) => { if (!ctl.signal.aborted) setArchiveErr(e); })
      .finally(() => { if (!ctl.signal.aborted) setArchivePending(false); });
    return () => ctl.abort();
  }, [debouncedQ, result, source, fetchNonce]);

  const items = useMemo(() => {
    if (!q) return data?.items ?? [];
    if (!archive) return [];
    return archive.filter((x) => matchesCall(x, q));
  }, [data, archive, q]);

  // Saat search aktif total = hasil filter arsip; tanpa search total = server.
  const total = q ? items.length : (data?.total ?? 0);
  const pageItems = q ? items.slice(offset, offset + PAGE_SIZE) : items;
  const from = total === 0 ? 0 : offset + 1;
  const to = Math.min(offset + PAGE_SIZE, total);

  // CSV = seluruh hasil filter + pencarian saat klik (bukan halaman aktif), data segar
  // dari /api/calls, maksimal EXPORT_ROW_CAP baris terbaru.
  const exportCsv = useCsvExport('calls', async (signal) => {
    const { items: rows, capped } = await collectPages(
      (off) => fetchCallsPage(off, result, source, signal), CALLS_PAGE, (x) => matchesCall(x, q), (x) => x.call_id,
    );
    return {
      header: [c.csv.id, zonedHeader(c.csv.startedAt), c.csv.caller, c.csv.duration, c.csv.turns, c.csv.result],
      rows: rows.map((x) => [
        x.call_id,
        csvDateTime(x.started_at),
        x.caller,
        x.duration_s == null ? null : Math.round(x.duration_s),
        x.turns,
        t.common.callResult[x.result] ?? x.result,
      ]),
      capped: capped ? EXPORT_ROW_CAP : undefined,
    };
  });

  // LF-038 (pola dashboard): ringkasan gagal tanpa data = "—" + Coba lagi, tidak pernah 0.
  const creditsQ = useCredits();
  const credits = creditsQ.data ?? null;
  const isDesktop = useIsDesktop();
  const d = t.ops.calls.detail;
  const providerHistory = source === 'elevenlabs';
  const s = providerHistory ? data?.summary : summary.data;
  const jawabPct = s ? `${s.total_panggilan > 0 ? Math.round((s.terjawab / s.total_panggilan) * 100) : 0}%` : '-';
  const isFiltered = Boolean(q) || result !== 'all';
  const showEmptyIllustration = !activationLoading && !isFiltered && offset === 0 && data?.total === 0;

  // Empty state 17 Nov: selama tenant belum aktif, halaman kerja menunjuk ke langkah persiapan.
  if (setupPhase) return <SetupEmptyState kind="calls" pageTitle={t.common.nav.items.calls} />;

  const creditsUsed = credits?.used ?? null;

  return (
    <div className="min-w-0 space-y-4">
      <div className="page-head">
        <div className="page-head__text">
          <p className="page-head__sub">{c.subtitle}</p>
        </div>
        <div className="page-head__actions">
          <button
            type="button"
            className="btn"
            data-testid="calls-refresh"
            onClick={() => {
              void refetch();
              if (debouncedQ) setFetchNonce((n) => n + 1);
              if (!providerHistory) void summary.refetch();
              if (selectedId) void client.invalidateQueries({ queryKey: ['callDetail', selectedId, detailSource] });
            }}
            disabled={list.isFetching || archivePending}
          >
            <RefreshCw size={14} aria-hidden />
            {list.isFetching || archivePending ? c.syncing : c.sync}
          </button>
        </div>
      </div>

      <section className="kpi-strip" data-testid="kpi-grid" aria-label={c.title}>
        <div className="kpi">
          <span className="kpi__label">{c.kpi.total}</span>
          <span className="kpi__value">{s?.total_panggilan ?? '-'}</span>
          <span className="kpi__meta">{(providerHistory ? list.isError : summary.isError) ? c.kpiError : c.period30}</span>
        </div>
        <div className="kpi">
          <span className="kpi__label">{c.kpi.answered}</span>
          <span className="kpi__value">{jawabPct}</span>
          <span className="kpi__meta">{(providerHistory ? list.isError : summary.isError) ? c.kpiError : c.period30}</span>
        </div>
        <div className="kpi">
          <span className="kpi__label">{c.kpi.reservations}</span>
          <span className="kpi__value">{providerHistory || summary.isPending ? '-' : (summary.data?.reservasi_dibuat ?? '-')}</span>
          <span className="kpi__meta">{c.period30}</span>
        </div>
        <div className="kpi">
          <span className="kpi__label">{c.kpi.escalated}</span>
          <span className="kpi__value">{providerHistory || summary.isPending ? '-' : (summary.data?.dialihkan ?? '-')}</span>
          <span className="kpi__meta">{c.period30}</span>
        </div>
      </section>
      {!providerHistory && summary.isError && !s ? (
        <ErrorState
          message={`${c.kpiError} ${apiErrorMessage(summary.error, t.common.httpError)}`}
          onRetry={() => void summary.refetch()}
        />
      ) : null}

      <div className="toolbar">
        <select className="btn" aria-label={c.historySource} value={source} onChange={(event) => {
          setSource(event.target.value as CallSource);
          setResult('all');
          setOffset(0);
          setArchive(null);
          selectCall(null, event.target.value as CallSource);
        }}>
          <option value="elevenlabs">{c.currentHistory}</option>
          <option value="archive">{c.archiveHistory}</option>
        </select>
        <div className="search-input">
          <Search size={14} aria-hidden />
          <input
            type="search"
            placeholder={c.searchPlaceholder}
            aria-label={c.searchLabel}
            value={query}
            onChange={(e) => { setQuery(e.target.value); setOffset(0); }}
          />
        </div>
        <div className="segmented" role="group" aria-label={c.filterLabel}>
          {RESULT_VALUES.filter((value) => !providerHistory || value !== 'reservasi').map((v) => (
            <button
              key={v}
              type="button"
              className="segmented__btn"
              aria-pressed={result === v}
              onClick={() => { setResult(v); setOffset(0); }}
            >
              {v === 'all' ? c.filterAll : t.common.callResult[v]}
            </button>
          ))}
        </div>
        <div className="toolbar__spacer" />
        <span className="text-xs text-muted-foreground vn-tnum">{d.countSummary.replace('{n}', String(total))}</span>
        {creditsUsed != null ? (
          <span className="pill" data-tone="neutral">{d.creditsSummary.replace('{n}', fmt.num(creditsUsed))}</span>
        ) : null}
        <button
          type="button"
          className="btn"
          onClick={() => void exportCsv.start()}
          disabled={exportCsv.busy || isPending || total === 0}
          aria-describedby="calls-export-hint"
        >
          <Download size={14} aria-hidden />
          {exportCsv.busy ? t.ops.csvExport.busy : t.ops.csvExport.button}
        </button>
      </div>
      <div className="-mt-2 space-y-1 text-xs leading-relaxed text-muted-foreground">
        <p id="calls-export-hint">{c.exportHint}</p>
        <p role="status" className="font-medium text-foreground">{exportCsv.notice}</p>
      </div>

      <div className="calls-layout">
        <section className="panel" data-testid="calls-table">
          {isPending || (q && archivePending && !archive) ? (
            <div className="panel-pad space-y-2" aria-label={c.loadingLabel}>
              {Array.from({ length: 5 }).map((_, i) => <span className="skeleton skeleton--row" key={i} style={{ display: 'block' }} />)}
            </div>
          ) : isError ? (
            <div className="panel-pad"><ErrorState message={apiErrorMessage(error, t.common.httpError)} onRetry={() => refetch()} /></div>
          ) : archiveErr ? (
            <div className="panel-pad"><ErrorState message={apiErrorMessage(archiveErr, t.common.httpError)} onRetry={() => { setArchive(null); setFetchNonce((n) => n + 1); }} /></div>
          ) : pageItems.length === 0 ? (
            <div className="empty-state">
              <EmptyState
                icon={Phone}
                illustration={showEmptyIllustration ? <ConsoleEmptyIllustration kind="voice" className="mb-4" /> : undefined}
                className="shadow-none"
                title={c.emptyTitle}
                description={isFiltered ? c.emptyFiltered : c.emptyDesc}
              />
            </div>
          ) : (
            <>
              <div className="vn-table__scroll">
                <table className="vn-table">
                  <thead>
                    <tr>
                      <th scope="col">{c.table.time}</th>
                      <th scope="col">{c.table.caller}</th>
                      <th scope="col">{c.table.duration}</th>
                      <th scope="col" className="num">{c.table.turns}</th>
                      <th scope="col">{c.table.result}</th>
                      <th scope="col"><span className="sr-only">{c.table.actions}</span></th>
                    </tr>
                  </thead>
                  <tbody>
                    {pageItems.map((x) => (
                      <tr
                        key={x.call_id}
                        data-selected={selectedId === x.call_id ? 'true' : 'false'}
                        tabIndex={0}
                        role="button"
                        aria-label={x.caller ?? x.call_id}
                        onClick={() => selectCall(x.call_id)}
                        onKeyDown={(e) => {
                          if (e.key === 'Enter' || e.key === ' ') {
                            e.preventDefault();
                            selectCall(x.call_id);
                          }
                        }}
                      >
                        <td className="whitespace-nowrap">{fmt.dateTime(x.started_at)}</td>
                        <td className="whitespace-nowrap font-medium">{x.caller ?? x.call_id}</td>
                        <td className="whitespace-nowrap">{durasi(fmt, x.duration_s)}</td>
                        <td className="num">{x.turns ?? '-'}</td>
                        <td>
                          <span className="pill" data-tone={RESULT_TONE[x.result] ?? 'neutral'}>
                            {t.common.callResult[x.result] ?? t.common.callResult.tidak_terjawab}
                          </span>
                        </td>
                        <td className="num">
                          <button
                            type="button"
                            className="btn btn--quiet btn--sm"
                            onClick={(e) => { e.stopPropagation(); selectCall(x.call_id); }}
                          >
                            {c.view}
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <div className="panel-foot">
                <span className="text-xs text-muted-foreground">
                  {c.showing.replace('{from}', String(from)).replace('{to}', String(to)).replace('{total}', String(total))}
                </span>
                <div className="flex gap-2">
                  <button type="button" className="btn btn--sm" disabled={offset === 0} onClick={() => setOffset((o) => Math.max(0, o - PAGE_SIZE))}>
                    {c.prev}
                  </button>
                  <button type="button" className="btn btn--sm" disabled={offset + PAGE_SIZE >= total} onClick={() => setOffset((o) => o + PAGE_SIZE)}>
                    {c.next}
                  </button>
                </div>
              </div>
            </>
          )}
        </section>

        <aside className="calls-detail" aria-label={d.title}>
          <section className="panel">
            <div className="panel-head">
              <div className="panel-head__text">
                <h2 className="panel-title">{d.title}</h2>
                <p className="panel-sub">{selectedId ? '' : d.placeholder}</p>
              </div>
            </div>
            <div className="detail-pane" style={{ padding: 'var(--space-4)' }}>
              <CallDetailBody callId={selectedId} source={detailSource} />
            </div>
          </section>
        </aside>
      </div>

      {!isDesktop && (
        <Dialog open={!!selectedId} onOpenChange={(open) => { if (!open) closeDetail(); }}>
          <DialogContent className="vn-console max-w-[560px]">
            <DialogHeader>
              <DialogTitle>{d.title}</DialogTitle>
            </DialogHeader>
            <CallDetailBody callId={selectedId} source={detailSource} />
            <button type="button" className="btn btn--block" onClick={closeDetail}>{d.close}</button>
          </DialogContent>
        </Dialog>
      )}
    </div>
  );
}

/** Isi panel detail: pemberitahuan privasi, ringkasan hasil, lalu <dl> tercatat. */
function CallDetailBody({ callId, source }: { callId: string | null; source: CallSource | 'auto' }) {
  const { t } = useT();
  const d = t.ops.calls.detail;
  const fmt = useFmt();
  const { data, isPending, isError, error, refetch } = useCallDetail(callId, source);

  const privacy = (
    <div className="lock-strip" data-testid="calls-privacy">
      <span>
        <strong className="block font-semibold">{d.privacyTitle}</strong>
        {d.privacyBody}
      </span>
    </div>
  );

  if (!callId) return privacy;

  if (isError) {
    return (
      <div className="space-y-3">
        {privacy}
        <ErrorState message={apiErrorMessage(error, t.common.httpError)} onRetry={() => refetch()} />
      </div>
    );
  }

  if (isPending || !data) {
    return (
      <div className="space-y-3" aria-label={d.loadingLabel}>
        {privacy}
        {Array.from({ length: 4 }).map((_, i) => <span className="skeleton skeleton--text" key={i} style={{ display: 'block' }} />)}
      </div>
    );
  }

  return (
    <div className="space-y-4">
      {privacy}
      <div className="space-y-2">
        <h3 className="text-xs font-medium text-muted-foreground">{d.summaryTitle}</h3>
        <p className="text-sm font-medium">{data.caller ?? data.call_id}</p>
        <span className="pill" data-tone={RESULT_TONE[data.result] ?? 'neutral'}>
          {t.common.callResult[data.result] ?? t.common.callResult.tidak_terjawab}
        </span>
      </div>
      <div className="space-y-2">
        <h3 className="text-xs font-medium text-muted-foreground">{d.recordedTitle}</h3>
        <dl className="kv">
          <dt>{t.ops.calls.table.time}</dt>
          <dd>{fmt.dateTime(data.started_at)}</dd>
          <dt>{t.ops.calls.table.duration}</dt>
          <dd>{durasi(fmt, data.duration_s)}</dd>
          <dt>{d.turnsCount}</dt>
          <dd>{data.turns ?? '-'}</dd>
          <dt>{d.reservation}</dt>
          <dd>{data.has_reservation == null ? '-' : data.has_reservation ? d.reservationYes : d.reservationNo}</dd>
        </dl>
      </div>
    </div>
  );
}
