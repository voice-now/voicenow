'use client';

import { useCallback, useEffect, useRef, useState } from 'react';
import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { ArrowRight, Mic, MicOff, PhoneOff, X } from 'lucide-react';
import { useCallCtx } from '@/components/marketing/call-session-provider';
import { useT } from '@/lib/i18n/use-t';
import { demoContextForPath } from '@/lib/demo-context';
import { VoiceOrb } from './voice-orb';
import { VoiceTranscript } from './voice-transcript';
import { PostCallCard } from './ticket-summary';
import { useMarketingSignup } from './notify-me';

function formatElapsed(ms: number) {
  const s = Math.floor(ms / 1000);
  const mm = String(Math.floor(s / 60)).padStart(2, '0');
  const ss = String(s % 60).padStart(2, '0');
  return `${mm}:${ss}`;
}

/** Apakah elemen `selector` di halaman ini sedang terlihat. Dipasang ulang tiap pindah halaman. */
function useOnScreen(selector: string, pathname: string | null, threshold = 0.25) {
  const [visible, setVisible] = useState(false);
  useEffect(() => {
    const targets = document.querySelectorAll(selector);
    if (!targets.length) return;
    const visibleTargets = new Set<Element>();
    const io = new IntersectionObserver(entries => {
      for (const entry of entries) {
        if (entry.isIntersecting) visibleTargets.add(entry.target);
        else visibleTargets.delete(entry.target);
      }
      setVisible(visibleTargets.size > 0);
    }, { threshold });
    targets.forEach(target => io.observe(target));
    return () => {
      io.disconnect();
      setVisible(false);
    };
  }, [selector, pathname, threshold]);
  return visible;
}

/** A call in progress keeps the pill available as a hang-up affordance. */
function isLiveState(s: string) {
  return s === 'connected' || s === 'connecting';
}

/**
 * MOBILE-CALL-BUBBLE-20261119: selama panggilan hanya pill kontrol + bubble ucapan
 * agen (tanpa panel) supaya halaman yang ditunjukkan agen tetap terlihat dan bisa
 * diketuk, terutama di ponsel. Panel hanya untuk hasil setelah panggilan dan error.
 * `liveOnly` (DEMO-V2, halaman daftar): hanya kontrol panggilan yang sedang hidup, tanpa peluncur demo.
 */
