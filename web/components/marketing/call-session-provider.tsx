'use client';

import { createContext, useContext, useEffect, useRef, useState, type ReactNode } from 'react';
import { usePathname, useRouter } from 'next/navigation';
import { toast } from 'sonner';
import { useCallSession } from '@/hooks/use-call-session';
import { setTurnstileRequired } from '@/lib/turnstile';
import {
  LANDING_SCREEN_SECTIONS,
  demoContextForPath,
  isDemoSurface,
  screenForPath,
  type DemoScreen,
} from '@/lib/demo-context';

/** null while the gate is still being fetched. */
type CallSession = ReturnType<typeof useCallSession> & { demoEnabled: boolean | null };

const CallSessionContext = createContext<CallSession | null>(null);

const SPOTLIGHT_MS = 2600;

/** DEMO-V2: gulir ke elemen #id lalu sorot sebentar. false = elemen belum ada. */
function showOnScreen(id: string): boolean {
  const el = document.getElementById(id);
  if (!el) return false;
  const reduced = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
  el.scrollIntoView({ behavior: reduced ? 'auto' : 'smooth', block: 'center', inline: 'center' });
  el.classList.remove('vn-spotlight');
  void el.offsetWidth; // restart animasi bila target yang sama disorot lagi
  el.classList.add('vn-spotlight');
  window.setTimeout(() => el.classList.remove('vn-spotlight'), SPOTLIGHT_MS);
  return true;
}

/** Tunggu elemen muncul setelah pindah halaman (maks ±3 dtk), lalu sorot. */
function showWhenReady(id: string, then?: () => void) {
  let tries = 0;
  const tick = () => {
    if (showOnScreen(id)) {
      then?.();
      return;
    }
    if (++tries < 30) window.setTimeout(tick, 100);
  };
  tick();
}

/**
 * One call session for the whole public surface (marketing + /signup + /login +
 * /onboarding). DEMO-V2: lives in the root layout so the agent can open signup
 * without ending the call; outside the demo surface the hook stays idle (no
 * Turnstile/device work) and a live call is hung up.
 *
 * ponytail: the <audio> lives here, mounted once. Rendering it inside a consumer
 * that unmounts (the widget's expanded panel) reassigns audioElRef to a fresh
 * element, and srcObject — set once in pc.ontrack — is never re-applied, so the
 * agent goes silent mid-call.
 */
