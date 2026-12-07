import { useEffect, useRef, useState } from 'react';
import { toast } from 'sonner';
import { ApiError, apiFetch } from './api';
import { apiErrorMessage } from './i18n/errors';
import { useFmt } from './i18n/use-fmt';
import { useT } from './i18n/use-t';

/** CSV export (LAUNCH-FINAL Batch 6): Panggilan, Reservasi, dan Inbox Chat. */

export type CsvCell = string | number | null | undefined;

/** Most rows one export may hold; when more exist the user gets an honest notice. */
export const EXPORT_ROW_CAP = 5000;

/**
 * One RFC 4180 field. Text that starts with = + - @ tab or CR gets a leading
 * apostrophe so spreadsheets keep it as text instead of running it as a
 * formula (CSV injection). Numbers are written as-is.
 */
export function csvCell(v: CsvCell): string {
  if (typeof v === 'number') return Number.isFinite(v) ? String(v) : '';
  let s = v ?? '';
  if (/^[=+\-@\t\r]/.test(s)) s = `'${s}`;
  // ';' too: Excel with Indonesian regional settings splits on ';', and an unquoted
  // "a;=1" would become a second cell starting with a formula (review B6).
  return /[",;\r\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
}

/** Whole file: UTF-8 BOM (Excel reads the text as UTF-8), header row, CRLF line endings. */
export function toCsv(header: string[], rows: CsvCell[][]): string {
  return `﻿${[header, ...rows].map((row) => row.map(csvCell).join(',')).join('\r\n')}\r\n`;
}

const pad = (n: number) => String(n).padStart(2, '0');

/** voice-now-<dataset>-<YYYYMMDD>.csv, dated by the viewer's local day. */
export function csvFilename(dataset: string, now = new Date()): string {
  return `voice-now-${dataset}-${now.getFullYear()}${pad(now.getMonth() + 1)}${pad(now.getDate())}.csv`;
}

/** "2026-11-04 14:05" on the viewer's clock (the same zone the pages show; sorts correctly in a spreadsheet). '' if missing or invalid. */
export function csvDateTime(v: string | null | undefined): string {
  const d = v ? new Date(v) : null;
  if (!d || Number.isNaN(d.getTime())) return '';
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

/** Column header naming the zone of csvDateTime values: "Waktu mulai (WITA)"; WIB/WITA/WIT in Indonesia, e.g. GMT+1 elsewhere. */
export function zonedHeader(label: string): string {
  try {
    const zone = new Intl.DateTimeFormat('id-ID', { timeZoneName: 'short' })
      .formatToParts(new Date())
      .find((p) => p.type === 'timeZoneName')?.value;
    return zone ? `${label} (${zone})` : label;
  } catch {
    return label;
  }
}

/** Saves the text through a Blob object URL, revoked after the browser has taken the download. */
export function downloadCsv(filename: string, csv: string): void {
  const url = URL.createObjectURL(new Blob([csv], { type: 'text/csv;charset=utf-8' }));
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  // Revoking in the same tick can cancel the download (Safari, slow devices).
  setTimeout(() => URL.revokeObjectURL(url), 30_000);
}

/**
 * Walks an offset-paged list (newest first) until the server runs out or
 * `cap` matching rows are collected. A row repeated across a page edge (new
 * rows shift offsets while paging) is kept once. `capped` is true only when
 * at least one more matching row existed beyond the cap.
 */
export async function collectPages<T>(
  fetchPage: (offset: number) => Promise<T[]>,
  pageSize: number,
  keep: (item: T) => boolean,
  idOf: (item: T) => string,
  cap = EXPORT_ROW_CAP,
): Promise<{ items: T[]; capped: boolean }> {
  const items: T[] = [];
  const seen = new Set<string>();
  for (let offset = 0; ; offset += pageSize) {
    const page = await fetchPage(offset);
    for (const item of page) {
      const id = idOf(item);
      if (seen.has(id) || !keep(item)) continue;
      if (items.length >= cap) return { items, capped: true };
      seen.add(id);
      items.push(item);
    }
    if (page.length < pageSize) return { items, capped: false };
  }
}

/** Audit `action` → file name part. */
const FILE = { calls: 'calls', tickets: 'reservations', inbox: 'inbox' } as const;

export type CsvExport = {
  header: string[];
  rows: CsvCell[][];
  /** Set when the source stopped at a limit: the number of newest records it covered. */
  capped?: number;
};

/**
 * Export flow shared by the three pages: one run at a time, download, an
 * announced result line (`notice`), a best-effort audit event, and a friendly
 * error toast. `collect` fetches fresh data with the filters active at click.
 */
export function useCsvExport(action: keyof typeof FILE, collect: (signal: AbortSignal) => Promise<CsvExport>) {
  const { t } = useT();
  const fmt = useFmt();
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState('');
  const running = useRef<AbortController | null>(null);
  // Leaving the page cancels the fetch; nothing downloads afterwards.
  useEffect(() => () => running.current?.abort(), []);

  async function start() {
    if (running.current) return;
    const x = t.ops.csvExport;
    const ctl = new AbortController();
    running.current = ctl;
    setBusy(true);
    setNotice('');
    try {
      const { header, rows, capped } = await collect(ctl.signal);
      if (ctl.signal.aborted) return;
      if (rows.length === 0) {
        setNotice(x.empty);
        return;
      }
      downloadCsv(csvFilename(FILE[action]), toCsv(header, rows));
      const done = x.done.replace('{n}', fmt.num(rows.length));
      setNotice(capped ? `${done} ${x.capped.replace('{n}', fmt.num(capped))}` : done);
      // Best-effort: a missing or failing audit store never blocks the export.
      apiFetch('/api/audit/client-event', {
        method: 'POST',
        body: JSON.stringify({ action: `export.${action}`, rows: rows.length }),
      }).catch(() => {});
    } catch (e) {
      if (!ctl.signal.aborted) {
        toast.error(x.failed, { description: e instanceof ApiError ? apiErrorMessage(e, t.common.httpError) : x.retry });
      }
    } finally {
      running.current = null;
      if (!ctl.signal.aborted) setBusy(false);
    }
  }

  return { start, busy, notice };
}
