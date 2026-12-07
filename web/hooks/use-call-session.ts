'use client';

/**
 * Live demo/call session — **DEMO-V2** (D-24).
 *
 * Transport = ElevenLabs ElevenAgents **signed URL** (`/v1/convai/conversation/get-signed-url`,
 * diproksi server menjadi `POST /api/demo/signed-url`). API key ElevenLabs tidak pernah
 * menyentuh browser: klien hanya menerima URL `wss://…` ber-tanda tangan berumur pendek
 * dan langsung membukanya. WebRTC lokal/Qwen (`/offer`) sudah tidak dipakai di sini.
 *
 * Kontrak pesan WebSocket ElevenLabs yang dipakai (TODO(verify) saat staging menyala):
 * - keluar: `conversation_initiation_client_data`, `user_audio_chunk` (PCM16 16 kHz base64),
 *   `pong`, `client_tool_result`;
 * - masuk: `conversation_initiation_metadata`, `audio`, `ping`, `user_transcript`,
 *   `agent_response`, `interruption`, `client_tool_call`.
 * Audio agen diputar lewat Web Audio (PCM16 → AudioBuffer) tanpa dependency baru.
 *
 * Keadaan gagal jujur: 503/404 dari endpoint signed URL = `demo_unconfigured`
 * ("demo belum dikonfigurasi"), bukan crash dan bukan panggilan palsu.
 */

import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { getAuthHeader } from '@/lib/api';
import { demoAttempt, type OutreachDemo } from '@/lib/outreach-visit';
import { trackDemoEvent, trackOutreachDemo } from '@/lib/track';
import { markDemoStarted, track as phTrack } from '@/lib/analytics';
import type { CallState, DeviceInfo, RealtimeEvent } from '@/types/realtime';
import { getTurnstileToken, prewarmTurnstile } from '@/lib/turnstile';
import { mergeEvent } from '@/lib/caption';
import type { DemoScreen } from '@/lib/demo-context';
import { getApiBase } from '@/lib/env';
import { QwenDemoCall, QwenFallbackError } from '@/lib/qwen-demo-call';
import type { QwenDemoEvent } from '@/lib/qwen-demo-call';
import { QwenWebRTCCall } from '@/lib/qwen-webrtc-call';

const PREVIEW_ERRORS = [
  'preview_consent_required', 'preview_draft_required', 'preview_publish_required',
  'preview_limit', 'preview_unavailable', 'preview_try_again', 'preview_owner_required',
  'preview_login_required', 'preview_closed', 'preview_callback_not_isolated', 'preview_active_mode',
] as const;
type PreviewError = typeof PREVIEW_ERRORS[number];

/** Symbolic cause of the last failure, for callers that localize their own copy.
 *  `error` stays a human-readable English string for the dashboard. */
export type CallErrorCode =
  | PreviewError
  | ''
  | 'insecure'
  | 'mic_denied'
  | 'mic_missing'
  | 'demo_unconfigured'
  | 'call_unavailable'
  | 'other';

/** ElevenLabs conversation audio is 16 kHz mono PCM16 both ways. */
const SAMPLE_RATE = 16_000;

type DemoTransportInfo = {
  transport: 'qwen' | 'elevenlabs';
  qwenTransport: 'ws' | 'webrtc';
};

/** Transport demo dari server; di-cache sekali per halaman (default ElevenLabs). */
let demoTransportPromise: Promise<DemoTransportInfo> | null = null;
function demoTransport(): Promise<DemoTransportInfo> {
  if (!demoTransportPromise) {
    demoTransportPromise = fetch(`${getApiBase()}/api/demo/status`, { cache: 'no-store' })
      .then((response) => response.json())
      .then((body: { transport?: string; qwen_transport?: string }) => ({
        transport: body?.transport === 'qwen' ? 'qwen' : 'elevenlabs',
        qwenTransport: body?.qwen_transport === 'webrtc' ? 'webrtc' : 'ws',
      } as DemoTransportInfo))
      .catch(() => ({ transport: 'elevenlabs', qwenTransport: 'ws' } as DemoTransportInfo));
  }
  return demoTransportPromise;
}

type CallOptions = {
  demo?: boolean;
  transcript_consent?: string;
  transcript_notice?: Record<string, unknown>;
  locale?: 'id' | 'en';
  preview?: { voice_id?: string | null; persona_id?: string | null; personality?: string | null };
  tenant?: boolean;
  context?: 'hero' | 'pricing' | 'language' | 'use-case' | 'booking';
  surface?: 'hero' | 'widget' | 'faq' | 'page';
};

type SignedUrlResponse = {
  signed_url?: string | null;
  signedUrl?: string | null;
  conversation_id?: string | null;
};

