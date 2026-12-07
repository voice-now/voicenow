'use client';

import { useEffect, useRef, useState } from 'react';
import { Building2, Briefcase, Pause, Play, Store, Stethoscope, Truck, Utensils } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { useT } from '@/lib/i18n/use-t';
import { track } from '@/lib/analytics';
import { activeTurnIndex, type Conversation } from '@/lib/marketing/conversations';
import { SampleOrb } from './sample-orb';

export const INDUSTRY_CHIP = 'inline-flex min-h-11 items-center gap-2 rounded-lg border px-4 py-2 text-sm font-medium transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary';

export const INDUSTRY_ICONS = {
  hospitality: Building2,
  restoran: Utensils,
  klinik: Stethoscope,
  retail: Store,
  properti: Briefcase,
  logistik: Truck,
};
export type AgentSlug = keyof typeof INDUSTRY_ICONS;

function time(seconds: number) {
  const whole = Math.round(seconds);
  return `${Math.floor(whole / 60)}:${String(whole % 60).padStart(2, '0')}`;
}

function clean(text: string) {
  return text.replace(/\(breath\)|<#\d+(?:\.\d+)?#>/gi, '').replace(/\s{2,}/g, ' ').trim();
}

export function SampleStatus({ status, retry }: { status: 'loading' | 'failed' | 'ready'; retry: () => void }) {
  const { t, locale } = useT();
  const copy = t.showcase;
  return (
    <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-sm text-muted-foreground">
      <p role="status">{status === 'loading' ? copy.loading : status === 'failed' ? copy.fetchError : copy.missing[locale]}</p>
      {status === 'failed' && <Button type="button" size="sm" variant="link" className="min-h-11 px-2" onClick={retry}>{copy.retry}</Button>}
    </div>
  );
}

export function AgentShowcase({ call }: { call: Conversation }) {
  const { t } = useT();
  const copy = t.showcase;
  const audio = useRef<HTMLAudioElement>(null);
  const tracked = useRef(false);
  const [playing, setPlaying] = useState(false);
  const [failed, setFailed] = useState(false);
  const [duration, setDuration] = useState(call.durationSec);
  const [position, setPosition] = useState(0);
  const [revision, setRevision] = useState(0);
  const industry = t.industries.items.find(item => item.slug === call.useCase)?.title;
  const language = copy.language[call.locale];
  const currentTurn = call.turns[Math.max(0, activeTurnIndex(call.turns, position))];

  useEffect(() => {
    const element = audio.current;
    return () => { element?.pause(); };
  }, [call.audioSrc, revision]);

  async function toggle() {
    const element = audio.current;
    if (!element) return;
    if (!element.paused) {
      element.pause();
      return;
    }
    try {
      await element.play();
      if (!tracked.current) {
        tracked.current = true;
        track('sample_call_played', { use_case: call.useCase });
      }
    } catch (error) {
      if (!(error instanceof DOMException) || error.name !== 'AbortError') setFailed(true);
    }
  }

  function retry() {
    setPosition(0);
    setPlaying(false);
    setFailed(false);
    setRevision(value => value + 1);
  }

  return (
    <div className="rounded-xl border border-border bg-card p-4 text-left sm:p-5" data-testid="industry-sample">
      <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-3">
        <div>
          <p className="font-semibold text-foreground">{industry ?? call.title}</p>
          <p className="mt-0.5 text-sm text-muted-foreground">
            {copy.testCall} · {language}{duration > 0 && <> · {time(duration)}</>}
          </p>
        </div>
        {failed ? (
          <Button type="button" variant="outline" className="min-h-11 rounded-lg" onClick={retry}>{copy.retry}</Button>
        ) : null}
      </div>
      {!failed && (
        <button
          type="button"
          onClick={() => void toggle()}
          className="group mx-auto mt-1 flex flex-col items-center gap-1 rounded-xl px-3 py-1 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary"
        >
          <SampleOrb audio={audio} playing={playing} paused={!playing && position > 0} />
          <span className="inline-flex min-h-11 items-center gap-2 rounded-lg border border-border bg-background px-4 text-sm font-medium group-hover:bg-secondary">
            {playing ? <Pause size={16} aria-hidden="true" /> : <Play size={16} aria-hidden="true" />}
            {playing ? copy.pauseLabel : copy.playLabel}
          </span>
        </button>
      )}
      {failed && <p role="status" className="mt-2 text-sm text-muted-foreground">{copy.audioError}</p>}
      {(playing || position > 0) && duration > 0 && !failed && (
        <div
          role="progressbar"
          aria-label={copy.position}
          aria-valuemin={0}
          aria-valuemax={Math.round(duration)}
          aria-valuenow={Math.round(position)}
          className="mt-3 h-1 w-full overflow-hidden rounded-full bg-secondary"
        >
          <div
            className="h-full w-full origin-left rounded-full bg-primary transition-transform duration-150 motion-reduce:transition-none"
            style={{ transform: `scaleX(${Math.min(1, Math.max(0, position / duration))})` }}
          />
        </div>
      )}
      {currentTurn && (
        <div data-testid="sample-caption" lang={call.locale} className="mt-3 min-w-0 rounded-lg bg-secondary px-3 py-3">
          <p className={currentTurn.role === 'agent' ? 'text-xs font-semibold text-primary' : 'text-xs font-semibold text-foreground'}>
            {currentTurn.role === 'agent' ? t.conversations.agent : t.conversations.caller}
          </p>
          <p data-testid="sample-caption-text" className="mt-1 break-words text-sm leading-relaxed text-foreground">{clean(currentTurn.text)}</p>
        </div>
      )}
      <audio
        key={revision}
        ref={audio}
        src={call.audioSrc}
        crossOrigin="anonymous"
        preload="metadata"
        onLoadedMetadata={event => {
          if (Number.isFinite(event.currentTarget.duration)) setDuration(event.currentTarget.duration);
        }}
        onTimeUpdate={event => setPosition(event.currentTarget.currentTime)}
        onSeeked={event => setPosition(event.currentTarget.currentTime)}
        onPlay={() => setPlaying(true)}
        onPause={event => { setPlaying(false); setPosition(event.currentTarget.currentTime); }}
        onEnded={() => setPlaying(false)}
        onError={() => { setPlaying(false); setFailed(true); }}
      />
    </div>
  );
}
