'use client';
import { useEffect, useMemo, useState } from 'react';
import { Mic, MicOff, PhoneOff } from 'lucide-react';
import { getSupabase } from '@/lib/supabase';
import { useCallSession } from '@/hooks/use-call-session';
import { useCallCtx } from '@/components/marketing/call-session-provider';
import { VoiceOrb } from '@/components/marketing/voice-orb';
import { VoiceTranscript } from '@/components/marketing/voice-transcript';
import WizardNav from '@/components/onboarding/wizard-nav';
import { useT } from '@/lib/i18n/use-t';
import { usePersonas } from '@/lib/queries';
import { personaAccent, personaDisplay } from '@/lib/persona-cards';
import { PersonaAvatar } from '@/components/admin/PersonaAvatar';

function formatElapsed(ms: number) {
  const s = Math.floor(ms / 1000);
  const mm = String(Math.floor(s / 60)).padStart(2, '0');
  const ss = String(s % 60).padStart(2, '0');
  return `${mm}:${ss}`;
}

// Langkah 4: Uji panggilan — murni panggilan, TANPA pemilih persona (dipisah ke
// langkah 3, laporan uji user 20 Sep #2). Orb = tombol panggil, pola hero
// (#3): idle orb besar 208px bisa diklik, in-call menyusut 112px + timer +
// mute/akhiri. Persona terpilih di langkah 3 dibawa sebagai preview.persona_id.
export default function StepTrialCall({ tenant, onNext, onBack, optionalSetup = false }: { tenant?: any; onNext?: () => void; onBack?: () => void; optionalSetup?: boolean }) {
  const { t } = useT();
  const tt = t.onboarding.trial;
  const cs = useCallSession();
  // DEMO-V2: panggilan demo situs (provider root) bisa masih hidup dari pendaftaran —
  // tutup dulu supaya mikrofon tidak dipakai dua panggilan sekaligus.
  const demoCall = useCallCtx();
  const [saving, setSaving] = useState(false);
  const [err, setErr] = useState('');

  const previewCalls = Number(tenant?.agent_config?.preview_calls ?? 0);
  const remaining = Math.max(0, 3 - previewCalls);
  const isTimeout = useMemo(() => cs.events.some((e: any) => e.type === 'preview_timeout'), [cs.events]);
  const transcriptMini = useMemo(() => cs.events.filter((e: any) => e.type === 'stt' || e.type === 'agent').slice(-8), [cs.events]);

  const { data: personasResp } = usePersonas();
  const personaId = String(tenant?.agent_config?.persona_id || '');
  const persona = useMemo(
    () => (personasResp?.personas ?? []).find((p) => p.id === personaId),
    [personasResp, personaId],
  );
  const tryChips = [tt.tryHours, tt.tryServices, tt.tryBooking].filter(Boolean);

  useEffect(() => {
    // 429 masih dideteksi dari pesan mentah hook (bukan teks UI).
    if (cs.error && cs.error.includes('429')) setErr(tt.limitReachedErr);
  }, [cs.error, tt.limitReachedErr]);

  // Pesan hook berbahasa Inggris mentah — tampilkan lewat kode errornya.
  const callErr = t.common.browserPreview[cs.errorCode as keyof typeof t.common.browserPreview] || (
    cs.errorCode === 'insecure' ? t.common.callError.insecure
    : cs.errorCode === 'mic_denied' ? t.common.callError.micDenied
    : cs.errorCode === 'mic_missing' ? t.common.callError.micMissing
    : cs.errorCode ? t.common.callError.other
    : '');

  async function handleStart() {
    setErr('');
    const preview: Record<string, string> = {};
    const personaId = String(tenant?.agent_config?.persona_id || '');
    if (personaId) {
      preview.persona_id = personaId;
    } else if (persona) {
      preview.persona_id = persona.id;
    } else {
      setErr(tt.noPersona);
      return;
    }
    if (demoCall.state === 'connected' || demoCall.state === 'connecting') demoCall.hangup();
    await cs.startCall({ preview } as any);
  }

  async function handleNext() {
    if (saving) return;
    setSaving(true);
    setErr('');
    try {
      if (!tenant?.id) { onNext?.(); return; }
      const supabase = getSupabase();
      const { data: fresh, error: fetchErr } = await supabase.from('tenants').select('*').eq('id', tenant.id).single();
      if (fetchErr) throw fetchErr;
      if (!fresh) throw new Error(t.onboarding.nav.tenantNotFound);
      const merged = { ...(fresh.agent_config || {}), onboarding_step: 5 };
      const { error: updErr } = await supabase.from('tenants').update({ agent_config: merged, updated_at: new Date().toISOString() }).eq('id', tenant.id);
      if (updErr) throw updErr;
      onNext?.();
    } catch (e: any) {
      setErr(optionalSetup ? t.onboarding.start.error : e.message || String(e));
    } finally {
      setSaving(false);
    }
  }

  const startable = cs.state === 'idle' || cs.state === 'closed';
  const inCall = cs.state === 'connecting' || cs.state === 'connected';
  const hasConversation = transcriptMini.length > 0;
  const orbSize = hasConversation ? 112 : optionalSetup ? 128 : 208;
  const statusLabel =
    isTimeout ? tt.stateTimeout
    : cs.state === 'connecting' ? tt.stateConnecting
    : cs.state === 'connected' ? tt.stateConnected
    : cs.state === 'closed' ? tt.stateEnded
    : '';

  return (
    <div data-testid="wizard-step-trial-call" className="flex flex-col flex-1 min-h-0">
      <div className="flex-1 flex flex-col min-h-0 px-6 pb-4 pt-1 space-y-4 sm:px-8">
        <div className="space-y-3">
          {persona ? (
            <div data-testid="trial-persona" className="flex items-center gap-3 rounded-xl border bg-card p-3">
              <PersonaAvatar avatarKey={persona.avatar_key} avatarPath={persona.avatar_path} name={personaDisplay(persona).short} size={48} allowLegacyPhoto />
              <div className="min-w-0">
                <p className="truncate text-sm font-semibold">{personaDisplay(persona).short}</p>
                <p className="truncate text-xs text-muted-foreground">
                  {personaDisplay(persona).role} · {personaAccent(persona, t.onboarding.persona.accentId, t.onboarding.persona.accentEn)}
                </p>
              </div>
            </div>
          ) : (
            <p data-testid="trial-no-persona" className="rounded-md border px-3 py-2 text-xs text-muted-foreground">
              {tt.noPersona}
            </p>
          )}
          <p className="text-xs text-muted-foreground">{tt.remaining.replace('{remaining}', String(remaining))}</p>
          {tryChips.length > 0 && (
            <div className="flex flex-wrap gap-2" role="group" aria-label={tt.tryLabel}>
              {tryChips.map((c) => (
                <span key={c} data-testid="trial-chip" className="rounded-full border border-border bg-secondary/50 px-3 py-1.5 text-xs">
                  {c}
                </span>
              ))}
            </div>
          )}

          {isTimeout && (
            <div data-testid="preview-timeout-banner" className="rounded-md border border-warning/40 bg-warning-soft px-3 py-2 text-sm text-warning">
              {tt.stateTimeout}
            </div>
          )}

          {/* Orb = tombol panggil (pola hero) — status & timer hanya saat panggilan. */}
          <div className="flex flex-col items-center gap-3 pt-2 pb-1">
            {!startable && statusLabel && (
              <span
                className={`rounded-full px-3 py-1 text-xs font-medium ${
                  cs.state === 'connected' ? 'bg-primary text-primary-foreground' : 'animate-pulse bg-warning text-white'
                }`}
              >
                {statusLabel}
              </span>
            )}
            {startable ? (
              <button
                type="button"
                data-testid="preview-start"
                onClick={handleStart}
                disabled={remaining <= 0}
                aria-label={cs.state === 'closed' ? tt.tapToTalkAgain : tt.tapToTalk}
                className="cursor-pointer rounded-full outline-none transition-transform duration-300 hover:scale-[1.04] focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 disabled:cursor-not-allowed disabled:opacity-60"
              >
                <VoiceOrb state={cs.state} levelsRef={cs.levelsRef} muted={cs.isMuted} size={orbSize} />
              </button>
            ) : (
              <VoiceOrb state={cs.state} levelsRef={cs.levelsRef} muted={cs.isMuted} size={orbSize} />
            )}
            {inCall && (
              <span className="font-mono text-2xl tabular-nums font-semibold tracking-tight" data-testid="preview-timer">
                {formatElapsed(cs.elapsedMs)}
              </span>
            )}
            {startable && (
              <p className="text-xs font-medium text-muted-foreground">
                {remaining <= 0 ? tt.limitReached : cs.state === 'closed' ? tt.tapToTalkAgain : tt.tapToTalk}
              </p>
            )}
            {inCall && (
              <div className="flex items-center gap-2 pt-1">
                <button
                  type="button"
                  onClick={cs.toggleMute}
                  aria-label={cs.isMuted ? tt.unmute : tt.mute}
                  className={`grid h-11 w-11 place-items-center rounded-full border transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring ${
                    cs.isMuted ? 'border-destructive bg-destructive text-destructive-foreground' : 'border-border bg-secondary'
                  }`}
                >
                  {cs.isMuted ? <MicOff size={16} aria-hidden="true" /> : <Mic size={16} aria-hidden="true" />}
                </button>
                <button
                  type="button"
                  data-testid="preview-hangup"
                  onClick={() => cs.hangup()}
                  className="flex h-11 items-center justify-center gap-2 rounded-full bg-destructive px-6 text-sm font-semibold text-destructive-foreground transition-colors hover:bg-destructive/90 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                >
                  <PhoneOff size={16} aria-hidden="true" /> {tt.hangup}
                </button>
              </div>
            )}
            {!inCall && <span className="text-xs text-muted-foreground">{tt.maxDuration}</span>}
          </div>
        </div>

        <canvas ref={cs.canvasRef} className="hidden" />

        {/* Caption live — gaya sama dengan landing page (VoiceTranscript). */}
        <div data-testid="preview-transcript" className="flex flex-col">
          <VoiceTranscript
            events={transcriptMini}
            levelsRef={cs.levelsRef}
            className="rounded-xl border bg-card py-4"
          />
        </div>

        <audio ref={cs.audioElRef} autoPlay playsInline className="hidden" />

        {callErr && <p role="alert" className="text-sm text-destructive">{callErr}</p>}
        {err && <p role="alert" className="text-sm text-destructive">{err}</p>}
      </div>

      <WizardNav onBack={onBack} nextLabel={optionalSetup && cs.state === 'idle' ? t.onboarding.start.previewSkip : t.common.actions.next} onNext={handleNext} loading={saving} loadingLabel={t.common.actions.saving} nextDisabled={saving} nextTestId="trial-next" />
    </div>
  );
}