/** Respons signed URL → URL `wss://`. Null bila server belum menyediakannya. */
function readSignedUrl(payload: unknown): string | null {
  if (!payload || typeof payload !== 'object') return null;
  const row = payload as SignedUrlResponse;
  const url = (row.signed_url || row.signedUrl || '').trim();
  return /^wss?:\/\//i.test(url) ? url : null;
}

function bytesToBase64(bytes: Uint8Array): string {
  let binary = '';
  const chunk = 0x8000;
  for (let i = 0; i < bytes.length; i += chunk) {
    binary += String.fromCharCode(...bytes.subarray(i, i + chunk));
  }
  return btoa(binary);
}

function base64ToBytes(value: string): Uint8Array {
  const binary = atob(value);
  const out = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i++) out[i] = binary.charCodeAt(i);
  return out;
}

function int16ToFloat32(bytes: Uint8Array): Float32Array {
  const count = Math.floor(bytes.byteLength / 2);
  const view = new DataView(bytes.buffer, bytes.byteOffset, count * 2);
  const out = new Float32Array(count);
  for (let i = 0; i < count; i++) out[i] = view.getInt16(i * 2, true) / 0x8000;
  return out;
}

function float32ToInt16(input: Float32Array): Uint8Array {
  const out = new Uint8Array(input.length * 2);
  const view = new DataView(out.buffer);
  for (let i = 0; i < input.length; i++) {
    const s = Math.max(-1, Math.min(1, input[i]));
    view.setInt16(i * 2, s < 0 ? s * 0x8000 : s * 0x7fff, true);
  }
  return out;
}

