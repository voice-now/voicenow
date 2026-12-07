'use client';
import type { Persona } from '@/lib/queries';

const CANONICAL_SLUGS = [
  'rizky-default-omni-id',
  'jennifer-default-omni-en',
  'mia-default-omni-en',
  'aiden-default-omni-en',
  'katerina-default-omni-en',
];

const CANONICAL_DEFAULT_BY_LOCALE: Record<string, string> = {
  id: 'rizky-default-omni-id',
  en: 'jennifer-default-omni-en',
};

const REC_BY_VERTICAL: Record<string, string[]> = {
  villa: ['rizky-default-omni-id', 'jennifer-default-omni-en', 'mia-default-omni-en'],
  restaurant: ['rizky-default-omni-id', 'jennifer-default-omni-en', 'mia-default-omni-en'],
  clinic: ['rizky-default-omni-id', 'mia-default-omni-en', 'katerina-default-omni-en'],
  retail: ['rizky-default-omni-id', 'jennifer-default-omni-en', 'aiden-default-omni-en'],
  properti: ['rizky-default-omni-id', 'katerina-default-omni-en', 'jennifer-default-omni-en'],
  logistik: ['rizky-default-omni-id', 'aiden-default-omni-en', 'jennifer-default-omni-en'],
};

/** Shared customer/demo picker contract.
 *  D-24: katalog persona kini memuat suara kurasi ElevenLabs, jadi seleksi TIDAK
 *  lagi mengunci `model` ke engine lama (dulu `qwen3.8-omni-flash-realtime`) —
 *  filter itu akan menyembunyikan seluruh katalog baru. Server tetap memvalidasi
 *  voice/persona yang dipilih (persona_is_selectable). */
export function getSelectablePersonas(personas: Persona[]): Persona[] {
  return personas.filter((p) => p.is_active === true);
}

/** Persona yang berlaku: draf bila ada, kalau tidak versi terbit. Satu aturan untuk
 *  Atur agen dan Alur agen (audit 17 Nov: draf tanpa persona_id membuat Atur agen
 *  "belum ada persona" dan Alur agen "Saya agen" padahal Dashboard menampilkan Rizky). */
export function effectivePersonaId(draft: Record<string, unknown>, published: Record<string, unknown>): string {
  const d = draft.persona_id;
  if (typeof d === 'string' && d) return d;
  const p = published.persona_id;
  return typeof p === 'string' ? p : '';
}

export function findPersona(personas: Persona[], id: string): Persona | null {
  return id ? personas.find((p) => p.id === id || p.slug === id) ?? null : null;
}

/** Separate the displayed voice name from its character description. */
export function personaDisplay(p: Persona): { short: string; role: string } {
  const [short, ...rest] = p.name.split('—').map((s) => s.trim());
  return { short: short || p.name, role: rest.join('—') || p.description };
}

export function personaAccent(p: Persona, accentId: string, accentEn: string): string {
  return p.native_locale === 'en' ? accentEn : accentId;
}

export function personaInitial(p: Persona): string {
  return personaDisplay(p).short.slice(0, 1).toUpperCase();
}

/** Shortlist: persona tersimpan + 3 rekomendasi vertikal (dedup, hanya yang aktif). */
export function recommendedPersonas(personas: Persona[], vertical: string, savedId: string): Persona[] {
  const rec = REC_BY_VERTICAL[vertical] || CANONICAL_SLUGS.slice(0, 3);
  const selectable = getSelectablePersonas(personas);
  const byId = new Map(selectable.map((p) => [p.id, p]));
  const bySlug = new Map(selectable.map((p) => [p.slug, p]));
  const out: Persona[] = [];
  const push = (p: Persona | undefined) => {
    if (p && p.is_active && !out.some((q) => q.id === p.id)) out.push(p);
  };
  if (savedId && byId.get(savedId)) push(byId.get(savedId));
  for (const slug of rec) push(bySlug.get(slug));
  for (const slug of CANONICAL_SLUGS) {
    if (out.length >= 3) break;
    push(bySlug.get(slug));
  }
  // ElevenLabs returns provider voice IDs, not the old vertical slugs.
  for (const persona of selectable) {
    if (out.length >= 3) break;
    push(persona);
  }
  return out;
}

export function defaultPersonaSlug(locale: string): string {
  return CANONICAL_DEFAULT_BY_LOCALE[locale] || CANONICAL_DEFAULT_BY_LOCALE.id;
}

export function canonicalSlugs(): string[] {
  return [...CANONICAL_SLUGS];
}
