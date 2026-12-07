'use client';

import { useEffect } from 'react';
import { usePathname } from 'next/navigation';
import { trackPageview } from './track';

/**
 * B-TRACKWEB — pageview anonim untuk seluruh surface (marketing).
 * Render null; kirim sekali on mount dan setiap pathname berubah.
 * Seluruh kegagalan senyap di dalam trackPageview().
 */
export default function TrackPageview() {
  const pathname = usePathname();
  useEffect(() => {
    const visitWhenVisible = () => {
      if (document.visibilityState === 'visible') {
        document.removeEventListener('visibilitychange', visitWhenVisible);
        trackPageview();
      }
    };
    document.addEventListener('visibilitychange', visitWhenVisible);
    visitWhenVisible();
    return () => document.removeEventListener('visibilitychange', visitWhenVisible);
  }, [pathname]);
  return null;
}