export function FloatingCallWidget({ liveOnly = false }: { liveOnly?: boolean } = {}) {
  const { t, locale } = useT();
  const pathname = usePathname();
  const cs = useCallCtx();
  const signup = useMarketingSignup();
  const [expanded, setExpanded] = useState(false);
  const pillRef = useRef<HTMLButtonElement>(null);
  const closeRef = useRef<HTMLButtonElement>(null);
  const wasExpandedRef = useRef(false);
  // Demo hero desktop terlihat: hero menampilkan caption dan hasilnya sendiri.
  const heroVisible = useOnScreen('#demo', pathname);
  // HERO-CTA-DEMO: tombol demo hero terlihat (juga di ponsel) → peluncur tidak ikut tampil.
  const heroCtaVisible = useOnScreen('[data-hero-cta]', pathname);
  const pageControlsVisible = useOnScreen('[data-demo-dock-clear]', pathname, 0);
  const enabled = cs.demoEnabled;
  const isLive = isLiveState(cs.state);
  const panelOpen = expanded && !isLive;
  const agentEvents = cs.events.filter((e) => e.type === 'agent');

  // Focus only after the visible controls have committed.
  useEffect(() => {
    if (panelOpen) closeRef.current?.focus();
    else if (wasExpandedRef.current) pillRef.current?.focus();
    wasExpandedRef.current = panelOpen;
  }, [panelOpen]);

  // TRIAL-CTA-20261120: panggilan yang tersambung lalu selesai tanpa error → peluncur berganti
  // menjadi CTA trial 7 hari (HP dan desktop). Varian MIR-03 'demo-lagi' tetap menawarkan demo.
  const offerTrial = cs.state === 'closed' && cs.wasLive && !cs.error && cs.postCallCta !== 'demo-lagi';
  const hasDemoTicket = cs.state === 'closed' && cs.ticketPreview?.vertical === 'demo';
  // Panel hanya dibuka otomatis untuk hal yang perlu dibaca: pesan error atau ringkasan roleplay
  // (hero desktop menampilkannya sendiri). Panggilan biasa cukup diakhiri dengan pill trial.
  const needsPanel = Boolean(cs.error) || hasDemoTicket;
  useEffect(() => {
    if (needsPanel && !heroVisible) setExpanded(true);
  }, [needsPanel, heroVisible]);

  // Escape closes the panel without ending the shared session.
  useEffect(() => {
    if (!panelOpen) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setExpanded(false);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [panelOpen]);

  const closePanel = useCallback(() => {
    setExpanded(false);
  }, []);

  const handleStart = useCallback(() => {
    cs.startCall({ demo: true, locale, context: demoContextForPath(pathname), surface: 'widget' });
  }, [cs, locale, pathname]);

  if (liveOnly && !isLive) return null;
  if (enabled !== true) return null;
  // Leave a visible caller in control. The idle dock yields to the plan actions.
  if (pageControlsVisible && !isLive && !panelOpen) return null;
  // Satu ajakan demo per layar: peluncur mundur saat demo atau tombol demo hero terlihat.
  // Pill trial bukan ajakan demo, jadi tetap tampil.
  if ((heroVisible || heroCtaVisible) && !isLive && !offerTrial) return null;

  const errorText = (() => {
    if (!cs.error) return '';
    if (cs.errorCode === 'insecure') return t.widget.error_https;
    if (cs.errorCode === 'mic_denied') return t.widget.error_mic;
    if (cs.errorCode === 'mic_missing') return t.widget.error_mic_missing;
    // DEMO-V2: endpoint signed URL belum dikonfigurasi (503/404) — keadaan jujur,
    // bukan kegagalan mic atau "coba lagi" generik.
    if (cs.errorCode === 'demo_unconfigured') return t.d24.demo.unconfiguredBody;
    if (cs.errorCode === 'call_unavailable') return t.d24.demo.signedUrlFailed;
    return t.widget.error_generic;
  })();

  const humanState = cs.state === 'closed' ? t.widget.ended : t.widget.idle;
  const launcherLabel = locale === 'en' ? 'Talk to Voice Now' : 'Coba Voice Now';
  const pillPosition = 'marketing-scope fixed bottom-[max(1rem,env(safe-area-inset-bottom))] left-1/2 z-40 h-14 -translate-x-1/2 rounded-full shadow-md';
  const pillSurface = 'border border-border bg-card';

  if (isLive) {
    return (
      <>
        {/* Hero desktop sudah menampilkan caption sendiri; jangan dobel. */}
        {!heroVisible && (
          <VoiceTranscript
            bubble
            events={agentEvents}
            levelsRef={cs.levelsRef}
            className="marketing-scope pointer-events-none fixed inset-x-4 bottom-[calc(max(1rem,env(safe-area-inset-bottom))+4rem)] z-40 mx-auto max-w-[340px]"
          />
        )}
        <div
          role="group"
          aria-label={launcherLabel}
          data-testid="widget-live"
          className={`${pillPosition} ${pillSurface} flex items-center gap-2 py-1 pl-2 pr-1.5`}
        >
          <VoiceOrb state={cs.state} levelsRef={cs.levelsRef} size={40} className="shrink-0" />
          <span className="px-1 text-xs font-medium tabular-nums text-muted-foreground">
            {cs.state === 'connected' ? formatElapsed(cs.elapsedMs) : t.widget.connecting}
          </span>
          <button
            type="button"
            data-testid="widget-mute"
            onClick={cs.toggleMute}
            aria-label={cs.isMuted ? t.widget.unmute : t.widget.mute}
            aria-pressed={cs.isMuted}
            className={`grid h-11 w-11 shrink-0 place-items-center rounded-full border focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring ${cs.isMuted ? 'border-foreground bg-foreground text-background' : 'border-border bg-secondary'}`}
          >
            {cs.isMuted ? <MicOff size={18} aria-hidden="true" /> : <Mic size={18} aria-hidden="true" />}
          </button>
          <button
            type="button"
            data-testid="widget-hangup"
            onClick={() => cs.hangup()}
            aria-label={t.widget.hangup}
            className="grid h-11 w-11 shrink-0 place-items-center rounded-full bg-destructive text-destructive-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2"
          >
            <PhoneOff size={18} aria-hidden="true" />
          </button>
        </div>
      </>
    );
  }

  return (
    <>
      {/* Click-away without blur — keep landing content visible */}
      {panelOpen && (
        <div
          className="fixed inset-0 z-[39] bg-transparent"
          onClick={closePanel}
          aria-hidden="true"
        />
      )}

      {offerTrial ? (
        // Setelah panggilan berhasil: satu ketukan ke trial. data-cta-section membedakannya di PostHog.
        <Link
          href={signup.href}
          data-testid="widget-trial"
          data-cta-section="post_call_pill"
          // marketing-scope: widget dirender di luar .marketing-scope; tanpa ini bg-primary = ink, bukan hijau CTA.
          className={`marketing-scope ${pillPosition} inline-flex max-w-[calc(100%_-_2rem)] items-center gap-2 bg-primary px-6 text-sm font-semibold text-primary-foreground transition-colors hover:bg-primary/90 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2`}
        >
          <span className="truncate">{signup.label}</span>
          <ArrowRight size={16} aria-hidden="true" className="shrink-0" />
        </Link>
      ) : (
        // A small launcher leaves the page readable, including on narrow screens. One tap starts the call.
        <button
          ref={pillRef}
          type="button"
          data-testid="widget-pill"
          aria-label={launcherLabel}
          onClick={handleStart}
          className={`${pillPosition} ${pillSurface} inline-flex max-w-[calc(100%_-_2rem)] items-center gap-2 py-1 pl-1 pr-5 text-sm font-medium transition-colors hover:bg-secondary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2`}
        >
          <VoiceOrb state={cs.state} levelsRef={cs.levelsRef} size={48} className="shrink-0" />
          <span className="truncate">{launcherLabel}</span>
        </button>
      )}

      {panelOpen && (
        <div
          id="voice-demo-panel"
          role="dialog"
          aria-label={launcherLabel}
          className="marketing-scope fixed inset-x-3 bottom-[calc(6rem+env(safe-area-inset-bottom))] z-40 flex max-h-[min(70dvh,560px)] flex-col gap-3 overflow-y-auto rounded-xl border border-border bg-card p-4 sm:inset-x-auto sm:left-1/2 sm:w-[340px] sm:-translate-x-1/2"
        >
          <div className="flex items-center justify-between gap-2">
            <span
              data-testid="widget-status"
              className="text-xs font-medium text-muted-foreground"
            >
              {humanState}
            </span>
            <button
              ref={closeRef}
              type="button"
              onClick={closePanel}
              aria-label={t.widget.close}
              className="-mr-1 grid h-11 w-11 place-items-center rounded-full text-muted-foreground hover:bg-secondary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
            >
              <X size={16} aria-hidden="true" />
            </button>
          </div>

          {cs.state === 'closed' ? (
            <PostCallCard onAgain={handleStart} />
          ) : (
            <button
              type="button"
              data-testid="widget-start"
              onClick={handleStart}
              className="flex h-12 items-center justify-center gap-2 rounded-lg bg-primary text-sm font-semibold text-primary-foreground hover:bg-primary/90 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 sm:h-11"
            >
              <Mic size={16} aria-hidden="true" /> {t.widget.start}
            </button>
          )}

          {errorText && (
            <div
              data-testid="widget-error"
              className="text-sm text-destructive"
              role="alert"
            >
              {errorText}
            </div>
          )}
        </div>
      )}
    </>
  );
}
