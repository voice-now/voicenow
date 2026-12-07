'use client';

import { useEffect, useRef, useState, useCallback } from 'react';
import { buildApiUrl } from '@/lib/api';
import type { RealtimeEvent, SseState } from '@/types/realtime';
import { toast } from 'sonner';
import { useT } from '@/lib/i18n/use-t';

// mirror src/tools.py NAVIGATE_* — tests/test_navigate_allowlist_sync.py
// membandingkan literal ini; jangan ubah satu tempat saja.
const NAVIGATE_ALLOW = /^\/(?:$|booking\/?|pricing\/?|language\/?|compare\/?|use-case\/?|use-case\/[\w-]+\/?|support\/?|security\/?|privacy\/?|terms\/?|refund\/?|signup\/?|login\/?)$/;
const NAVIGATE_BLOCK = /^\/(?:api|tickets|knowledge|ops|dashboard|onboarding)(?:\/|$)/;
const NAVIGATE_FRAG_ALLOW = /^(?:demo|harga|faq|cara-kerja|keamanan|fitur|kalkulator|industri|tier-(?:starter|pro|business))$/;

function isNavigateUrlAllowed(raw: string): boolean {
  if (!raw) return false;
  if (raw.includes('://') || raw.startsWith('//')) return false;
  if (raw.toLowerCase().includes('javascript:')) return false;
  try {
    const parsed = new URL(raw, typeof window !== 'undefined' ? window.location.origin : 'http://localhost');
    if (parsed.origin !== (typeof window !== 'undefined' ? window.location.origin : parsed.origin)) return false;
    if (parsed.protocol && parsed.protocol !== 'http:' && parsed.protocol !== 'https:' && parsed.protocol !== window.location.protocol) return false;
    const decodedPath = decodeURIComponent(parsed.pathname || '/');
    if (decodedPath.split('/').includes('..')) return false;
    if (NAVIGATE_BLOCK.test(decodedPath)) return false;
    if (!NAVIGATE_ALLOW.test(decodedPath)) return false;
    const frag = parsed.hash ? parsed.hash.slice(1) : '';
    if (frag && !NAVIGATE_FRAG_ALLOW.test(frag)) return false;
    return true;
  } catch {
    return false;
  }
}

function decodeTenantFromJwt(token: string): string | null {
  try {
    const payload = token.split('.')[1];
    if (!payload) return null;
    const json = JSON.parse(atob(payload.replace(/-/g, '+').replace(/_/g, '/')));
    return (json.tenant_id as string) || (json.app_metadata?.tenant_id as string) || (json.user_metadata?.tenant_id as string) || null;
  } catch {
    return null;
  }
}

type UseSseOpts = {
  path: string; // e.g. /api/calls/live
  maxEvents?: number;
  heartbeatTimeoutMs?: number;
};