export function useCallSession({ idle = false }: { idle?: boolean } = {}) {
  const [state, setState] = useState<CallState>('idle');
  const [events, setEvents] = useState<RealtimeEvent[]>([]);
  const [audioLevel, setAudioLevel] = useState(0);
  const [error, setError] = useState('');
  const [transcriptStatus, setTranscriptStatus] = useState<string>('');
  const [errorCode, setErrorCode] = useState<CallErrorCode>('');
  const [lastMetric, setLastMetric] = useState<number | null>(null);
  const [metricByTurn, setMetricByTurn] = useState<Map<string, number>>(new Map());
  const [ticketPreview, setTicketPreview] = useState<{ id?: number; vertical?: string; slots?: Record<string, unknown> } | null>(null);
  const [isMuted, setIsMuted] = useState(false);
  // MIR-03: varian kartu CTA pasca-panggilan.
  const [postCallCta, setPostCallCta] = useState<'trial' | 'demo-lagi' | null>(null);
  const [devices, setDevices] = useState<DeviceInfo[]>([]);
  const [selectedMic, setSelectedMic] = useState<string>('');
  const [elapsedMs, setElapsedMs] = useState(0);
  // TRIAL-CTA: panggilan terakhir pernah tersambung (bukan sekadar dicoba).
  const [wasLive, setWasLive] = useState(false);

  // LAT-G6: panen token Turnstile sejak permukaan panggilan ter-mount.
  useEffect(() => {
    if (!idle) prewarmTurnstile();
  }, [idle]);

  const timingsRef = useRef<Record<string, number>>({});
  const wsRef = useRef<WebSocket | null>(null);
  const qwenRef = useRef<QwenDemoCall | QwenWebRTCCall | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const audioCtxRef = useRef<AudioContext | null>(null);
  const analyserRef = useRef<AnalyserNode | null>(null);
  const processorRef = useRef<ScriptProcessorNode | null>(null);
  const sourceRef = useRef<MediaStreamAudioSourceNode | null>(null);
  const levelRafRef = useRef<number | null>(null);
  const timerRef = useRef<number | null>(null);
  const startedAtRef = useRef<number | null>(null);
  const sessionSeqRef = useRef(0);
  const sessionAbortRef = useRef<AbortController | null>(null);
  /** jadwal putar audio agen berikutnya (detik, timeline AudioContext). */
  const playheadRef = useRef(0);
  const scheduledRef = useRef<AudioBufferSourceNode[]>([]);
  const connectedRef = useRef(false);
  const mutedRef = useRef(false);
  const levelsRef = useRef({ user: 0, agent: 0 });
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const audioElRef = useRef<HTMLAudioElement | null>(null);
  // DEMO-TRACK-01 / POSTHOG-01: penanda sesi demo.
  const demoTrackRef = useRef(false);
  const phDemoRef = useRef<{ outreach?: OutreachDemo | null; context?: string; surface?: string; ticket?: boolean; liveAt?: number; endReason?: string; actions?: number; signup?: boolean } | null>(null);
  const agentTurnRef = useRef(0);

  const phDemoFail = useCallback((reason: string) => {
    const a = phDemoRef.current;
    if (!a || a.liveAt) return;
    phDemoRef.current = null;
    trackOutreachDemo('demo_failed', a.outreach);
    phTrack('demo_failed', { reason, context: a.context, surface: a.surface });
  }, []);

  // Per-instance close: hanya menutup objek miliknya sendiri.
  const closeResources = useCallback(() => {
    try { qwenRef.current?.stop(); } catch {}
    qwenRef.current = null;
    try { wsRef.current?.close(); } catch {}
    wsRef.current = null;
    try { processorRef.current?.disconnect(); } catch {}
    try { sourceRef.current?.disconnect(); } catch {}
    processorRef.current = null;
    sourceRef.current = null;
    try { streamRef.current?.getTracks().forEach((t) => t.stop()); } catch {}
    streamRef.current = null;
    for (const src of scheduledRef.current) {
      try { src.stop(); } catch {}
    }
    scheduledRef.current = [];
    playheadRef.current = 0;
    audioCtxRef.current?.close().catch(() => {});
    audioCtxRef.current = null;
    analyserRef.current = null;
    connectedRef.current = false;
  }, []);

  const cleanup = useCallback(() => {
    const ph = phDemoRef.current;
    phDemoRef.current = null;
    if (ph?.liveAt) {
      phTrack('demo_ended', {
        context: ph.context,
        surface: ph.surface,
        duration_sec: Math.round((Date.now() - ph.liveAt) / 1000),
        end_reason: ph.endReason || 'closed',
        first_audio_ms: timingsRef.current.click && timingsRef.current.first_browser_audio_nonzero
          ? Math.round(timingsRef.current.first_browser_audio_nonzero - timingsRef.current.click)
          : null,
        agent_actions: ph.actions ?? 0,
        reached_signup: Boolean(ph.signup),
        ticket_preview: Boolean(ph.ticket),
      });
    }
    // DEMO-TRACK-01: akhir sesi demo (semua jalur: hangup, error, unmount).
    if (demoTrackRef.current) {
      demoTrackRef.current = false;
      try {
        const d = startedAtRef.current;
        trackDemoEvent('demo_call_ended', d ? { duration_sec: Math.round((Date.now() - d) / 100) / 10 } : {});
      } catch {}
    }
    sessionAbortRef.current?.abort();
    sessionAbortRef.current = null;
    closeResources();
    if (levelRafRef.current) cancelAnimationFrame(levelRafRef.current);
    if (timerRef.current) window.clearInterval(timerRef.current);
    levelsRef.current = { user: 0, agent: 0 };
    mutedRef.current = false;
    setAudioLevel(0);
    setIsMuted(false);
    startedAtRef.current = null;
    setElapsedMs(0);
  }, [closeResources]);

  const enumerate = useCallback(async () => {
    try {
      const list = await navigator.mediaDevices.enumerateDevices();
      const mics = list
        .filter((d) => d.kind === 'audioinput')
        .map((d) => ({ deviceId: d.deviceId, label: d.label || `Mic ${d.deviceId.slice(0, 4)}`, kind: d.kind as MediaDeviceKind }));
      setDevices(mics);
      if (!selectedMic && mics[0]) setSelectedMic(mics[0].deviceId);
    } catch {
      // ignore
    }
  }, [selectedMic]);

  useEffect(() => {
    if (idle) return;
    enumerate();
    const handler = () => enumerate();
    navigator.mediaDevices?.addEventListener?.('devicechange', handler);
    return () => navigator.mediaDevices?.removeEventListener?.('devicechange', handler);
  }, [enumerate, idle]);

  useEffect(() => {
    if (state === 'connected' && startedAtRef.current) {
      timerRef.current = window.setInterval(() => {
        setElapsedMs(Date.now() - (startedAtRef.current || Date.now()));
      }, 1000) as unknown as number;
    } else if (timerRef.current) {
      window.clearInterval(timerRef.current);
      timerRef.current = null;
    }
    return () => {
      if (timerRef.current) window.clearInterval(timerRef.current);
    };
  }, [state]);

  const toggleMute = useCallback(() => {
    const next = !mutedRef.current;
    mutedRef.current = next;
    setIsMuted(next);
    if (analyserRef.current && !next) setAudioLevel(0);
  }, []);

  /** Jangan pernah memutar audio dari sesi yang sudah digantikan. */
  const playAgentAudio = useCallback((base64: string, myGen: number) => {
    if (myGen !== sessionSeqRef.current) return;
    const ctx = audioCtxRef.current;
    if (!ctx) return;
    let pcm: Uint8Array;
    try {
      pcm = base64ToBytes(base64);
    } catch {
      return;
    }
    const samples = int16ToFloat32(pcm);
    if (samples.length === 0) return;
    const buffer = ctx.createBuffer(1, samples.length, SAMPLE_RATE);
    buffer.copyToChannel(samples as Float32Array<ArrayBuffer>, 0);
    const src = ctx.createBufferSource();
    src.buffer = buffer;
    src.connect(ctx.destination);
    const at = Math.max(ctx.currentTime, playheadRef.current);
    src.start(at);
    playheadRef.current = at + buffer.duration;
    scheduledRef.current.push(src);
    src.onended = () => {
      scheduledRef.current = scheduledRef.current.filter((s) => s !== src);
    };
    let peak = 0;
    for (let i = 0; i < samples.length; i += 8) peak = Math.max(peak, Math.abs(samples[i]));
    levelsRef.current.agent = peak;
    if (peak > 0.01 && !timingsRef.current.first_browser_audio_nonzero) {
      timingsRef.current.first_browser_audio_nonzero = performance.now();
    }
  }, []);

  /** Aksi browser dari agen lewat client tool ElevenLabs (TODO(verify): nama tool di agent). */
  const handleClientTool = useCallback((call: { tool_name?: string; tool_call_id?: string; parameters?: Record<string, unknown> }) => {
    const name = String(call.tool_name || '');
    const params = (call.parameters || {}) as Record<string, unknown>;
    let ok = false;
    if (/navigate/i.test(name)) {
      const url = typeof params.url === 'string' ? params.url.trim() : '';
      if (url && /^\/(?:$|[a-z0-9\-/?#=&_.]*)$/i.test(url) && !url.startsWith('//')) {
        window.dispatchEvent(new CustomEvent('voice-now:navigate', { detail: { url, reason: name } }));
        const ph = phDemoRef.current;
        if (ph) {
          ph.actions = (ph.actions ?? 0) + 1;
          if (/^\/signup(?:[/?#]|$)/.test(url)) ph.signup = true;
        }
        ok = true;
      }
    } else if (/calc|calculator/i.test(name)) {
      const missed = Number(params.missed);
      const value = Number(params.value);
      if (Number.isFinite(missed) && Number.isFinite(value)) {
        window.dispatchEvent(new CustomEvent('voice-now:calc', { detail: { missed, value } }));
        if (phDemoRef.current) phDemoRef.current.actions = (phDemoRef.current.actions ?? 0) + 1;
        ok = true;
      }
    }
    const ws = wsRef.current;
    if (ws && ws.readyState === WebSocket.OPEN && call.tool_call_id) {
      try {
        ws.send(JSON.stringify({
          type: 'client_tool_result',
          client_tool_call_id: call.tool_call_id,
          result: ok ? 'ok' : 'unsupported',
          is_error: !ok,
        }));
      } catch {}
    }
  }, []);

  const startCall = useCallback(async (opts?: CallOptions | unknown) => {
    const norm = (opts && typeof opts === 'object' ? opts : undefined) as CallOptions | undefined;
    // Each visible start owns one request until hangup or an error releases it.
    if (sessionAbortRef.current) return;
    if (typeof window !== 'undefined' && !window.isSecureContext) {
      setErrorCode('insecure');
      setError(`getUserMedia requires a secure context (HTTPS or localhost). You are on ${window.location.protocol}//${window.location.hostname}.`);
      return;
    }
    setError('');
    setErrorCode('');
    setTranscriptStatus('');
    setEvents([]);
    setPostCallCta(null);
    setWasLive(false);
    setLastMetric(null);
    setMetricByTurn(new Map());
    timingsRef.current = { click: performance.now() };
    setState('connecting');
    const myGen = ++sessionSeqRef.current;
    if (demoTrackRef.current) {
      demoTrackRef.current = false;
      try {
        const d = startedAtRef.current;
        trackDemoEvent('demo_call_ended', d ? { duration_sec: Math.round((Date.now() - d) / 100) / 10 } : {});
      } catch {}
      startedAtRef.current = null;
    }
    const sessionController = new AbortController();
    sessionAbortRef.current = sessionController;
    const isStale = () => myGen !== sessionSeqRef.current;
    const prevDemo = phDemoRef.current;
    if (prevDemo?.liveAt) {
      phTrack('demo_ended', { context: prevDemo.context, surface: prevDemo.surface, duration_sec: Math.round((Date.now() - prevDemo.liveAt) / 1000), end_reason: 'restarted' });
    }
    phDemoRef.current = norm?.demo ? { outreach: demoAttempt(), context: norm.context, surface: norm.surface } : null;
    setTicketPreview(null);
    agentTurnRef.current = 0;

    try {
      // 1) Mikrofon — izin lebih dulu supaya kegagalan mic tidak membuka socket.
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          deviceId: selectedMic ? { exact: selectedMic } : undefined,
          sampleRate: SAMPLE_RATE,
          channelCount: 1,
          echoCancellation: true,
          noiseSuppression: true,
        },
      });
      if (isStale()) {
        stream.getTracks().forEach((t) => t.stop());
        return;
      }
      timingsRef.current.mic_ready = performance.now();
      streamRef.current = stream;
      const track = stream.getAudioTracks()[0];
      const settings = track.getSettings() as MediaTrackSettings & { deviceId?: string };
      if (settings.deviceId && settings.deviceId !== selectedMic) setSelectedMic(settings.deviceId);

      // 1b) Demo Qwen (D-24 Adendum 5 Des 2026). Fallback ke ElevenLabs
      // hanya bila gagal sebelum audio pertama; setelah `ready` tidak ada
      // pindah vendor diam-diam.
      if (norm?.demo) {
        const transportInfo = await demoTransport();
        if (transportInfo.transport === 'qwen' && !isStale()) {
          let qwen: QwenDemoCall | QwenWebRTCCall | null = null;
          const onQwenEvent = (event: QwenDemoEvent) => {
            if (isStale()) return;
            if (event.type === 'audio') {
              qwen?.play(event.base64);
              return;
            }
            if (event.type === 'user_transcript') {
              if (!event.text) return;
              const turn = `turn-${agentTurnRef.current}`;
              setEvents((prev) => mergeEvent(prev, {
                type: 'stt', text: event.text, turn_id: turn, ts: new Date().toISOString(), source: 'qwen',
              } as RealtimeEvent));
              return;
            }
            if (event.type === 'agent_transcript') {
              if (!event.text) return;
              const turn = `turn-${agentTurnRef.current}`;
              setEvents((prev) => mergeEvent(prev, {
                type: 'agent', text: event.text, turn_id: turn, partial: !event.final,
                ts: new Date().toISOString(), source: 'qwen',
              } as RealtimeEvent));
              if (event.final) agentTurnRef.current += 1;
              return;
            }
            if (event.type === 'speech_started') {
              setEvents((prev) => {
                const last = prev[prev.length - 1];
                if (last?.type !== 'agent') return prev;
                return [...prev.slice(0, -1), { ...last, playout_status: 'interrupted' }];
              });
              return;
            }
            if (event.type === 'tool_call') {
              let ok = false;
              if (/navigate/i.test(event.name)) {
                const url = typeof event.args.url === 'string' ? event.args.url.trim() : '';
                if (url && /^\/(?:$|[a-z0-9\-/?#=&_.]*)$/i.test(url) && !url.startsWith('//')) {
                  window.dispatchEvent(new CustomEvent('voice-now:navigate', { detail: { url, reason: event.name } }));
                  const ph = phDemoRef.current;
                  if (ph) {
                    ph.actions = (ph.actions ?? 0) + 1;
                    if (/^\/signup(?:[/?#]|$)/.test(url)) ph.signup = true;
                  }
                  ok = true;
                }
              } else if (/calc|calculator/i.test(event.name)) {
                const missed = Number(event.args.orders_per_week ?? event.args.missed);
                const value = Number(event.args.order_value ?? event.args.value);
                if (Number.isFinite(missed) && Number.isFinite(value)) {
                  window.dispatchEvent(new CustomEvent('voice-now:calc', { detail: { missed, value } }));
                  if (phDemoRef.current) phDemoRef.current.actions = (phDemoRef.current.actions ?? 0) + 1;
                  ok = true;
                }
              }
              qwen?.sendToolResult(event.callId, ok ? 'ok' : 'unsupported');
              return;
            }
            if (event.type === 'tool_result') {
              if (event.name === 'preview_ticket' && event.result && typeof event.result === 'object') {
                setTicketPreview(event.result as { id?: number; vertical?: string; slots?: Record<string, unknown> });
              }
              if (event.name === 'fill_calculator' && event.result && typeof event.result === 'object') {
                const calc = event.result as { ok?: boolean; orders_per_week?: number; order_value?: number };
                if (calc.ok && Number.isFinite(calc.orders_per_week) && Number.isFinite(calc.order_value)) {
                  window.dispatchEvent(new CustomEvent('voice-now:calc', {
                    // Tanpa `replay`: provider harus menggulir/menyorot kalkulator.
                    // `replay` hanya dipakai saat event dikirim ulang setelah pindah halaman.
                    detail: { missed: calc.orders_per_week, value: calc.order_value },
                  }));
                  if (phDemoRef.current) phDemoRef.current.actions = (phDemoRef.current.actions ?? 0) + 1;
                }
              }
              return;
            }
            if (event.type === 'error') {
              if (phDemoRef.current?.liveAt) phDemoRef.current.endReason = 'provider_error';
              else phDemoFail('provider_error');
              setErrorCode('other');
              setError(event.message);
              setState('closed');
              cleanup();
              return;
            }
            if (event.type === 'closed') {
              setState('closed');
              cleanup();
            }
          };
          qwen = transportInfo.qwenTransport === 'webrtc'
            ? new QwenWebRTCCall(onQwenEvent, (level) => { levelsRef.current.agent = level; })
            : new QwenDemoCall(onQwenEvent);
          qwenRef.current = qwen;
          try {
            await qwen.start(stream, { locale: norm.locale, context: norm.context, surface: norm.surface });
            if (isStale()) return;
            connectedRef.current = true;
            setState('connected');
            setWasLive(true);
            setTranscriptStatus('live');
            timingsRef.current.media_ready = performance.now();
            startedAtRef.current = Date.now();
            const ph = phDemoRef.current;
            if (ph && !ph.liveAt) {
              ph.liveAt = Date.now();
              trackOutreachDemo('demo_started', ph.outreach);
              markDemoStarted();
              phTrack('demo_started', { context: ph.context, surface: ph.surface });
            }
            try {
              demoTrackRef.current = true;
              trackDemoEvent('demo_call_started', norm.context ? { context: norm.context } : {});
            } catch {}
            return;
          } catch (e) {
            qwen.stop();
            qwenRef.current = null;
            if (!(e instanceof QwenFallbackError)) {
              phDemoFail('qwen_failed');
              setErrorCode('other');
              setError(e instanceof Error ? e.message : String(e));
              setState('closed');
              cleanup();
              return;
            }
            // Fallback: lanjut ke jalur ElevenLabs di bawah (sebelum audio pertama).
          }
        }
      }

      // 2) Signed URL dari server (API key ElevenLabs tidak pernah ke browser).
      const auth = norm?.tenant || norm?.preview || norm?.transcript_consent || norm?.transcript_notice
        ? await getAuthHeader()
        : {};
      const path = norm?.demo || (!norm?.tenant && !norm?.preview)
        ? '/api/demo/signed-url'
        : norm.preview
          ? '/api/agents/preview/signed-url'
          : '/api/agents/call/signed-url';
      const body: Record<string, unknown> = norm?.demo === undefined && !norm?.tenant && !norm?.preview
        ? {}
        : { ...(norm?.demo !== undefined ? { demo: norm.demo } : {}), ...(norm?.tenant ? { tenant: true } : {}) };
      if (norm?.preview) body.preview = norm.preview;
      if (norm?.locale) body.locale = norm.locale;
      if (norm?.demo && norm.context) body.context = norm.context;
      if (norm?.demo) {
        try { body.turnstile_token = await getTurnstileToken(); } catch { /* diisi server bila wajib */ }
        body.transcript_consent = norm.transcript_consent ?? null;
        body.transcript_notice = norm.transcript_notice ?? null;
      }
      timingsRef.current.offer_request = performance.now();
      const res = await fetch(`${getApiBase()}${path}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', ...auth },
        body: JSON.stringify(body),
        signal: sessionController.signal,
      });
      if (isStale()) return;
      if (!res.ok) {
        if (norm?.preview || norm?.tenant) {
          const failure = await res.json().catch(() => null);
          const code = PREVIEW_ERRORS.find(item => item === failure?.error);
          if (code) {
            setErrorCode(code);
            setError(code);
            setState('closed');
            cleanup();
            return;
          }
        }
        if (res.status === 503 || res.status === 404 || res.status === 501) {
          phDemoFail('demo_unconfigured');
          setErrorCode(norm?.demo ? 'demo_unconfigured' : 'call_unavailable');
          setError(norm?.demo ? 'Demo is not configured on this server yet.' : 'Live calls are not configured on this server yet.');
          setState('closed');
          cleanup();
          return;
        }
        phDemoFail(`signed_url_http_${res.status}`);
        setErrorCode('other');
        setError(`HTTP ${res.status}`);
        setState('closed');
        cleanup();
        return;
      }
      const payload = await res.json().catch(() => null);
      const signedUrl = readSignedUrl(payload);
      if (!signedUrl) {
        phDemoFail('signed_url_missing');
        setErrorCode(norm?.demo ? 'demo_unconfigured' : 'call_unavailable');
        setError('The server did not return a signed conversation URL.');
        setState('closed');
        cleanup();
        return;
      }
      timingsRef.current.offer_response = performance.now();
      if (sessionController.signal.aborted || isStale()) return;

      // 3) Audio graph: mic level + PCM16 ke socket; keluaran diputar via Web Audio.
      const ctx = new AudioContext({ sampleRate: SAMPLE_RATE });
      audioCtxRef.current = ctx;
      await ctx.resume().catch(() => undefined);
      const source = ctx.createMediaStreamSource(stream);
      sourceRef.current = source;
      const analyser = ctx.createAnalyser();
      analyser.fftSize = 2048;
      analyser.smoothingTimeConstant = 0.8;
      source.connect(analyser);
      analyserRef.current = analyser;
      const data = new Uint8Array(analyser.frequencyBinCount);
      const canvas = canvasRef.current;
      const cctx = canvas instanceof HTMLCanvasElement ? canvas.getContext('2d') : null;
      const tickLevels = () => {
        analyser.getByteTimeDomainData(data as Uint8Array<ArrayBuffer>);
        let peak = 0;
        for (const v of data) peak = Math.max(peak, Math.abs(v - 128));
        levelsRef.current.user = peak / 128;
        setAudioLevel(mutedRef.current ? 0 : levelsRef.current.user);
        if (canvas && cctx) {
          const w = canvas.width;
          const h = canvas.height;
          cctx.clearRect(0, 0, w, h);
          cctx.fillStyle = '#1e293b';
          cctx.fillRect(0, 0, w, h);
          cctx.strokeStyle = mutedRef.current ? '#64748b' : '#00C80F';
          cctx.lineWidth = 1.5;
          cctx.beginPath();
          const slice = w / data.length;
          let x = 0;
          for (let i = 0; i < data.length; i++) {
            const v = data[i] / 128 - 1;
            const y = (v * h) / 2 + h / 2;
            if (i === 0) cctx.moveTo(x, y);
            else cctx.lineTo(x, y);
            x += slice;
          }
          cctx.stroke();
        }
        levelRafRef.current = requestAnimationFrame(tickLevels);
      };
      tickLevels();

      // 4) WebSocket ber-tanda tangan.
      const ws = new WebSocket(signedUrl);
      wsRef.current = ws;
      let connectWatchdog: number | undefined = window.setTimeout(() => {
        if (isStale() || connectedRef.current) return;
        phDemoFail('connect_timeout');
        setErrorCode('other');
        setError('The demo agent did not start within 15s.');
        setState('closed');
        cleanup();
      }, 15000);
      const clearWatchdog = () => { if (connectWatchdog) window.clearTimeout(connectWatchdog); connectWatchdog = undefined; };

      ws.onopen = () => {
        if (isStale()) return;
        try {
          ws.send(JSON.stringify({
            type: 'conversation_initiation_client_data',
            conversation_config_override: norm?.locale ? { agent: { language: norm.locale } } : undefined,
            dynamic_variables: {
              ...(norm?.context ? { landing_context: norm.context } : {}),
              ...(norm?.surface ? { landing_surface: norm.surface } : {}),
            },
          }));
        } catch {}
        // Kirim audio mic sebagai PCM16 16 kHz selama sesi hidup.
        try {
          const processor = ctx.createScriptProcessor(2048, 1, 1);
          processorRef.current = processor;
          const silent = ctx.createGain();
          silent.gain.value = 0;
          processor.connect(silent);
          silent.connect(ctx.destination);
          processor.onaudioprocess = (ev) => {
            const socket = wsRef.current;
            if (!socket || socket.readyState !== WebSocket.OPEN || mutedRef.current || !connectedRef.current) return;
            const input = ev.inputBuffer.getChannelData(0);
            const pcm = float32ToInt16(input);
            try {
              socket.send(JSON.stringify({ type: 'user_audio_chunk', user_audio_chunk: bytesToBase64(pcm) }));
            } catch {}
          };
        } catch (err) {
          console.warn('microphone streaming unavailable', err);
        }
      };

      ws.onmessage = (message) => {
        if (isStale()) return;
        let evt: Record<string, unknown>;
        try {
          evt = JSON.parse(String(message.data)) as Record<string, unknown>;
        } catch {
          return;
        }
        const type = String(evt.type || '');
        if (type === 'ping') {
          const ping = evt.ping_event as { event_id?: number } | undefined;
          try { ws.send(JSON.stringify({ type: 'pong', event_id: ping?.event_id })); } catch {}
          return;
        }
        if (type === 'conversation_initiation_metadata') {
          clearWatchdog();
          connectedRef.current = true;
          setState('connected');
          setWasLive(true);
          setTranscriptStatus('live');
          timingsRef.current.media_ready = performance.now();
          startedAtRef.current = Date.now();
          const ph = phDemoRef.current;
          if (ph && !ph.liveAt) {
            ph.liveAt = Date.now();
            trackOutreachDemo('demo_started', ph.outreach);
            markDemoStarted();
            phTrack('demo_started', { context: ph.context, surface: ph.surface });
          }
          if (norm?.demo) {
            try {
              demoTrackRef.current = true;
              trackDemoEvent('demo_call_started', norm.context ? { context: norm.context } : {});
            } catch {}
          }
          return;
        }
        if (type === 'audio') {
          const audio = evt.audio_event as { audio_base_64?: string } | undefined;
          if (audio?.audio_base_64) playAgentAudio(audio.audio_base_64, myGen);
          return;
        }
        if (type === 'interruption') {
          // Agen berhenti bicara: hentikan antrean audio yang belum diputar.
          for (const src of scheduledRef.current) {
            try { src.stop(); } catch {}
          }
          scheduledRef.current = [];
          playheadRef.current = 0;
          setEvents((prev) => {
            const last = prev[prev.length - 1];
            if (last?.type !== 'agent') return prev;
            return [...prev.slice(0, -1), { ...last, playout_status: 'interrupted' }];
          });
          return;
        }
        if (type === 'user_transcript') {
          const ut = evt.user_transcription_event as { user_transcript?: string } | undefined;
          const text = String(ut?.user_transcript || '').trim();
          if (!text) return;
          const turn = `turn-${agentTurnRef.current}`;
          setEvents((prev) => mergeEvent(prev, {
            type: 'stt', text, turn_id: turn, ts: new Date().toISOString(), source: 'elevenlabs',
          } as RealtimeEvent));
          return;
        }
        if (type === 'agent_response') {
          const ar = evt.agent_response_event as { agent_response?: string } | undefined;
          const text = String(ar?.agent_response || '').trim();
          if (!text) return;
          agentTurnRef.current += 1;
          const turn = `turn-${agentTurnRef.current}`;
          setEvents((prev) => mergeEvent(prev, {
            type: 'agent', text, turn_id: turn, partial: false, ts: new Date().toISOString(), source: 'elevenlabs',
          } as RealtimeEvent));
          return;
        }
        if (type === 'client_tool_call') {
          const call = evt.client_tool_call as { tool_name?: string; tool_call_id?: string; parameters?: Record<string, unknown> } | undefined;
          if (call) handleClientTool(call);
          return;
        }
        if (type === 'error') {
          const detail = evt.message || (evt.error as { message?: string } | undefined)?.message || 'conversation error';
          if (phDemoRef.current?.liveAt) phDemoRef.current.endReason = 'provider_error';
          else phDemoFail('provider_error');
          setErrorCode('other');
          setError(String(detail));
          setState('closed');
          cleanup();
        }
      };

      ws.onerror = () => {
        if (isStale()) return;
        if (phDemoRef.current?.liveAt) phDemoRef.current.endReason = 'socket_error';
        else phDemoFail('socket_error');
        setErrorCode('other');
        setError('The conversation socket failed.');
        setState('closed');
        cleanup();
      };

      ws.onclose = () => {
        if (isStale()) return;
        clearWatchdog();
        setState('closed');
        cleanup();
      };
    } catch (e: unknown) {
      const err = e as { name?: string; message?: string };
      if (!isStale()) {
        phDemoFail(err?.name === 'NotAllowedError' ? 'mic_denied' : err?.name === 'NotFoundError' ? 'mic_missing' : err?.name === 'AbortError' ? 'signed_url_timeout' : 'signaling_error');
        if (err?.name === 'NotAllowedError') {
          setErrorCode('mic_denied');
          setError('Mic permission denied. Click Allow or check System Settings → Privacy → Microphone.');
        } else if (err?.name === 'NotFoundError') {
          setErrorCode('mic_missing');
          setError('No microphone found. Plug a mic and refresh.');
        } else {
          setErrorCode('other');
          setError(err?.message || String(e));
        }
      }
      setState('closed');
      cleanup();
    }
  }, [selectedMic, cleanup, phDemoFail, playAgentAudio, handleClientTool]);

  const hangup = useCallback(() => {
    sessionSeqRef.current++;
    if (phDemoRef.current) phDemoRef.current.endReason = 'hangup';
    cleanup();
    setState('closed');
  }, [cleanup]);

  /** DEMO-V2: konteks halaman dikirim saat inisiasi (`dynamic_variables`), bukan
   *  pesan terpisah — ElevenLabs tidak punya kanal page_view seperti pipeline lama.
   *  Fungsi dipertahankan agar pemanggil tidak berubah; nilai terakhir dipakai
   *  untuk sesi berikutnya. */
  const sendPageView = useCallback((context: 'hero' | 'pricing' | 'language' | 'use-case') => {
    if (context) timingsRef.current.last_context = timingsRef.current.last_context || performance.now();
  }, []);

  const sendScreen = useCallback((screen: DemoScreen) => {
    if (screen) timingsRef.current.last_screen = timingsRef.current.last_screen || performance.now();
  }, []);

  useEffect(() => () => cleanup(), [cleanup]);

  const avgMetric = useMemo(() => {
    if (metricByTurn.size === 0) return null;
    let sum = 0;
    for (const v of metricByTurn.values()) sum += v;
    return sum / metricByTurn.size;
  }, [metricByTurn]);

  return {
    state,
    events,
    setEvents,
    audioLevel,
    error,
    setError,
    errorCode,
    lastMetric,
    metricByTurn,
    avgMetric,
    ticketPreview,
    setTicketPreview,
    isMuted,
    toggleMute,
    devices,
    selectedMic,
    setSelectedMic,
    enumerate,
    canvasRef,
    audioElRef,
    levelsRef,
    timingsRef,
    startCall,
    hangup,
    sendPageView,
    sendScreen,
    postCallCta,
    transcriptStatus,
    elapsedMs,
    wasLive,
  };
}
