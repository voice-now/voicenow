'use client';

import { useEffect, useRef, useState, type MutableRefObject } from 'react';
import type { RealtimeEvent } from '@/types/realtime';
import { useT } from '@/lib/i18n/use-t';
import { captionFrame, captionTurn, revealedText, type CaptionClock } from '@/lib/caption';

type VoiceTranscriptProps = {
  events: RealtimeEvent[];
  levelsRef?: MutableRefObject<{ user: number; agent: number }>;
  closed?: boolean;
  /** Widget mengambang: bubble 2 baris yang hilang sendiri saat agen diam. */
  bubble?: boolean;
  className?: string;
};

/** Bubble menghilang setelah teksnya berhenti berubah selama ini. */
const BUBBLE_HOLD_MS = 3000;

/** A single plain caption follows remote audio.
 * Word reveal is a bounded browser estimate, never provider word alignment. */
export function VoiceTranscript({ events, levelsRef, closed = false, bubble = false, className = '' }: VoiceTranscriptProps) {
  const { t, locale } = useT();
  const en = locale === 'en';
  const speech = events.filter((e) => e.type === 'stt' || e.type === 'agent');
  // Agent text arrives before its audio, so the caption is briefly empty while
  // the agent prepares or starts a turn; `held` (the previous utterance) fills
  // that gap instead of a "your turn" label that would be false at that moment.
  const { cur, held } = captionTurn(speech);
  const key = `${cur?.type}-${cur?.turn_id ?? cur?.ts ?? ''}`;
  const text = String(cur?.text || '');
  const timed = cur?.type === 'agent' && levelsRef !== undefined;
  const [shown, setShown] = useState({ key: '', text: '', history: {} as Record<string, string> });
  const current = useRef({ text, status: String(cur?.playout_status || '') });
  // Transkrip final (partial=false) adalah teks otoritatif; jangan menunggu
  // playout_status yang tidak dikirim provider non-ElevenLabs.
  const status = closed ? 'interrupted' : (cur?.partial === false ? 'complete' : String(cur?.playout_status || ''));
  useEffect(() => { current.current = { text, status }; }, [text, status]);

  useEffect(() => {
    if (!timed) return;
    let state: CaptionClock = { chars: 0, at: performance.now(), loudAt: -Infinity, heard: false, stopped: false };
    let raf = 0;
    const tick = (now: number) => {
      state = captionFrame(state, { ...current.current, now, audible: (levelsRef?.current.agent || 0) > 0.02 });
      const next = revealedText(current.current.text, state.chars);
      setShown((s) => s.key === key && s.text === next ? s : { key, text: next, history: { ...s.history, [key]: next } });
      if (!state.stopped) raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [key, timed, levelsRef]);

  const visible = timed ? (shown.key === key ? shown.text : shown.history[key] || '') : text;

  // Bubble: teks yang sudah diam BUBBLE_HOLD_MS ditandai basi lalu disembunyikan.
  const shownId = `${key}|${visible}`;
  const [stale, setStale] = useState('');
  useEffect(() => {
    if (!bubble || !visible) return;
    const id = setTimeout(() => setStale(shownId), BUBBLE_HOLD_MS);
    return () => clearTimeout(id);
  }, [bubble, visible, shownId]);

  if (bubble) {
    const show = visible !== '' && stale !== shownId;
    return (
      <div role="log" aria-live="polite" aria-label={en ? 'Live caption' : 'Caption langsung'} data-testid="widget-caption" className={`flex justify-center ${className}`}>
        <div className={`max-w-full rounded-2xl border border-border bg-card px-3.5 py-2.5 shadow-md transition-opacity duration-300 motion-reduce:transition-none ${show ? 'opacity-100' : 'opacity-0'}`}>
          <div className="flex max-h-10 flex-col justify-end overflow-hidden">
            <p className="break-words text-sm font-medium leading-5">{visible}</p>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className={`px-3 ${className}`}>
      <div role="log" aria-live="polite" aria-label={en ? 'Live caption' : 'Caption langsung'}>
        <div className="mt-1 flex min-h-[3rem] max-h-24 flex-col justify-end overflow-hidden">
          <p className="break-words text-center text-sm font-medium leading-relaxed">{visible || (closed ? t.widget.ended : held)}</p>
        </div>
      </div>

    </div>
  );
}
