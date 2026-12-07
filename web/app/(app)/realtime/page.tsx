'use client';

import { useCallback, useEffect, useMemo } from 'react';
import { Button } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import { VoiceOrb } from '@/components/marketing/voice-orb';
import { VoiceTranscript } from '@/components/marketing/voice-transcript';
import { TranscriptTimeline } from '@/components/realtime/transcript-timeline';
import { useCallSession } from '@/hooks/use-call-session';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { ClipboardCheck, PhoneOff, Mic, MicOff, ShieldCheck } from 'lucide-react';
import type { RealtimeEvent } from '@/types/realtime';
import { useAgentMe, usePersonaIdentity, usePersonas } from '@/lib/queries';
import { PersonaAvatar } from '@/components/admin/PersonaAvatar';
import { useT } from '@/lib/i18n/use-t';
import { useFmt } from '@/lib/i18n/use-fmt';
import Link from 'next/link';

// T-FIX-04: coalesce partial agent events + dedup by turn_id/seq (not ts)
function coalesce(list: RealtimeEvent[]): RealtimeEvent[] {
  const byKey = new Map<string, RealtimeEvent>();
  for (const e of list) {
    const key = `${e.call_id || ''}-${e.turn_id || e.ts || ''}-${e.type}-${e.name || ''}`;
    const existing = byKey.get(key);
    if (!existing) {
      byKey.set(key, e);
    } else {
      const existingSeq = (existing.seq as number) || 0;
      const newSeq = (e.seq as number) || 0;
      const shouldReplace = (existing as any).partial && !(e as any).partial
        || newSeq >= existingSeq
        || (e.ts || '') > (existing.ts || '');
      if (shouldReplace) byKey.set(key, e);
    }
  }
  return Array.from(byKey.values());
}

