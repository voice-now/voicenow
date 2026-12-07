/**
 * Katalog suara kurasi ElevenLabs (`GET /api/agents/voices`).
 *
 * D-24 memakai suara kurasi dari akun ElevenLabs milik Voice Now; UI tidak lagi
 * menawarkan katalog Qwen/Omni. Respons server belum final, jadi normalizer di sini
 * menerima beberapa bentuk wajar (`{voices:[…]}`, `{items:[…]}`, array langsung) dan
 * mengabaikan entri yang tidak punya identitas suara. Bila endpoint gagal atau kosong,
 * UI menampilkan keadaan jujur ("katalog belum tersedia") — bukan daftar karangan.
 */

export type AgentVoice = {
  /** ID suara ElevenLabs (dipakai `voice_id` saat menyimpan agent). */
  id: string;
  name: string;
  /** Label bahasa/aksen/gender apa adanya dari server. */
  labels: Record<string, string>;
  description: string;
  /** Cuplikan suara resmi (HTTPS) bila ada. */
  previewUrl: string | null;
  category: string | null;
};

type RawVoice = Record<string, unknown>;

function str(value: unknown): string {
  return typeof value === 'string' ? value.trim() : '';
}

function labelMap(value: unknown): Record<string, string> {
  if (!value || typeof value !== 'object' || Array.isArray(value)) return {};
  const out: Record<string, string> = {};
  for (const [k, v] of Object.entries(value as Record<string, unknown>)) {
    if (typeof v === 'string' && v.trim()) out[k] = v.trim();
    else if (typeof v === 'number') out[k] = String(v);
  }
  return out;
}

function normalizeOne(raw: RawVoice): AgentVoice | null {
  const id = str(raw.voice_id) || str(raw.id) || str(raw.voiceId);
  if (!id) return null;
  const preview = str(raw.preview_url) || str(raw.previewUrl);
  return {
    id,
    name: str(raw.name) || str(raw.label) || id,
    labels: labelMap(raw.labels),
    description: str(raw.description),
    previewUrl: preview.startsWith('https://') ? preview : null,
    category: str(raw.category) || null,
  };
}

/** Normalisasi respons apa pun menjadi daftar suara unik (urutan server dipertahankan). */
export function normalizeVoices(payload: unknown): AgentVoice[] {
  const list: unknown = Array.isArray(payload)
    ? payload
    : payload && typeof payload === 'object'
      ? (payload as { voices?: unknown; items?: unknown }).voices
        ?? (payload as { items?: unknown }).items
        ?? []
      : [];
  if (!Array.isArray(list)) return [];
  const seen = new Set<string>();
  const out: AgentVoice[] = [];
  for (const item of list) {
    if (!item || typeof item !== 'object') continue;
    const voice = normalizeOne(item as RawVoice);
    if (!voice || seen.has(voice.id)) continue;
    seen.add(voice.id);
    out.push(voice);
  }
  return out;
}

/** Baris label pendek untuk kartu suara: bahasa · aksen · gender (yang tersedia saja). */
export function voiceMeta(voice: AgentVoice): string[] {
  const keys = ['language', 'accent', 'gender', 'use_case'];
  return keys.map((k) => voice.labels[k]).filter((v): v is string => Boolean(v));
}