export function CallSessionProvider({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const onSurface = isDemoSurface(pathname);
  const cs = useCallSession({ idle: !onSurface });
  const router = useRouter();
  const [demoEnabled, setDemoEnabled] = useState<boolean | null>(true);
  // MIR-01: dedupe — jangan kirim page_view untuk konteks yang sama berulang.
  const lastCtxRef = useRef<string | null>(null);
  const lastScreenRef = useRef<DemoScreen | null>(null);
  const { state: callState, hangup, sendPageView, sendScreen } = cs;
  const live = callState === 'connected' || callState === 'connecting';

  // DEMO-V2: panggilan demo tidak ikut ke dashboard/admin.
  useEffect(() => {
    if (!onSurface && live) hangup();
  }, [onSurface, live, hangup]);

  // MIR-01: mirror halaman saat panggilan hidup — route berubah atau section
  // #harga terlihat di beranda → event enum lewat data channel (server-side
  // whitelist; teks bebas tidak mungkin lolos).
  useEffect(() => {
    if (callState !== 'connected') return;
    const send = (ctx: string | null | undefined) => {
      if (ctx && ctx !== lastCtxRef.current) {
        lastCtxRef.current = ctx;
        sendPageView(ctx as 'hero' | 'pricing' | 'language' | 'use-case');
      }
    };
    send(demoContextForPath(pathname));
    const harga = document.getElementById('harga');
    let io: IntersectionObserver | null = null;
    if (harga) {
      io = new IntersectionObserver(
        ([e]) => send(e.isIntersecting ? 'pricing' : demoContextForPath(pathname)),
        { threshold: 0.4 },
      );
      io.observe(harga);
    }
    return () => io?.disconnect();
  }, [callState, pathname, sendPageView]);

  // DEMO-V2: bagian layar yang sedang dilihat → agen tahu apa yang ada di layar.
  // Beranda: section paling dominan, dikirim setelah stabil 1,2 dtk (gulir cepat
  // tidak membanjiri sesi). Halaman lain: satu layar per halaman.
  useEffect(() => {
    if (callState !== 'connected') return;
    const report = (screen: DemoScreen | undefined) => {
      if (screen && screen !== lastScreenRef.current) {
        lastScreenRef.current = screen;
        sendScreen(screen);
      }
    };
    const pageScreen = screenForPath(pathname);
    if (pageScreen) {
      report(pageScreen);
      return;
    }
    if (pathname !== '/') return;
    const ratios = new Map<string, number>();
    let timer: number | undefined;
    const io = new IntersectionObserver(
      (entries) => {
        for (const e of entries) ratios.set(e.target.id, e.isIntersecting ? e.intersectionRatio : 0);
        let best: string | null = null;
        let bestRatio = 0;
        for (const [id, r] of ratios) if (r > bestRatio) [best, bestRatio] = [id, r];
        const screen = LANDING_SCREEN_SECTIONS.find(([id]) => id === best)?.[1];
        window.clearTimeout(timer);
        timer = window.setTimeout(() => report(screen), 1200);
      },
      { threshold: [0, 0.25, 0.5, 0.75] },
    );
    for (const [id] of LANDING_SCREEN_SECTIONS) {
      const el = document.getElementById(id);
      if (el) io.observe(el);
    }
    return () => {
      window.clearTimeout(timer);
      io.disconnect();
    };
  }, [callState, pathname, sendScreen]);

  // ponytail: gate fetched once per demo surface visit; no live push, so it settles on reload.
  // Fails open — a demo that is not configured answers 503/404 from /api/demo/signed-url,
  // which the hook surfaces as `demo_unconfigured` instead of a fake call.
  // Readiness metadata never blocks microphone permission; the signed-url endpoint enforces admission.
  useEffect(() => {
    if (!onSurface) return;
    const base = process.env.NEXT_PUBLIC_API_BASE_URL || '';
    const abort = new AbortController();
    const timer = setTimeout(() => abort.abort(), 4000);
    fetch(`${base}/api/demo/status`, { signal: abort.signal })
      .then((r) => (r.ok ? r.json() : { enabled: true }))
      .then((j) => {
        setDemoEnabled(Boolean(j.enabled));
        // DEMO-V2-SPEED: server tanpa verifikasi Turnstile → signed-url tidak menunggu token.
        if (typeof j.turnstile_required === 'boolean') setTurnstileRequired(j.turnstile_required);
      })
      .catch(() => setDemoEnabled(true))
      .finally(() => clearTimeout(timer));
    return () => {
      clearTimeout(timer);
      abort.abort();
    };
  }, [onSurface]);

  // DEMO-V2: agen menunjukkan bagian situs. Halaman sama → gulir + sorot tanpa
  // pindah route; halaman lain → router.push (panggilan tetap hidup karena
  // provider ada di root), lalu sorot bagian tujuan begitu ter-render.
  useEffect(() => {
    const handler = (e: Event) => {
      const detail = (e as CustomEvent<{ url: string; reason: string }>).detail;
      const url = detail?.url;
      if (!url) return;
      if (typeof document !== 'undefined' && document.visibilityState !== 'visible') return;
      if (!live) {
        toast.error('Navigasi hanya saat panggilan aktif');
        return;
      }
      let target: URL;
      try {
        target = new URL(url, window.location.origin);
      } catch {
        return;
      }
      const id = target.hash.slice(1);
      if (target.pathname === window.location.pathname && !target.search) {
        if (id) showOnScreen(id);
        else window.scrollTo({ top: 0, behavior: 'smooth' });
        return;
      }
      try {
        router.push((target.pathname + target.search + target.hash) as never);
      } catch {
        window.location.assign(url);
        return;
      }
      if (id) showWhenReady(id);
    };
    window.addEventListener('voice-now:navigate', handler as EventListener);
    return () => window.removeEventListener('voice-now:navigate', handler as EventListener);
  }, [live, router]);

  // DEMO-V2: kalkulator diisi agen → tunjukkan kalkulatornya. Di halaman lain,
  // pindah ke beranda lalu kirim ulang angkanya setelah kalkulator ter-mount.
  useEffect(() => {
    const handler = (e: Event) => {
      const detail = (e as CustomEvent<{ missed: number; value: number; replay?: boolean }>).detail;
      if (!detail || detail.replay) return;
      if (showOnScreen('kalkulator')) return;
      router.push('/#kalkulator' as never);
      showWhenReady('kalkulator', () =>
        window.dispatchEvent(new CustomEvent('voice-now:calc', { detail: { ...detail, replay: true } })),
      );
    };
    window.addEventListener('voice-now:calc', handler as EventListener);
    return () => window.removeEventListener('voice-now:calc', handler as EventListener);
  }, [router]);

  return (
    <CallSessionContext.Provider value={{ ...cs, demoEnabled }}>
      {children}
      <audio ref={cs.audioElRef} autoPlay playsInline hidden />
    </CallSessionContext.Provider>
  );
}

export function useCallCtx() {
  const ctx = useContext(CallSessionContext);
  if (!ctx) throw new Error('useCallCtx must be used within CallSessionProvider');
  return ctx;
}
