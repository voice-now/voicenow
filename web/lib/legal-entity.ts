/** Identitas badan hukum Voice Now untuk halaman publik dan dokumen tagihan. */
export const LEGAL_ENTITY = {
  name: 'PT Contoh Teknologi Digital',
  address: 'Jl. Tunjung Tutur III Gg. Mawar No. 2, Peguyangan Kaja, Kec. Denpasar Utara, Kota Denpasar, Bali 80115',
  phone: '+62 896-7694-9700',
  email: 'support@voicenow.id',
  privacyEmail: 'privacy@voicenow.id',
  website: 'https://voicenow.id',
} as const;

/** Zona waktu dokumen = domisili penjual (Denpasar). Tanggal pada nomor dan halaman tidak ikut zona browser pembaca. */
export const DOCUMENT_TIME_ZONE = 'Asia/Makassar';
const WITA_OFFSET_MS = 8 * 60 * 60 * 1000; // WITA = UTC+8, tanpa DST

/**
 * Nomor dokumen stabil dan mudah dibaca: VN-<tanggal terbit WITA>-<8 hex pertama id>,
 * mis. VN-20261104-1A2B3C4D. Bagian hex = awal UUID invoice (cari tanpa peka huruf).
 */
export function invoiceNumber(id: string, createdAt: string): string {
  const hex = id.replace(/-/g, '').slice(0, 8).toUpperCase();
  const t = Date.parse(createdAt);
  if (Number.isNaN(t)) return `VN-${hex}`; // toISOString() melempar untuk tanggal rusak
  return `VN-${new Date(t + WITA_OFFSET_MS).toISOString().slice(0, 10).replace(/-/g, '')}-${hex}`;
}
