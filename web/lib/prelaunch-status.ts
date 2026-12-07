/** Only a successful, explicit server response may open UI admission. */
export function admissionClosed(value: unknown): boolean {
  return !value || typeof value !== 'object' || !('enabled' in value) || value.enabled !== false;
}

/** An unknown observation must not replace a previously confirmed display. */
export function displayVerdict(value: unknown): boolean | null {
  if (!value || typeof value !== 'object' || !('enabled' in value)) return null;
  if ('status' in value && value.status === 'unknown') return null;
  return typeof value.enabled === 'boolean' ? value.enabled : null;
}

// Kill the coming-soon flash on repeat loads: the last SUCCESSFUL status
// verdict is cached and applied before the first fetch resolves — and kept
// on screen when a later fetch fails (keluhan owner 1 Nov: Coming Soon
// muncul "seringkali" meski toggle OFF, karena cache 30 mnt cepat kedaluwarsa
// + fetch gagal membalik UI ke closed). Fail-closed tetap untuk pengunjung
// dengan TIDAK ada cache terpakai (kunjungan pertama / kedaluwarsa /
// malformed). Server gates (DB guard, auth) tetap penegak sesungguhnya.
const CACHE_KEY = 'vn.prelaunch.ui.closed';
const CACHE_TTL_MS = 8 * 60 * 60 * 1000;

type MinimalStorage = { getItem(key: string): string | null; setItem(key: string, value: string): void };

export function readClosedCache(storage?: MinimalStorage): boolean | null {
  const store = storage ?? (typeof window !== 'undefined' ? window.localStorage : undefined);
  try {
    const raw = store?.getItem(CACHE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as { closed?: unknown; at?: unknown };
    if (typeof parsed.closed !== 'boolean' || typeof parsed.at !== 'number' || !Number.isFinite(parsed.at)) return null;
    if (Date.now() - parsed.at > CACHE_TTL_MS) return null;
    return parsed.closed;
  } catch { return null; }
}

export function writeClosedCache(closed: boolean, storage?: MinimalStorage): void {
  const store = storage ?? (typeof window !== 'undefined' ? window.localStorage : undefined);
  try { store?.setItem(CACHE_KEY, JSON.stringify({ closed, at: Date.now() })); } catch { /* private mode / quota */ }
}
