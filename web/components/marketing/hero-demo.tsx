'use client';

import { Mic, MicOff, PhoneOff } from 'lucide-react';
import { useCallCtx } from '@/components/marketing/call-session-provider';
import { useT } from '@/lib/i18n/use-t';
import { VoiceOrb } from './voice-orb';
import { VoiceTranscript } from './voice-transcript';

function fmtElapsed(ms: number) {
  const s = Math.floor(ms / 1000);
  return `${String(Math.floor(s / 60)).padStart(2, '0')}:${String(s % 60).padStart(2, '0')}`;
}

/**
 * Cardless hero demo: the orb floats directly on the hero background and IS
 * the start-call control. Each state shows only what is relevant — idle is
 * orb + one human caption; in-call adds transcript and contextual controls.
 * Everything below the orb sits in a reserved min-height zone so the hero
 * never jumps when text appears or swaps.
 */
export function HeroDemo() {
  const { t, locale } = useT();
  const cs = useCallCtx();
  const displayEvents = cs.events.filter((e) => e.type === 'stt' || e.type === 'agent');

  const startable = cs.state === 'idle' || cs.state === 'closed';
  const hasConversation = displayEvents.length > 0;
  // The orb dominates while there is nothing to read, and steps aside once
  // transcript text becomes the focus.
  const orbSize = hasConversation ? 112 : 208;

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

  const statusLabel = (() => {
    if (cs.state === 'connected') return t.widget.connected;
    if (cs.state === 'connecting') return t.widget.connecting;
    if (cs.state === 'closed') return t.widget.ended;
    return t.widget.idle;
  })();

  // Gate still loading, or demo switched off server-side.
  if (cs.demoEnabled === false) {
    return (
      <p className="mx-auto max-w-[36ch] text-center text-sm leading-relaxed text-muted-foreground">
        {t.hero.demoOffline}
      </p>
    );
  }

  const orb = (
    <VoiceOrb state={cs.state} levelsRef={cs.levelsRef} muted={cs.isMuted} size={orbSize} />
  );

  return (
    <div className="flex flex-col items-center">
      {/* System status only while a call is in flight — idle speaks human. */}
      {!startable && (
        <span
          data-testid="hero-demo-status"
          className="text-xs font-medium text-muted-foreground"
        >
          {statusLabel}
        </span>
      )}

      {startable ? (
        <button
          type="button"
          data-testid="hero-demo-start"
          disabled={cs.demoEnabled === null}
          onClick={() => cs.startCall({ demo: true, locale, context: 'hero', surface: 'hero' })}
          aria-label={cs.state === 'closed' ? t.widget.tapToTalkAgain : t.widget.tapToTalk}
          className="mt-2 cursor-pointer rounded-full outline-none transition-transform duration-300 hover:scale-[1.04] motion-reduce:transition-none motion-reduce:hover:scale-100 focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 disabled:cursor-not-allowed"
        >
          {orb}
        </button>
      ) : (
        <div className="mt-2">{orb}</div>
      )}

      {/* Reserved zone below the orb — transcript, controls, caption. Tingginya mengikuti
          viewport (HERO-FIT) agar hero idle tidak menyisakan ruang kosong besar di desktop. */}
      <div className="mt-2 flex min-h-[clamp(5.5rem,11svh,9.5rem)] w-full max-w-[360px] flex-col items-center">
        {cs.state === 'connected' && (
          <p className="text-center font-mono text-xs tabular-nums text-muted-foreground">
            {fmtElapsed(cs.elapsedMs)}
          </p>
        )}

        {hasConversation && <VoiceTranscript events={displayEvents} levelsRef={cs.levelsRef} closed={cs.state === 'closed'} className="w-full" />}

        {!startable && (
          <div className="mt-4 flex items-center gap-2">
            <button
              type="button"
              onClick={cs.toggleMute}
              aria-label={cs.isMuted ? t.widget.unmute : t.widget.mute}
              className={`grid h-11 w-11 place-items-center rounded-full border transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring ${
                cs.isMuted
                  ? 'border-destructive bg-destructive text-destructive-foreground'
                  : 'border-border bg-secondary'
              }`}
            >
              {cs.isMuted ? <MicOff size={16} aria-hidden="true" /> : <Mic size={16} aria-hidden="true" />}
            </button>
            <button
              type="button"
              data-testid="hero-demo-hangup"
              onClick={cs.hangup}
              className="flex h-11 flex-1 items-center justify-center gap-2 rounded-full bg-destructive px-6 text-sm font-semibold text-destructive-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2"
            >
              <PhoneOff size={16} aria-hidden="true" /> {t.widget.hangup}
            </button>
          </div>
        )}

        {errorText && (
          <p role="alert" className="mt-3 text-center text-xs font-medium text-destructive">
            {errorText}
          </p>
        )}

        {startable && (
          <p className="mt-2 text-center text-xs font-medium text-muted-foreground">
            {cs.state === 'closed' ? t.widget.tapToTalkAgain : t.widget.tapToTalk}
          </p>
        )}
      </div>
    </div>
  );
}
