'use client';

import { useEffect, useRef } from 'react';
import { MicOff } from 'lucide-react';
import type { CallState } from '@/types/realtime';

/**
 * ChatGPT-style voice orb. All per-frame motion is driven by CSS custom
 * properties written straight to the DOM from one rAF loop — never through
 * React state, so the marketing page does not re-render at 60fps.
 *
 * `levelsRef` is the shared { user, agent } amplitude meter from
 * useCallSession (levelsRef), updated by the hook's own analyser tick.
 */
export type OrbLevels = { current: { user: number; agent: number } };

type VoiceOrbProps = {
  state: CallState;
  levelsRef: OrbLevels;
  muted?: boolean;
  /** Diameter in px. */
  size?: number;
  className?: string;
};

/** Agent level over this = "agen sedang berbicara" (ring + glow). */
const SPEAK_THRESHOLD = 0.06;
/** Keep the speaking look through short gaps between sentences. */
const SPEAK_HOLD_MS = 400;

export function VoiceOrb({ state, levelsRef, muted = false, size = 160, className = '' }: VoiceOrbProps) {
  const rootRef = useRef<HTMLDivElement>(null);
  const stateRef = useRef(state);
  stateRef.current = state;

  useEffect(() => {
    const el = rootRef.current;
    if (!el) return;
    let raf = 0;
    let lastSpeak = 0;
    let smoothAgent = 0;
    const tick = (now: number) => {
      const { user, agent } = levelsRef.current;
      // Perceptual boost: raw peak/128 under-drives a quiet voice.
      const boosted = Math.min(1, agent * 2.2);
      smoothAgent += (boosted - smoothAgent) * 0.35;
      if (boosted > SPEAK_THRESHOLD) lastSpeak = now;
      const speaking = now - lastSpeak < SPEAK_HOLD_MS;
      el.classList.toggle('vn-orb--speaking', speaking);
      el.style.setProperty('--agent-level', smoothAgent.toFixed(3));
      el.style.setProperty('--user-level', Math.min(1, user * 1.6).toFixed(3));
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [levelsRef]);

  return (
    <div
      ref={rootRef}
      data-state={state}
      data-muted={muted ? 'true' : undefined}
      style={{ '--orb-size': `${size}px` } as React.CSSProperties}
      className={`vn-orb relative grid place-items-center ${className}`}
      aria-hidden="true"
    >
      <span className="vn-orb-ring vn-orb-ring--2" />
      <span className="vn-orb-ring vn-orb-ring--1" />
      <span className="vn-orb-glow" />
      <div className="vn-orb-core">
        <span className="vn-orb-blob vn-orb-blob--1" />
        <span className="vn-orb-blob vn-orb-blob--2" />
        <span className="vn-orb-sheen" />
        <span className="vn-orb-listen" />
      </div>
      {muted && (
        <span className="absolute grid h-9 w-9 place-items-center rounded-full bg-foreground/70 text-white shadow">
          <MicOff size={16} />
        </span>
      )}
    </div>
  );
}
