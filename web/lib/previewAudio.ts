/** Shared persona-audio preview helper (P2-3) — single play+revoke+cache strategy.
 *
 * Cache stores Blobs (not object URLs): each play mints a fresh object URL
 * that playPreview revokes on ended/error, so a cached entry stays playable
 * and repeat clicks are cache hits (no second network request).
 *
 * ONB-A1 (keluhan user 6 Okt): dulu setiap playPreview membuat Audio baru
 * TANPA menghentikan yang lama — klik kartu Rizky saat Jennifer masih berbunyi
 * memutar dua suara sekaligus, dan pindah langkah onboarding tidak menghentikan
 * audio sama sekali. Kini modul melacak SATU Audio aktif: play baru menghentikan
 * yang lama (stopPreview), dan konsumen memanggil stopPreview saat unmount.
 */

let currentAudio: HTMLAudioElement | null = null;

/** Hentikan preview yang sedang berbunyi (aman dipanggil berkali-kali). */
export function stopPreview(): void {
  if (currentAudio) {
    const audio = currentAudio;
    currentAudio = null;
    audio.onended = null;
    audio.onerror = null;
    try {
      audio.pause();
    } catch {
      // elemen mungkin sudah terlepas — abaikan
    }
  }
}

export function playPreview(url: string): Promise<void> {
  stopPreview();
  const audio = new Audio(url);
  currentAudio = audio;
  const cleanup = () => {
    if (currentAudio === audio) currentAudio = null;
    URL.revokeObjectURL(url);
  };
  audio.onended = cleanup;
  audio.onerror = cleanup;
  return audio.play().then(
    () => {},
    (e: unknown) => {
      cleanup();
      throw e instanceof Error ? e : new Error(String(e));
    },
  );
}

export class PersonaPreviewCache {
  private blobs = new Map<string, Blob>();

  get(key: string): Blob | undefined {
    return this.blobs.get(key);
  }

  set(key: string, blob: Blob): void {
    this.blobs.set(key, blob);
  }

  has(key: string): boolean {
    return this.blobs.has(key);
  }

  clear(): void {
    this.blobs.clear();
  }

  get size(): number {
    return this.blobs.size;
  }
}
