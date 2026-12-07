'use client';

import { useMemo } from 'react';
import { useT } from './use-t';

const TAG = { id: 'id-ID', en: 'en-US' } as const;

function toDate(v: string | number | Date | null | undefined): Date | null {
  if (v == null || v === '') return null;
  const d = v instanceof Date ? v : new Date(v);
  return isNaN(d.getTime()) ? null : d;
}

/** Formatter tanggal/angka terikat locale aktif. Semua helper tanggal → '—' bila kosong/invalid. */
export function useFmt() {
  const { t, locale } = useT();
  const u = t.common.units;
  return useMemo(() => {
    const tag = TAG[locale];
    const fmt = (v: Parameters<typeof toDate>[0], o: Intl.DateTimeFormatOptions) => {
      const d = toDate(v);
      return d ? new Intl.DateTimeFormat(tag, o).format(d) : '—';
    };
    return {
      /** 18 Sep 2026 */
      date: (v: Parameters<typeof toDate>[0], o?: Intl.DateTimeFormatOptions) =>
        fmt(v, o ?? { day: 'numeric', month: 'short', year: 'numeric' }),
      /** 14:05 */
      time: (v: Parameters<typeof toDate>[0], o?: Intl.DateTimeFormatOptions) =>
        fmt(v, o ?? { hour: '2-digit', minute: '2-digit' }),
      /** 18 Sep 14:05 */
      dateTime: (v: Parameters<typeof toDate>[0], o?: Intl.DateTimeFormatOptions) =>
        fmt(v, o ?? { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }),
      /** 45 dtk · 3 mnt · 3:05 */
      duration: (sec: number | null | undefined) => {
        if (!sec || sec <= 0) return `0 ${u.sec}`;
        if (sec < 60) return `${Math.round(sec)} ${u.sec}`;
        const m = Math.floor(sec / 60);
        const s = Math.round(sec % 60);
        return s === 0 ? `${m} ${u.min}` : `${m}:${String(s).padStart(2, '0')}`;
      },
      /** mm:ss untuk timer berjalan */
      clock: (sec: number) => {
        const s = Math.max(0, Math.floor(sec));
        return `${String(Math.floor(s / 60)).padStart(2, '0')}:${String(s % 60).padStart(2, '0')}`;
      },
      /** "5 menit lalu" */
      relative: (v: Parameters<typeof toDate>[0]) => {
        const d = toDate(v);
        if (!d) return '—';
        const diff = (d.getTime() - Date.now()) / 1000;
        const abs = Math.abs(diff);
        const rtf = new Intl.RelativeTimeFormat(tag, { numeric: 'auto' });
        if (abs < 60) return rtf.format(Math.round(diff), 'second');
        if (abs < 3600) return rtf.format(Math.round(diff / 60), 'minute');
        if (abs < 86400) return rtf.format(Math.round(diff / 3600), 'hour');
        return rtf.format(Math.round(diff / 86400), 'day');
      },
      num: (n: number, o?: Intl.NumberFormatOptions) => new Intl.NumberFormat(tag, o).format(n),
      /** Neutral currency formatting; USD is the OSS default. */
      currency: (n: number, code = 'USD') =>
        new Intl.NumberFormat(tag, { style: 'currency', currency: code, maximumFractionDigits: 2 }).format(n),
      /** index 0 = Minggu, cocok dengan Date#getDay() */
      weekdays: (style: 'short' | 'long' = 'short') => {
        const f = new Intl.DateTimeFormat(tag, { weekday: style });
        // 2026-02-01 = Minggu
        return Array.from({ length: 7 }, (_, i) => f.format(new Date(Date.UTC(2026, 1, 1 + i))));
      },
    };
  }, [locale, u.sec, u.min]);
}
