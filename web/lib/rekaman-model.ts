/**
 * Model murni halaman admin rekaman (D5/C5 — VOICE-REFACTOR-FOLLOWUP-20261107).
 *
 * Dipisah dari `app/(admin)/admin/rekaman/page.tsx`: tipe + kontrak revisi
 * (contentRev/fullRev), binding snapshot prep, validasi slug/use-case, dan
 * encoder WAV — semua deterministik dan teruji tanpa DOM
 * (web/tests/rekaman-model.test.mjs). Kepemilikan state tetap di halaman;
 * modul ini tidak menyentuh React, jaringan, atau localStorage.
 */

export const LEAD_SEC = 0.3;
export const GAP_SEC = 0.6;
export const SAMPLE_RATE = 44100;

export type ClipSource = 'mic' | 'tts' | 'upload';
export type Clip = {
  blob: Blob | null;
  url: string | null;
  dur: number | null;
  busy: boolean;
  err: string | null;
  synthText: string | null;
  recText: string | null;
  // UI-A12: konteks saat audio dibuat — untuk tandai STALE bila naskah/suara/locale berubah.
  voiceUsed: string | null;
  localeUsed: string | null;
  // UI-A13: asal clip + bukti playable. dur>0 HANYA diisi setelah decodeAudioData
  // sukses — bukan flag lokal; publish mensyaratkan playable semua giliran.
  src: ClipSource | null;
  playable: boolean;
  // FUP-02: identitas konten clip (acak per blob) — rekam/sintesis/upload ulang
  // teks yang sama tetap menghasilkan cid BARU, jadi snapshot lama sah ditolak.
  cid: string | null;
};
export const emptyClip = (): Clip => ({ blob: null, url: null, dur: null, busy: false, err: null, synthText: null, recText: null, voiceUsed: null, localeUsed: null, src: null, playable: false, cid: null });

// UI-A13: langkah publish end-to-end — sukses TIDAK diumumkan sebelum semua selesai + verifikasi reload.
export type PubStepKey = 'merge' | 'upload' | 'timing' | 'verify';
export type PubStep = { key: PubStepKey; label: string; status: 'idle' | 'run' | 'ok' | 'fail'; detail: string | null };
export const PUB_STEPS: Array<{ key: PubStepKey; label: string }> = [
  { key: 'merge', label: 'Gabung audio (lead/gap + WAV)' },
  { key: 'upload', label: 'Upload intermediate (pending, baris publik tak tersentuh)' },
  { key: 'timing', label: 'Publish final (naskah+timing+audio+meta, 1 PUT)' },
  { key: 'verify', label: 'Verifikasi reload (konten+rev+timing+audio)' },
];
export const emptySteps = (): PubStep[] => PUB_STEPS.map((s) => ({ ...s, status: 'idle' as const, detail: null }));

import type { TurnEmotion } from './marketing/conversations';

export type DraftTurn = { id: string; role: 'agent' | 'caller'; text: string; emotion: TurnEmotion; at: number };
export type Draft = { title: string; useCase: string; locale: 'id' | 'en'; turns: DraftTurn[] };
// INT-UI-05: batas draf/publik. Draf (naskah+meta+urutan+override suara) hidup di
// localStorage per-slug dan TIDAK PERNAH di-PUT ke baris marketing_conversations
// sebelum publish final. Baris publik ditulis HANYA oleh satu PUT final
// (naskah+timestamp+audio+meta+is_sample:false atomik) setelah merge→upload
// intermediate→verify lolos.
export type StoredDraftDoc = { v: 1; draft: Draft; voiceOverride: string; savedContentRev: string | null; savedVoice: string | null; savedAt: number };
// Snapshot prep tanpa blob (JSON-aman, boleh persist): retry pasca-reload sah
// hanya bila binding-nya masih cocok dengan draf saat ini. FUP-02: snapshot
// memuat texts/roles/emotions/ats/total/voice/locale EKSPLISIT (bukan hanya
// hash 32-bit) + clipIds (identitas clip saat prep) + pendingRev = prepId
// objek upload (acak per preparasi, bukan identitas konten).
export type SnapMeta = { fullRev: string; voice: string; locale: 'id' | 'en'; texts: string[]; roles: Array<'agent' | 'caller'>; emotions: string[]; ats: number[]; total: number; audioUrl: string; duration: number; pendingRev: string; clipIds: string[] | null };

export function hashStr(s: string): string {
  let h = 5381;
  for (let i = 0; i < s.length; i++) h = (((h << 5) + h) ^ s.charCodeAt(i)) >>> 0;
  return h.toString(36);
}

// FUP-02: prepId = identitas preparation/objek upload — 24 hex acak (~96 bit)
// per prep run. Bukan hash konten: rekam ulang konten sama = preparation BARU =
// objek Storage baru; artifact published tidak pernah jadi tujuan overwrite.
export function newPrepId(): string {
  if (typeof crypto === 'undefined' || !crypto.getRandomValues) {
    throw new Error('crypto.getRandomValues tidak tersedia — identitas preparation tidak bisa dibuat');
  }
  const b = new Uint8Array(12);
  crypto.getRandomValues(b);
  return Array.from(b, (x) => x.toString(16).padStart(2, '0')).join('');
}

