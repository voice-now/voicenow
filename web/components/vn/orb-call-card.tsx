'use client';

import { useMemo, type ReactNode } from 'react';
import { Mic, MicOff, PhoneOff } from 'lucide-react';
import { useCallSession } from '@/hooks/use-call-session';
import { VoiceOrb } from '@/components/marketing/voice-orb';
import { VoiceTranscript } from '@/components/marketing/voice-transcript';
import { useT } from '@/lib/i18n/use-t';
import { useFmt } from '@/lib/i18n/use-fmt';
import { cn } from '@/lib/utils';

export type OrbCallCardProps = {
  /** Parameter startCall: { tenant: true } untuk panggilan tenant nyata, atau
   *  { preview: { persona_id } } untuk pratinjau persona (jalur onboarding). */
  startParams: {
    tenant?: boolean;
    preview?: { persona_id?: string | null; voice_id?: string | null; personality?: string | null };
  };
  /** Baris bantu saat idle (mis. sisa kesempatan uji) — di bawah orb. */
  idleHint?: string;
  startLabel?: string;
  hangupLabel?: string;
  onStart?: () => void;
  onHangup?: () => void;
  /** Slot bebas di bawah kartu (mis. tombol "uji panggilan penuh"). */
  footer?: ReactNode;
  className?: string;
  testId?: string;
};

/**
 * Kartu uji panggilan live ber-orb untuk rail kanan (dashboard & konfigurasi
 * agen) — pola yang sama dengan hero landing dan langkah 4 onboarding: orb =
 * tombol mulai, caption live di bawahnya (ORB-4). Menggantikan CallPreviewPanel
 * mock statis: panggilan benar-benar berjalan via useCallSession (WebRTC).
 */
export function OrbCallCard({ startParams, idleHint, startLabel, hangupLabel, onStart, onHangup, footer, className, testId }: OrbCallCardProps) {
  const { t } = useT();
  const fmt = useFmt();
  const cs = useCallSession();

  const transcriptMini = useMemo(
    () => cs.events.filter((e) => e.type === 'stt' || e.type === 'agent').slice(-6),
    [cs.events]
  );
  const startable = cs.state === 'idle' || cs.state === 'closed';
  const inCall = cs.state === 'connecting' || cs.state === 'connected';
  const hasConversation = transcriptMini.length > 0;
  const orbSize = hasConversation ? 112 : 160;
  const statusLabel =
    cs.state === 'connecting' ? t.widget.connecting
    : cs.state === 'connected' ? t.widget.connected
    : cs.state === 'closed' ? t.widget.ended
    : '';

  // Pesan hook berbahasa Inggris mentah — tampilkan lewat kode errornya.
  const callErr = t.common.browserPreview[cs.errorCode as keyof typeof t.common.browserPreview] || (
    cs.errorCode === 'insecure' ? t.common.callError.insecure
    : cs.errorCode === 'mic_denied' ? t.common.callError.micDenied
    : cs.errorCode === 'mic_missing' ? t.common.callError.micMissing
    // DEMO-V2: panggilan uji butuh endpoint signed URL yang belum tersedia.
    : cs.errorCode === 'demo_unconfigured' ? t.d24.demo.unconfiguredBody
    : cs.errorCode === 'call_unavailable' ? t.d24.demo.signedUrlFailed
    : cs.errorCode ? t.common.callError.other
    : '');

  return (
    <div data-testid={testId} className={cn('flex flex-col items-center gap-3', className)}>
      {!startable && statusLabel && (
        <span
          className={`rounded-full px-3 py-1 text-xs font-medium ${
            cs.state === 'connected' ? 'bg-brand text-white' : 'animate-pulse bg-warning-solid text-white'
          }`}
        >
          {statusLabel}
        </span>
      )}
      {startable ? (
        <button
          type="button"
          data-testid={testId ? `${testId}-start` : undefined}
          onClick={() => { onStart?.(); void cs.startCall(startParams); }}
          aria-label={cs.state === 'closed' ? t.widget.tapToTalkAgain : startLabel ?? t.widget.tapToTalk}
          className="cursor-pointer rounded-full outline-none transition-transform duration-300 hover:scale-[1.04] focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2"
        >
          <VoiceOrb state={cs.state} levelsRef={cs.levelsRef} muted={cs.isMuted} size={orbSize} />
        </button>
      ) : (
        <VoiceOrb state={cs.state} levelsRef={cs.levelsRef} muted={cs.isMuted} size={orbSize} />
      )}
      {inCall && (
        <span className="font-mono text-xl tabular-nums font-semibold tracking-tight" data-testid={testId ? `${testId}-timer` : undefined}>
          {fmt.clock(cs.elapsedMs / 1000)}
        </span>
      )}
      {startable && (
        <p className="text-center text-xs font-medium text-muted-foreground">
          {cs.state === 'closed' ? t.widget.tapToTalkAgain : idleHint ?? t.widget.tapToTalk}
        </p>
      )}
      {inCall && (
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={cs.toggleMute}
            aria-label={cs.isMuted ? t.widget.unmute : t.widget.mute}
            className={`grid size-10 place-items-center rounded-full border transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring ${
              cs.isMuted ? 'border-destructive bg-destructive text-destructive-foreground' : 'border-border bg-secondary'
            }`}
          >
            {cs.isMuted ? <MicOff size={16} aria-hidden="true" /> : <Mic size={16} aria-hidden="true" />}
          </button>
          <button
            type="button"
            onClick={() => { cs.hangup(); onHangup?.(); }}
            className="flex h-10 items-center justify-center gap-2 rounded-full bg-destructive px-5 text-sm font-semibold text-destructive-foreground transition-colors hover:bg-destructive/90 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
          >
            <PhoneOff size={16} aria-hidden="true" /> {hangupLabel ?? t.widget.hangup}
          </button>
        </div>
      )}
      {callErr && <p className="text-center text-xs text-destructive" role="alert">{callErr}</p>}

      <VoiceTranscript
        events={transcriptMini}
        levelsRef={cs.levelsRef}
        className="w-full rounded-xl border bg-muted/30 py-3"
      />

      {/* Audio agen harus tetap ter-mount selama panggilan (pola provider marketing). */}
      <audio ref={cs.audioElRef} autoPlay playsInline className="hidden" />
      <canvas ref={cs.canvasRef} className="hidden" />

      {footer}
    </div>
  );
}
