'use client';

import { useEffect, useRef } from 'react';
import { useRouter } from 'next/navigation';

/**
 * FUP-01 — guard navigasi saat ada perubahan lokal yang belum diterbitkan.
 *
 * Locally edited fields are not on the server yet, so leaving the page would
 * silently drop them. The guard covers link clicks, the back button and a tab
 * close, and asks the same question in every case.
 */
export function useDraftNavGuard(active: boolean, message: () => string) {
  const router = useRouter();
  const msgRef = useRef(message);
  useEffect(() => {
    msgRef.current = message;
  }, [message]);
  const pushedRef = useRef(false);
  const mountedRef = useRef(true);
  const pendingBacksRef = useRef(0);
  const pendingNavRef = useRef<string | null>(null);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  useEffect(() => {
    if (!active || typeof window === 'undefined') {
      if (typeof window !== 'undefined' && pushedRef.current) {
        pushedRef.current = false;
        const st = window.history.state as { vnDraftGuard?: unknown } | null;
        if (st && st.vnDraftGuard && pendingBacksRef.current === 0) {
          pendingBacksRef.current += 1;
          window.history.back();
        }
      }
      return;
    }
    const existing = window.history.state as { vnDraftGuard?: unknown } | null;
    if (existing && existing.vnDraftGuard) {
      pushedRef.current = true;
    } else if (!pushedRef.current) {
      pushedRef.current = true;
      window.history.pushState({ vnDraftGuard: true }, '');
    }
    const onPop = () => {
      if (pendingBacksRef.current > 0) {
        pendingBacksRef.current -= 1;
        const nav = pendingNavRef.current;
        pendingNavRef.current = null;
        if (nav) {
          router.push(nav);
          return;
        }
        const st = window.history.state as { vnDraftGuard?: unknown } | null;
        if (!(st && st.vnDraftGuard)) {
          pushedRef.current = true;
          window.history.pushState({ vnDraftGuard: true }, '');
        }
        return;
      }
      const st = window.history.state as { vnDraftGuard?: unknown } | null;
      if (st && st.vnDraftGuard) {
        pushedRef.current = true;
        return;
      }
      if (window.confirm(msgRef.current())) {
        pushedRef.current = false;
        pendingBacksRef.current += 1;
        window.history.back();
      } else if (!pushedRef.current && pendingBacksRef.current === 0) {
        pushedRef.current = true;
        window.history.pushState({ vnDraftGuard: true }, '');
      }
    };
    const onBeforeUnload = (e: BeforeUnloadEvent) => {
      e.preventDefault();
    };
    const onClick = (e: MouseEvent) => {
      if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
      const el = e.target as HTMLElement | null;
      const a = el?.closest?.('a[href]') as HTMLAnchorElement | null | undefined;
      if (!a || a.target === '_blank' || a.hasAttribute('download')) return;
      const href = a.getAttribute('href') ?? '';
      if (!href || href.startsWith('#') || /^(https?:|mailto:|tel:)/.test(href)) return;
      e.preventDefault();
      e.stopPropagation();
      if (!window.confirm(msgRef.current())) return;
      if (pushedRef.current && pendingBacksRef.current === 0) {
        pushedRef.current = false;
        pendingBacksRef.current += 1;
        pendingNavRef.current = href;
        window.history.back();
      } else {
        router.push(href);
      }
    };
    window.addEventListener('beforeunload', onBeforeUnload);
    document.addEventListener('click', onClick, true);
    window.addEventListener('popstate', onPop);
    return () => {
      window.removeEventListener('beforeunload', onBeforeUnload);
      document.removeEventListener('click', onClick, true);
      window.removeEventListener('popstate', onPop);
      if (mountedRef.current) {
        if (pushedRef.current) {
          pushedRef.current = false;
          if (pendingBacksRef.current === 0) {
            pendingBacksRef.current += 1;
            window.history.back();
          }
        }
      } else {
        pushedRef.current = false;
      }
    };
  }, [active, router]);
}