// contentRev: identitas naskah+meta (tanpa suara) — untuk dirty-vs-checkpoint & draf-vs-publik.
export function contentRevOf(title: string, useCase: string, locale: string, turns: Array<{ role: string; text: string; emotion?: string }>): string {
  return hashStr(JSON.stringify([title.trim(), useCase, locale, turns.map((t) => [t.role, (t.text ?? '').trim(), t.role === 'agent' ? (t.emotion ?? 'neutral') : 'neutral'])]));
}
export const draftContentRev = (d: Draft): string => contentRevOf(d.title, d.useCase, d.locale, d.turns);
export const entryContentRev = (c: { title: string; use_case: string; locale: string; turns?: Array<{ role: string; text: string; emotion?: string }> }): string =>
  contentRevOf(c.title, c.use_case, c.locale, (c.turns ?? []).map((t) => ({ role: t.role, text: t.text, emotion: (t.emotion as string) ?? 'neutral' })));
export const fullRevOf = (d: Draft, voice: string): string =>
  hashStr(JSON.stringify([draftContentRev(d), voice.trim(), d.locale, d.turns.map((t) => t.text.trim())]));

export const SLUG_RE_CLIENT = /^[a-z0-9-]{2,80}$/;
export const USE_CASE_RE_CLIENT = /^[a-z0-9_-]{2,40}$/;

export type TtsCfg = { model: string; voice_id: string };

export function kebab(s: string): string {
  return slugify(s) || 'untitled';
}

// slugify dipakai kebab; duplikasi kecil di sini agar modul bebas-dom dan
// teruji mandiri (halaman memakai import dari lib/slug untuk jalurnya).
function slugify(s: string): string {
  return s
    .toLowerCase()
    .normalize('NFKD')
    .replace(/[̀-ͯ]/g, '')
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '');
}

export function pickMime(): string {
  if (typeof MediaRecorder === 'undefined') return '';
  const cands = ['audio/webm;codecs=opus', 'audio/webm', 'audio/mp4'];
  for (const c of cands) {
    try {
      if (MediaRecorder.isTypeSupported(c)) return c;
    } catch {}
  }
  return '';
}

export function encodeWav(buf: AudioBuffer): Blob {
  const n = buf.length;
  const data = new DataView(new ArrayBuffer(44 + n * 2));
  const wstr = (o: number, s: string) => {
    for (let i = 0; i < s.length; i++) data.setUint8(o + i, s.charCodeAt(i));
  };
  wstr(0, 'RIFF');
  data.setUint32(4, 36 + n * 2, true);
  wstr(8, 'WAVE');
  wstr(12, 'fmt ');
  data.setUint32(16, 16, true);
  data.setUint16(20, 1, true);
  data.setUint16(22, 1, true);
  data.setUint32(24, SAMPLE_RATE, true);
  data.setUint32(28, SAMPLE_RATE * 2, true);
  data.setUint16(32, 2, true);
  data.setUint16(34, 16, true);
  wstr(36, 'data');
  data.setUint32(40, n * 2, true);
  const ch = buf.getChannelData(0);
  for (let i = 0; i < n; i++) {
    const v = Math.max(-1, Math.min(1, ch[i]));
    data.setInt16(44 + i * 2, v < 0 ? v * 0x8000 : v * 0x7fff, true);
  }
  return new Blob([data.buffer], { type: 'audio/wav' });
}

/**
 * FUP-02: binding snapshot prep diverifikasi field-per-field (texts/roles/
 * emotions/voice/locale — bukan hanya hash). True = snapshot TIDAK boleh
 * dipakai (hapus). fullRev sudah dibandingkan pemanggil atau ikut di sini.
 */
export function snapBindingMismatch(m: SnapMeta, d: Draft, voice: string): { invalid: boolean; mismatch: boolean; fullRevStale: boolean } {
  const invalid = !m || !Array.isArray(m.ats) || !Array.isArray(m.texts) || typeof m.fullRev !== 'string';
  if (invalid) return { invalid: true, mismatch: true, fullRevStale: true };
  const nowTexts = d.turns.map((t) => t.text.trim());
  const nowRoles = d.turns.map((t) => t.role);
  const nowEmotions = d.turns.map((t) => (t.role === 'agent' ? t.emotion : 'neutral'));
  const mismatch =
    JSON.stringify(m.texts) !== JSON.stringify(nowTexts) ||
    JSON.stringify(m.roles) !== JSON.stringify(nowRoles) ||
    JSON.stringify(m.emotions ?? []) !== JSON.stringify(nowEmotions) ||
    m.voice !== voice ||
    m.locale !== d.locale;
  return { invalid: false, mismatch, fullRevStale: m.fullRev !== fullRevOf(d, voice) };
}

// C5 (RUN3): checkpoint WAV sesi (blob publish siap-retry) — satu pemilik
// akses window global supaya komponen tidak memutasi window langsung.
// R4-01 (RUN4): checkpoint WAV TERIKAT ke entity — (slug, fullRev). Blob tanpa
// identitas tidak boleh terpakai entity lain (pindah item / edit naskah di
// tengah jalan tidak mewarisi WAV gabungan milik versi lama).
type WavWindow = { __rekamanWav?: { blob: Blob; slug: string; rev: string } };
export type WavBinding = { slug: string; rev: string };

export function setSessionWav(wav: Blob | undefined, bind?: WavBinding): void {
  try {
    if (!wav || !bind) {
      (window as unknown as WavWindow).__rekamanWav = undefined;
      return;
    }
    (window as unknown as WavWindow).__rekamanWav = { blob: wav, slug: bind.slug, rev: bind.rev };
  } catch {}
}

export function getSessionWav(bind?: WavBinding): Blob | null {
  try {
    const cur = (window as unknown as WavWindow).__rekamanWav;
    // R4-01: pembacaan TANPA binding selalu null — WAV hanya boleh dipakai
    // oleh entity yang menulisnya (slug + revisi penuh), bukan akses global.
    if (!cur || !bind) return null;
    if (cur.slug !== bind.slug || cur.rev !== bind.rev) return null;
    return cur.blob ?? null;
  } catch { return null; }
}
