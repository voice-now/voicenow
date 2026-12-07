// Jam operasional tetap disimpan sebagai TEKS (agent_config.business_hours &
// kb_basic.business_hours dibaca prompt/KB apa adanya) — UI hanya memilih jam,
// hasilnya berformat "10.00 – 22.00 WITA, Senin–Jumat" atau "24 jam, WITA, setiap hari".
// Nama hari & zona = DATA yang dibaca agen → selalu Indonesia, bukan teks UI.
export const DAY_NAMES = ['Senin', 'Selasa', 'Rabu', 'Kamis', 'Jumat', 'Sabtu', 'Minggu'] as const;
export const HOURS_ZONES = ['WIB', 'WITA', 'WIT'] as const;
const ALL_DAYS = [0, 1, 2, 3, 4, 5, 6];

/** open/close = "HH:MM", '' bila belum diisi; mode 'schedule' | 'always' (24 jam). */
export type Hours = { open: string; close: string; zone: string; days: number[]; mode: 'schedule' | 'always' };

export function parseHours(s: string): Hours {
  const norm = String(s || '').replace(/[-—]/g, '–');
  const lower = norm.toLowerCase();
  const always = /24\s*jam/.test(lower);
  const m = norm.match(/(\d{1,2})[.:](\d{2})\s*–\s*(\d{1,2})[.:](\d{2})/);
  const hhmm = (h: string, mm: string) => `${h.padStart(2, '0')}:${mm}`;
  const idx = (d: string) => DAY_NAMES.findIndex((n) => n.toLowerCase() === d);
  const days = new Set<number>();
  const dayRe = DAY_NAMES.join('|').toLowerCase();
  for (const r of lower.matchAll(new RegExp(`(${dayRe})\\s*–\\s*(${dayRe})`, 'g'))) {
    for (let i = idx(r[1]), n = 0; n < 7; i = (i + 1) % 7, n++) {
      days.add(i);
      if (i === idx(r[2])) break;
    }
  }
  for (const d of lower.match(new RegExp(dayRe, 'g')) || []) days.add(idx(d));
  return {
    open: m ? hhmm(m[1], m[2]) : '',
    close: m ? hhmm(m[3], m[4]) : '',
    zone: norm.match(/\b(WITA|WIB|WIT)\b/)?.[1] ?? 'WITA',
    days: days.size ? [...days].sort((a, b) => a - b) : ALL_DAYS,
    mode: always ? 'always' : 'schedule',
  };
}

export function formatDays(days: number[]): string {
  if (days.length === 7) return 'setiap hari';
  const run = days.length >= 3 && days.every((d, i) => i === 0 || d === days[i - 1] + 1);
  return run ? `${DAY_NAMES[days[0]]}–${DAY_NAMES[days[days.length - 1]]}` : days.map((d) => DAY_NAMES[d]).join(', ');
}

/** '' sampai jam buka, tutup, dan minimal satu hari terisi — field opsional, tidak ada jam karangan. */
export function formatHours(h: Hours): string {
  if (!h.days.length) return '';
  if (h.mode === 'always') return `24 jam, ${h.zone}, ${formatDays(h.days)}`;
  if (!h.open || !h.close) return '';
  return `${h.open.replace(':', '.')} – ${h.close.replace(':', '.')} ${h.zone}, ${formatDays(h.days)}`;
}

export type TimeValidity =
  | { valid: true }
  | { valid: false; which: 'open' | 'close'; message: string; code: 'incomplete' | 'range' };

/** Validasi segmen jam-menit mentah (belum dinormalisasi): kosong, jam 00–23, menit 00–59. */
export function validateTimeSegments(openH: string, openM: string, closeH: string, closeM: string): TimeValidity {
  const seg = (v: string, max: number) => /^\d{1,2}$/.test(v) && Number(v) <= max;
  if (!openH || !openM || !closeH || !closeM) {
    return { valid: false, which: !openH || !openM ? 'open' : 'close', message: 'Isi jam dan menit.', code: 'incomplete' };
  }
  if (!seg(openH, 23) || !seg(openM, 59)) {
    return { valid: false, which: 'open', message: 'Gunakan jam 00–23 dan menit 00–59.', code: 'range' };
  }
  if (!seg(closeH, 23) || !seg(closeM, 59)) {
    return { valid: false, which: 'close', message: 'Gunakan jam 00–23 dan menit 00–59.', code: 'range' };
  }
  return { valid: true };
}

/** Contoh jawaban agen untuk jam — mengikuti input, bukan teks karangan. */
export function hoursAnswer(h: Hours, locale: 'id' | 'en' = 'id'): string {
  if (locale === 'en') {
    const names = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'];
    const consecutive = h.days.length >= 3 && h.days.every((d, i) => i === 0 || d === h.days[i - 1] + 1);
    const days = h.days.length === 7 ? 'every day' : consecutive ? `${names[h.days[0]]}–${names[h.days[h.days.length - 1]]}` : h.days.map((d) => names[d]).join(', ');
    if (h.mode === 'always') return `Service is available 24 hours, ${days}, ${h.zone}.`;
    if (!h.open || !h.close) return 'Enter opening and closing times to see a sample answer.';
    return `Opening hours: ${h.open}–${h.close} ${h.zone}${h.close < h.open ? ' (closes the next day)' : ''}, ${days}.`;
  }
  if (h.mode === 'always') return `Layanan tersedia 24 jam, ${formatDays(h.days).toLowerCase()}, zona waktu ${h.zone}.`;
  if (!h.open || !h.close) return 'Lengkapi jam buka dan tutup untuk melihat contoh jawaban agen.';
  const overnight = h.close < h.open ? ' (tutup keesokan hari)' : '';
  return `Jam layanan ${h.open.replace(':', '.')}–${h.close.replace(':', '.')} ${h.zone}${overnight}, ${formatDays(h.days).toLowerCase()}.`;
}