export default function RealtimePage() {
  const { t } = useT();
  const fmt = useFmt();
  const rt = t.ops.realtime;
  const call = useCallSession();
  const startTenantCall = useCallback(() => call.startCall({ tenant: true }), [call.startCall]);
  const { data: agentMe } = useAgentMe();
  const { data: personasResp } = usePersonas();
  const testPersonaId = String((agentMe?.published as { persona_id?: unknown } | null)?.persona_id || '');
  const catalogPersona = testPersonaId
    ? (personasResp?.personas ?? []).find((p) => p.id === testPersonaId || p.slug === testPersonaId) ?? null
    : null;
  // FUP-05: persona published nonaktif tetap punya identitas — resolve via
  // endpoint identity saat katalog aktif tidak menemukannya.
  const identityQuery = usePersonaIdentity(testPersonaId || null, Boolean(agentMe?.published) && !catalogPersona);
  const identityPersona = identityQuery.data ?? null;
  const testPersona = catalogPersona ?? (identityPersona
    ? { id: identityPersona.id, slug: identityPersona.slug ?? '', name: identityPersona.name, avatar_key: identityPersona.avatar_key ?? null, avatar_path: identityPersona.avatar_path ?? null }
    : null);

  // LF-035: mode Teknisi (pipeline, metrik per turn, filter event, semua
  // panggilan via SSE) dihapus dari tampilan pelanggan — hanya sesi uji ini.
  const timelineEvents = useMemo(
    () => coalesce(call.events).sort((a, b) => (a.ts || '').localeCompare(b.ts || '')),
    [call.events],
  );

  // Keyboard shortcut: Space to mute when connected
  useEffect(() => {
    const h = (e: KeyboardEvent) => {
      if (e.code === 'Space' && call.state === 'connected' && (e.target as HTMLElement)?.tagName !== 'INPUT') {
        e.preventDefault();
        call.toggleMute();
      }
    };
    window.addEventListener('keydown', h);
    return () => window.removeEventListener('keydown', h);
  }, [call]);

  // Status strip helpers — satu indikator, label ikut locale
  const connLabel = (() => {
    if (call.state === 'connected') return { label: rt.conn.connected, color: 'bg-brand', text: 'text-brand-strong' };
    if (call.state === 'connecting') return { label: rt.conn.connecting, color: 'bg-warning-solid', text: 'text-warning' };
    if (call.state === 'closed') return { label: rt.conn.lost, color: 'bg-destructive', text: 'text-destructive' };
    return { label: rt.conn.ready, color: 'bg-muted-foreground/50', text: 'text-muted-foreground' };
  })();

  const sec = t.common.units.sec;
  const avgDisplay = call.avgMetric != null ? `${call.avgMetric.toFixed(1)} ${sec}` : '—';

  // Hook memberi `error` dalam bahasa Inggris mentah — pakai errorCode-nya, seperti widget marketing.
  const callErrorMsg = t.common.browserPreview[call.errorCode as keyof typeof t.common.browserPreview] || (
    call.errorCode === 'insecure' ? t.common.callError.insecure
    : call.errorCode === 'mic_denied' ? t.common.callError.micDenied
    : call.errorCode === 'mic_missing' ? t.common.callError.micMissing
    : t.common.callError.other);

  // ── LEFT PANEL: orb test call (ORB-3 — pola hero/onboarding: orb = tombol
  // panggil, caption live di bawahnya, mic select hanya saat idle) ──
  const transcriptMini = useMemo(
    () => call.events.filter((e) => e.type === 'stt' || e.type === 'agent').slice(-8),
    [call.events]
  );
  const startable = call.state === 'idle' || call.state === 'closed';
  const inCall = call.state === 'connecting' || call.state === 'connected';
  const hasConversation = transcriptMini.length > 0;
  const orbSize = hasConversation ? 112 : 208;
  const orbStatusLabel =
    call.state === 'connecting' ? t.widget.connecting
    : call.state === 'connected' ? t.widget.connected
    : call.state === 'closed' ? t.widget.ended
    : '';

  const leftPanel = (
    <div className="bg-card border border-border rounded-xl shadow-none p-5 xl:p-6 flex flex-col gap-4 h-fit" data-testid="test-call-panel">
      <div>
        <h2 className="text-[17px] font-semibold text-foreground">{rt.testCall.title}</h2>
        <p className="text-[12px] text-muted-foreground mt-1 leading-relaxed">{rt.testCall.desc}</p>
      </div>
      {testPersona ? (
        <div data-testid="realtime-persona" className="flex items-center gap-2.5">
          <PersonaAvatar avatarKey={testPersona.avatar_key} avatarPath={testPersona.avatar_path} name={testPersona.name} size={40} allowLegacyPhoto />
          <span className="min-w-0">
            <span className="block truncate text-sm font-semibold leading-tight">{testPersona.name.split('—')[0]?.trim() || testPersona.name}</span>
          </span>
        </div>
      ) : null}

      {startable && (
        <div>
          <Select value={call.selectedMic} onValueChange={call.setSelectedMic as any}>
            <SelectTrigger className="h-11 bg-card text-[13px]">
              <SelectValue placeholder={rt.testCall.micPlaceholder} />
            </SelectTrigger>
            <SelectContent>
              {call.devices.map((d) => (
                <SelectItem key={d.deviceId} value={d.deviceId}>{d.label}</SelectItem>
              ))}
              {call.devices.length === 0 && <SelectItem value="">{rt.testCall.micDefault}</SelectItem>}
            </SelectContent>
          </Select>
          {call.devices.length > 0 ? (
            <div className="text-[11px] text-brand-strong mt-1.5 flex items-center gap-1"><span className="w-1.5 h-1.5 rounded-full bg-brand" /> {rt.testCall.micDetected}</div>
          ) : (
            <div className="text-[11px] text-muted-foreground/70 mt-1.5">{rt.testCall.micNotDetected}</div>
          )}
        </div>
      )}

      <div className="flex flex-col items-center gap-3 py-1">
        {!startable && orbStatusLabel && (
          <span className={`rounded-full px-3 py-1 text-xs font-medium ${call.state === 'connected' ? 'bg-brand text-white' : 'animate-pulse bg-warning-solid text-white'}`}>
            {orbStatusLabel}
          </span>
        )}
        {startable ? (
          <button
            type="button"
            data-testid="realtime-call-start"
            onClick={startTenantCall}
            aria-label={call.state === 'closed' ? t.widget.tapToTalkAgain : t.widget.tapToTalk}
            className="cursor-pointer rounded-full outline-none transition-transform duration-300 hover:scale-[1.04] focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2"
          >
            <VoiceOrb state={call.state} levelsRef={call.levelsRef} muted={call.isMuted} size={orbSize} />
          </button>
        ) : (
          <VoiceOrb state={call.state} levelsRef={call.levelsRef} muted={call.isMuted} size={orbSize} />
        )}
        {inCall && (
          <span className="font-mono text-2xl tabular-nums font-semibold tracking-tight" data-testid="realtime-timer">
            {fmt.clock(call.elapsedMs / 1000)}
          </span>
        )}
        {startable && (
          <p className="text-center text-xs font-medium text-muted-foreground">
            {call.state === 'closed' ? t.widget.tapToTalkAgain : t.widget.tapToTalk}
          </p>
        )}
        {inCall && (
          <div className="flex items-center gap-2">
            <Button
              variant={call.isMuted ? 'destructive' : 'secondary'}
              size="icon"
              className="h-11 w-11 shrink-0 rounded-full"
              onClick={call.toggleMute}
              aria-label={call.isMuted ? rt.testCall.unmute : rt.testCall.mute}
              aria-pressed={call.isMuted}
            >
              {call.isMuted ? <MicOff size={18} /> : <Mic size={18} />}
            </Button>
            <Button onClick={call.hangup} variant="destructive" className="h-11 rounded-full px-6 font-medium">
              <PhoneOff size={16} /> {t.common.actions.close}
            </Button>
          </div>
        )}
        {call.error && (
          <div className="mt-1 rounded-lg border border-destructive/30 bg-destructive/10 px-3 py-2 text-[13px] text-destructive" role="alert">{callErrorMsg}</div>
        )}
      </div>

      {/* Caption live — teks yang diucapkan agen & user, pola landing page */}
      <VoiceTranscript
        events={transcriptMini}
        levelsRef={call.levelsRef}
        className="rounded-xl border bg-muted/30 py-3"
      />

      <div className="border-t border-border pt-3 flex items-center gap-2 text-[11px] text-muted-foreground">
        <ShieldCheck size={14} className="text-muted-foreground/70" />
        <span>{rt.testCall.noCharge}</span>
      </div>

      {/* hidden audio */}
      <audio ref={call.audioElRef} autoPlay playsInline className="hidden" />
    </div>
  );

  // Kartu permintaan (amber) — hanya saat agen benar-benar mencatat permintaan
  const bookingCard = call.ticketPreview ? (
    <div className="mx-5 mb-3 bg-warning-soft border border-warning-solid/30 rounded-xl px-4 py-3 flex items-center gap-3 xl:mx-6">
      <div className="w-8 h-8 rounded-full bg-warning-solid flex items-center justify-center shrink-0 text-white">
        <ClipboardCheck size={16} aria-hidden />
      </div>
      <div className="flex-1 min-w-0">
        <div className="text-[12px] font-semibold text-foreground">{rt.booking.detected}</div>
        <div className="text-[11px] text-foreground/70 truncate">
          {(() => {
            const s = call.ticketPreview.slots as any;
            // Tanpa fallback ke `vertical`: hook mengisinya 'villa' bila kosong.
            const nama = s?.nama || s?.name || rt.booking.fallbackName;
            const pax = s?.pax ? `, ${s.pax} ${rt.booking.guests}` : '';
            const tgl = s?.tanggal || s?.date || '';
            return `${nama}${pax}${tgl ? `, ${tgl}` : ''}, ${rt.booking.waitingConfirm}`;
          })()}
        </div>
      </div>
      {call.ticketPreview.id ? (
        <Button asChild variant="outline" size="sm" className="shrink-0 min-h-11 rounded-full bg-card border-warning-solid/40 hover:bg-warning-soft text-[12px]">
          <Link href={`/reservations?ticket=${call.ticketPreview.id}`}>{rt.booking.open}</Link>
        </Button>
      ) : (
        <Badge variant="outline" className="shrink-0 bg-card">{rt.booking.waiting}</Badge>
      )}
    </div>
  ) : null;

  const statusStrip = (
    <div className="px-5 xl:px-6 py-3 border-t border-border bg-secondary/40 flex items-center gap-3 text-[11px] flex-wrap">
      <span className={`inline-flex items-center gap-1.5 font-medium ${connLabel.text}`}>
        <span className={`w-2 h-2 rounded-full ${connLabel.color} ${call.state === 'connected' ? 'animate-pulse motion-reduce:animate-none' : ''}`} />
        {connLabel.label}
      </span>
      <span className="text-muted-foreground">{rt.status.avgLabel} {avgDisplay}</span>
      {call.state === 'connected' && (
        <>
              <span className="font-mono text-muted-foreground">{rt.status.durationLabel} {fmt.clock(call.elapsedMs / 1000)}</span>
        </>
      )}
      <div className="ml-auto flex items-center gap-2">
        {call.state === 'connected' && (
          <Button variant="ghost" size="sm" className="min-h-11 text-[11px] font-medium text-destructive hover:bg-destructive/10" onClick={call.hangup}>
            <PhoneOff size={12} /> {rt.status.end}
          </Button>
        )}
      </div>
    </div>
  );

  // Satu layout responsif (dulu dua cabang useIsMobile yang hanya berbeda di
  // panel Teknisi; ganti cabang juga me-remount <audio> di tengah panggilan).
  return (
    <div className="flex flex-col gap-4 xl:gap-5">
      {/* Main 2-panel grid — Varian A Ops Console screen 3 */}
      <div className="grid gap-4 lg:grid-cols-[380px_1fr] lg:gap-5">
        {leftPanel}

        <div className="bg-card border border-border rounded-xl shadow-none overflow-hidden flex flex-col min-h-[280px] lg:min-h-[520px]">
          <div className="flex-1 min-h-0 flex flex-col overflow-hidden">
            <TranscriptTimeline events={timelineEvents} />
          </div>

          {bookingCard}

          {statusStrip}
        </div>
      </div>
    </div>
  );
}
