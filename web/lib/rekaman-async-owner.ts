// C5 (VOICE-REFACTOR-RUN3-20261108) — pemilik operasi async editor rekaman.
// R4-01 (VOICE-REFACTOR-RUN4-20261108): scope token dipersempit per operasi —
// kind boleh memuat identitas turn (`clip:<turnId>`) sehingga preview dua
// giliran BERBEDA tidak saling membatalkan; resetPrefix/resetAll menutup
// invalidasi massal (pindah item, edit voice/locale, remove/reorder, unmount).
//
// Satu owner untuk semua operasi async halaman rekaman (load, save/preview,
// upload, publish): token per-kelas operasi — respons lama yang datang
// terlambat TIDAK boleh menimpa state entity yang lebih baru (W01-g: preview
// A ditahan, B selesai lebih dulu → UI/audio milik B; pindah item A→B tidak
// menerima hasil lama A). Murni tanpa React — logika owner diuji di node
// --test; halaman jadi pemanggil tipis.
//
// Kontrak:
//  - begin(kind) → token monoton per kind. isCurrent(kind, token) hanya
//    benar untuk token TERBARU kind itu.
//  - reset(kind) → token naik tanpa operasi baru (batalkan semua in-flight
//    kind itu: pindah item/unmount/reload).
//  - resetPrefix(prefix) → reset SEMUA kind yang sama persis atau
//    berawalan `<prefix>:` — invalidasi massal satu kelompok operasi.
//  - resetAll() → reset seluruh kind (unmount).
//  - Entity binding: beginWith(kind, entity) menyimpan entity saat mulai;
//    stillOn(kind, token, entity) = token masih terbaru DAN entity masih
//    sama — pola "hasil lama tidak menimpa entity baru".

export type AsyncOwner = {
  begin: (kind: string) => number;
  beginWith: (kind: string, entity: string) => number;
  isCurrent: (kind: string, token: number) => boolean;
  stillOn: (kind: string, token: number, entity: string) => boolean;
  reset: (kind: string) => void;
  resetPrefix: (prefix: string) => void;
  resetAll: () => void;
  current: (kind: string) => number;
};

export function createAsyncOwner(): AsyncOwner {
  const seq = new Map<string, number>();
  const entity = new Map<string, string>();
  const next = (kind: string): number => {
    const v = (seq.get(kind) ?? 0) + 1;
    seq.set(kind, v);
    return v;
  };
  // token terus monoton — kind tidak pernah dihapus dari seq supaya token
  // lama tidak pernah "hidup kembali" walau map tumbuh terbatas jumlah kind.
  const resetMatching = (match: (kind: string) => boolean): void => {
    for (const kind of [...seq.keys()]) {
      if (match(kind)) {
        next(kind);
        entity.delete(kind);
      }
    }
  };
  return {
    begin: (kind) => next(kind),
    beginWith: (kind, ent) => {
      entity.set(kind, ent);
      return next(kind);
    },
    isCurrent: (kind, token) => (seq.get(kind) ?? 0) === token,
    stillOn: (kind, token, ent) =>
      (seq.get(kind) ?? 0) === token && (entity.get(kind) ?? '') === ent,
    reset: (kind) => {
      next(kind);
      entity.delete(kind);
    },
    resetPrefix: (prefix) => {
      resetMatching((k) => k === prefix || k.startsWith(`${prefix}:`));
    },
    resetAll: () => {
      resetMatching(() => true);
    },
    current: (kind) => seq.get(kind) ?? 0,
  };
}
