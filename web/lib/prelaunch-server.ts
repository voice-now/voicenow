import 'server-only';
import { cache } from 'react';
import { getApiBase } from './env';
import { admissionClosed } from './prelaunch-status';

// FETCH-SERVER-SSR: fetch di server butuh URL absolut. Di dev NEXT_PUBLIC_API_BASE_URL
// sengaja kosong (browser memakai path relatif lewat proxy Next), sehingga dulu
// `getApiBase()` kosong → fail-closed → /signup & /start selalu SSR "Coming soon"
// walau admission staging terbuka (baru terbuka setelah hidrasi). Fallback loopback
// hanya untuk non-production; produksi wajib memakai NEXT_PUBLIC_API_BASE_URL.
function serverApiBase(): string {
  const publicBase = getApiBase();
  if (publicBase) return publicBase;
  if (process.env.NODE_ENV === 'production') return '';
  return `http://127.0.0.1:${process.env.DEV_API_PORT || '3000'}`;
}

// cache() = dedup per-request React: generateMetadata (layout) dan body layout
// membagi satu fetch status, bukan dua. Fail-closed tidak berubah.
export const getPrelaunch = cache(async function getPrelaunch(): Promise<boolean> {
  try {
    const base = serverApiBase();
    if (!base) return true;
    const response = await fetch(`${base}/api/prelaunch/status`, {
      cache: 'no-store', redirect: 'error', signal: AbortSignal.timeout(3500),
    });
    return !response.ok || admissionClosed(await response.json());
  } catch {
    return true;
  }
});