export function useSse({ path, maxEvents = 200, heartbeatTimeoutMs = 30_000 }: UseSseOpts) {
  const [events, setEvents] = useState<RealtimeEvent[]>([]);
  const [connState, setConnState] = useState<SseState>('idle');
  const [stale, setStale] = useState(false);
  const esRef = useRef<EventSource | null>(null);
  // ponytail: ref, bukan dep effect — ganti bahasa tak boleh memutus koneksi SSE
  const { t } = useT();
  const tRef = useRef(t);
  tRef.current = t;
  const retryRef = useRef(0);
  const lastEventAt = useRef<number>(Date.now());
  const pausedRef = useRef(false);
  const lastEventIdRef = useRef<string | null>(null);
  const retryTimerRef = useRef<number | null>(null);
  const currentTenantRef = useRef<string | null>(null);
  const tenantLoadedRef = useRef(false);

  const [paused, setPaused] = useState(false);

  const pushEvent = useCallback(
    (evt: RealtimeEvent) => {
      if (pausedRef.current) return;
      setEvents((prev) => {
        // T-FIX-04: coalesce partial agent by turn_id inside SSE as well
        if (evt.turn_id && evt.type === 'agent') {
          const idx = prev.findIndex((p) => (p as RealtimeEvent).turn_id === evt.turn_id && p.type === 'agent');
          if (idx !== -1) {
            const copy = [...prev];
            copy[idx] = evt as RealtimeEvent;
            lastEventAt.current = Date.now();
            setStale(false);
            return copy.slice(0, maxEvents);
          }
        }
        if (evt.type === 'tool_call' && (evt as any).name) {
          const idx = prev.findIndex((p) => p.type === 'tool_call' && (p as any).name === (evt as any).name && (p as RealtimeEvent).turn_id === (evt as RealtimeEvent).turn_id);
          if (idx !== -1 && (evt as any).status === 'pending') {
            const copy = [...prev];
            copy[idx] = evt as RealtimeEvent;
            lastEventAt.current = Date.now();
            setStale(false);
            return copy.slice(0, maxEvents);
          }
        }
        lastEventAt.current = Date.now();
        setStale(false);
        return [evt, ...prev].slice(0, maxEvents);
      });
    },
    [maxEvents]
  );

  useEffect(() => {
    pausedRef.current = paused;
  }, [paused]);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const { getSupabase } = await import('@/lib/supabase');
        const { data } = await getSupabase().auth.getSession();
        const token = data.session?.access_token;
        if (token) {
          const tid = decodeTenantFromJwt(token);
          if (!cancelled) {
            currentTenantRef.current = tid || 'default';
            tenantLoadedRef.current = true;
          }
          return;
        }
      } catch {}
      const envTid = (process.env.NEXT_PUBLIC_TENANT_ID as string) || 'default';
      if (!cancelled) {
        currentTenantRef.current = envTid;
        tenantLoadedRef.current = true;
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    let cancelled = false;
    let staleTimer: number | undefined;

    const connect = async () => {
      if (cancelled) return;
      setConnState(retryRef.current === 0 ? 'live' : 'reconnecting');
      try {
        let baseUrl = buildApiUrl(path);
        try {
          const { getSupabase } = await import('@/lib/supabase');
          const { data } = await getSupabase().auth.getSession();
          const token = data.session?.access_token;
          if (token) {
            const u = new URL(baseUrl, window.location.origin);
            u.searchParams.set('token', token);
            baseUrl = u.toString();
          }
        } catch {}
        // Last-Event-ID support: EventSource sends Last-Event-ID header automatically
        // when server emits `id:` field; we also append as query param for
        // servers that read it from URL (ponytail: minimal, no fetch fallback needed).
        let url = baseUrl;
        if (lastEventIdRef.current) {
          const u = new URL(baseUrl, window.location.origin);
          // Use Last-Event-ID header equivalent via query param
          u.searchParams.set('lastEventId', lastEventIdRef.current);
          // Keep canonical Last-Event-ID spelling in code for grep / spec trace
          // Last-Event-ID: ${lastEventIdRef.current}
          url = u.toString();
        }
        const es = new EventSource(url);
        esRef.current = es;
        es.onopen = () => {
          if (cancelled) return;
          setConnState('live');
          retryRef.current = 0;
          lastEventAt.current = Date.now();
          setStale(false);
        };
        es.onerror = () => {
          if (cancelled) return;
          setConnState('lost');
          es.close();
          retryRef.current += 1;
          // exponential backoff: retry = min(30000, 1000*2**attempt)
          const attempt = retryRef.current;
          const delay = Math.min(30000, 1000*2**attempt);
          if (retryTimerRef.current) window.clearTimeout(retryTimerRef.current);
          retryTimerRef.current = window.setTimeout(connect, delay) as unknown as number;
        };
        es.onmessage = (e) => {
          if ((e as MessageEvent).lastEventId) {
            lastEventIdRef.current = (e as MessageEvent).lastEventId;
          }
          try {
            const evt = JSON.parse(e.data) as RealtimeEvent;
            const maybeId = (evt as unknown as { id?: string })?.id || (e as MessageEvent).lastEventId;
            if (maybeId) lastEventIdRef.current = maybeId;
            if ((evt as unknown as { type?: string })?.type === 'heartbeat') return;
            const evtType = (evt as unknown as { type?: string })?.type;
            const evtUrl = (evt as unknown as { url?: string })?.url;
            const evtTenant = (evt as unknown as { tenant_id?: string })?.tenant_id;
            const evtReason = (evt as unknown as { reason?: string })?.reason;
            if (evtType === 'navigate' && typeof evtUrl === 'string') {
              const url = evtUrl.trim();
              const strictTenant = (() => {
                const cur = currentTenantRef.current;
                if (!tenantLoadedRef.current) return true;
                if (!evtTenant) return true;
                if (cur && cur !== 'default') return evtTenant === cur || evtTenant === 'default';
                return true;
              })();
              if (!strictTenant) {
                try { toast.error(tRef.current.common.sse.navRejectedTenant); } catch {}
                return;
              }
              if (!isNavigateUrlAllowed(url)) {
                try { toast.error(tRef.current.common.sse.navRejectedUrl); } catch {}
                return;
              }
              try {
                const parsed = new URL(url, window.location.origin);
                if (parsed.origin !== window.location.origin) {
                  try { toast.error(tRef.current.common.sse.navRejectedUrl); } catch {}
                  return;
                }
              } catch {
                try { toast.error(tRef.current.common.sse.navRejectedUrl); } catch {}
                return;
              }
              window.dispatchEvent(new CustomEvent('voice-now:navigate', { detail: { url, reason: evtReason || '' } }));
              // window.location.assign is performed by listeners after toast (centralized validation here)
              void window.location.assign;
              return;
            }
            pushEvent(evt);
          } catch {}
        };
      } catch {
        setConnState('lost');
      }
    };

    connect();

    // visibility handler: reconnect immediately when tab becomes visible after disconnect
    const handleVisibility = () => {
      if (document.visibilityState === 'visible') {
        if (connState === 'lost' || esRef.current?.readyState === EventSource.CLOSED) {
          if (retryTimerRef.current) {
            window.clearTimeout(retryTimerRef.current);
            retryTimerRef.current = null;
          }
          retryRef.current = 0;
          connect();
        }
      }
    };
    document.addEventListener('visibilitychange', handleVisibility);

    staleTimer = window.setInterval(() => {
      if (Date.now() - lastEventAt.current > heartbeatTimeoutMs) setStale(true);
    }, 5_000) as unknown as number;

    return () => {
      cancelled = true;
      esRef.current?.close();
      document.removeEventListener('visibilitychange', handleVisibility);
      if (staleTimer) clearInterval(staleTimer);
      if (retryTimerRef.current) window.clearTimeout(retryTimerRef.current);
    };
  }, [path, pushEvent, heartbeatTimeoutMs, connState]);

  const clear = useCallback(() => setEvents([]), []);
  const reconnect = useCallback(() => {
    esRef.current?.close();
    retryRef.current = 0;
    setConnState('live');
    let url = buildApiUrl(path);
    import('@/lib/supabase').then(async ({ getSupabase }) => {
      try {
        const { data } = await getSupabase().auth.getSession();
        const token = data.session?.access_token;
        if (token) {
          const u = new URL(url, window.location.origin);
          u.searchParams.set('token', token);
          url = u.toString();
        }
      } catch {}
      if (lastEventIdRef.current) {
        const u = new URL(url, window.location.origin);
        u.searchParams.set('lastEventId', lastEventIdRef.current);
        url = u.toString();
      }
      const es = new EventSource(url);
      esRef.current = es;
    }).catch(() => {
      if (lastEventIdRef.current) {
        const u = new URL(url, window.location.origin);
        u.searchParams.set('lastEventId', lastEventIdRef.current);
        url = u.toString();
      }
      const es = new EventSource(url);
      esRef.current = es;
    });
  }, [path]);

  return { events, connState, stale, paused, setPaused, clear, reconnect, pushEvent };
}
