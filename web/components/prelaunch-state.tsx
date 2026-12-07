'use client';

import { createContext, useCallback, useContext, useEffect, useRef, useState } from 'react';
import { getApiBase } from '@/lib/env';
import { trackOutreachMode } from '@/lib/track';
import { displayVerdict, readClosedCache, writeClosedCache } from '@/lib/prelaunch-status';

const Context = createContext({ enabled: true, refresh: async () => {} });

export function PrelaunchStateProvider({ children, initial = true }: { children: React.ReactNode; initial?: boolean }) {
  const [enabled, setEnabled] = useState(initial);
  // SSR "terbuka" (initial === false) adalah verdict segar dari API — bila fetch di browser
  // gagal (CORS, jaringan, API restart saat deploy), pertahankan, jangan fail-closed ke
  // Coming Soon (root cause staging 18 Nov 2026). Aman: penutupan pendaftaran ditegakkan
  // API + DB, bukan oleh tampilan ini. SSR "tertutup" tetap fail-closed seperti sebelumnya.
  const confirmed = useRef<boolean | null>(initial === false ? false : null);
  const generation = useRef(0);
  const pending = useRef<AbortController | null>(null);
  const refresh = useCallback(async () => {
    const current = ++generation.current;
    pending.current?.abort();
    const controller = new AbortController();
    pending.current = controller;
    const timer = setTimeout(() => controller.abort(), 3500);
    // known = verdict dari respons nyata; null = jaringan/error → fail-closed
    // tanpa menimpa cache verdict terakhir yang valid.
    let known: boolean | null = null;
    try {
      const response = await fetch(`${getApiBase()}/api/prelaunch/status`, {
        cache: 'no-store', redirect: 'error', signal: controller.signal,
      });
      known = response.ok ? displayVerdict(await response.json()) : null;
    } catch { /* A timeout, malformed response or offline state closes the UI. */ }
    finally { clearTimeout(timer); }
    if (known === null) {
      // FORM-UX (1 Nov): fetch gagal/timeout → PERTAHANKAN verdict cache
      // terakhir di layar (jangan balik ke Coming Soon). Fail-closed hanya
      // bila sama sekali tidak ada verdict terpakai (kunjungan pertama).
      if (confirmed.current === null && readClosedCache() === null && current === generation.current) setEnabled(true);
      return;
    }
    if (current === generation.current) {
      trackOutreachMode(known);
      confirmed.current = known;
      writeClosedCache(known);
      setEnabled(known);
    }
  }, []);
  useEffect(() => {
    // Terapkan verdict cache SEKETIKA saat mount — sebelum fetch pertama —
    // supaya halaman normal tidak sempat "berkedip" Coming Soon (keluhan
    // owner 1 Nov 2026). Kunjungan pertama tanpa cache tetap fail-closed.
    const cached = readClosedCache();
    // LF-083: SSR "open" (false) is a confirmed fresh verdict — a stale cached "closed"
    // must not cover it. SSR "closed" may be a fail-closed fetch error, so a cached
    // verdict still applies there (no Coming Soon flash for returning visitors).
    if (cached !== null && initial) {
      confirmed.current = cached;
      setEnabled(cached);
    }
    const requestGeneration = generation;
    const pendingRequest = pending;
    let active = true;
    let timer: ReturnType<typeof setTimeout>;
    // LF-049: hidden tabs do not poll; visible tabs check every 30 s and immediately on
    // focus/return, so opening admission still shows up without a 5 s poll per tab.
    async function poll() {
      if (!document.hidden) await refresh();
      if (active) timer = setTimeout(poll, 30000);
    }
    const focus = () => { if (!document.hidden) void refresh(); };
    void poll();
    window.addEventListener('focus', focus);
    document.addEventListener('visibilitychange', focus);
    return () => {
      active = false;
      clearTimeout(timer);
      window.removeEventListener('focus', focus);
      document.removeEventListener('visibilitychange', focus);
      ++requestGeneration.current;
      pendingRequest.current?.abort();
    };
  }, [refresh, initial]);
  return <Context.Provider value={{ enabled, refresh }}>{children}</Context.Provider>;
}

export function usePrelaunch() { return useContext(Context).enabled; }
export function useRefreshPrelaunch() { return useContext(Context).refresh; }
