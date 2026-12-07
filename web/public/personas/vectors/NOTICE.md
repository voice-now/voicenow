# Avatar persona vektor — atribusi & lisensi

Status: AKTIF · 12 Oktober 2026 · cakupan: `web/public/personas/vectors/`.

## Sumber

- 12 avatar manusia (`persona-v1-01.svg` … `persona-v1-12.svg`):
  gaya **Personas oleh Draftbit** (https://personas.draftbit.com/),
  dibuat via **DiceBear** (`@dicebear/core@9.4.2` +
  `@dicebear/personas@9.4.2`, prosedur resmi: `createAvatar(style,
  { seed: <avatar-id>, backgroundColor: ['edf8ef'] })`), seed = id avatar
  (mis. seed `persona-v1-01` → `persona-v1-01.svg`). Slot `persona-v1-04`
  diganti satu kali (seed `persona-v1-04c`) karena seed awal merender figur
  bayi — gaya, versi, dan opsi sama. File disalin apa adanya ke repo ini;
  tidak ada runtime dependency, panggilan API/CDN, atau data user yang
  dikirim ke mana pun.
- 1 ikon netral (`voice-neutral-v1.svg`): **milik proyek** (dibuat untuk
  sprint ini, palet forest/mint), bukan dari DiceBear.

## Lisensi

- Gaya Personas oleh Draftbit: **CC BY 4.0**
  (https://creativecommons.org/licenses/by/4.0/).
  Hanya *style*-nya yang CC BY 4.0 — kode/library DiceBear sendiri MIT
  (https://www.dicebear.com/licenses/). File ini memenuhi kewajiban
  atribusi: kredit pembuat + tautan lisensi + catatan perubahan (satu slot
  diganti, di atas).
- Ikon `voice-neutral-v1.svg`: milik proyek, bebas dipakai dalam repo ini.

## Registry kanonis

`src/persona_avatar_catalog.json` (id, label, relative static path, version,
credit) adalah satu-satunya allowlist — backend (UI-A03) memvalidasi
`avatar_key` terhadap file itu, bukan terhadap folder ini. Jangan
rename/hapus id yang sudah dipakai; id stabil (`persona-v1-NN`,
`voice-neutral-v1`), ≤64 karakter.

## Keamanan SVG

Seluruh SVG distribusi diperiksa: parse XML valid, punya `viewBox`, tanpa
`<script>`, tanpa atribut event-handler (`on*`), tanpa `<foreignObject>`,
tanpa href eksternal (`http`), tanpa raster base64. Render via `<img>`
statis — jangan `innerHTML` dari DB. Cek: `runs/UI-A/UI-A02/check_avatars.py`.
