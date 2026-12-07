/**
 * Transport demo Qwen-Audio 3.1 Realtime (D-24 Adendum 7 Des 2026).
 *
 * Browser → relay kita (`/api/demo/qwen/ws`) → DashScope. API key tetap di
 * server. Modul ini hanya transport: token sekali pakai, mikrofon PCM16 16 kHz,
 * pemutaran PCM24 kHz, dan pemetaan event provider ke callback UI.
 *
 * Fallback ElevenLabs adalah keputusan pemanggil: `QwenFallbackError` dilempar
 * hanya sebelum `ready` (sebelum audio pertama). Setelah `ready`, kegagalan
 * diteruskan sebagai event `error`/`closed` — tidak ada pindah vendor diam-diam.
 */

import { getApiBase } from '@/lib/env';
import { getTurnstileToken } from '@/lib/turnstile';

const MIC_RATE = 16_000;
const AUDIO_RATE = 24_000;
const READY_TIMEOUT_MS = 12_000;

export class QwenFallbackError extends Error {
  constructor(public code: string) {
    super(code);
  }
}

export type QwenDemoEvent =
  | { type: 'ready'; model: string; voice: string }
  | { type: 'user_transcript'; text: string; final: boolean }
  | { type: 'agent_transcript'; text: string; final: boolean }
  | { type: 'audio'; base64: string }
  | { type: 'speech_started' }
  | { type: 'tool_call'; callId: string; name: string; args: Record<string, unknown> }
  | { type: 'tool_result'; callId: string; name: string; result: unknown }
  | { type: 'error'; message: string }
  | { type: 'closed' };

function bytesToBase64(bytes: Uint8Array): string {
  let binary = '';
  for (let i = 0; i < bytes.length; i += 1) binary += String.fromCharCode(bytes[i]);
  return btoa(binary);
}

function base64ToBytes(value: string): Uint8Array {
  const normalized = value.replace(/-/g, '+').replace(/_/g, '/');
  const padded = normalized + '='.repeat((4 - (normalized.length % 4)) % 4);
  const binary = atob(padded);
  const out = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i += 1) out[i] = binary.charCodeAt(i);
  return out;
}

function float32ToInt16(input: Float32Array): Uint8Array {
  const out = new Uint8Array(input.length * 2);
  const view = new DataView(out.buffer);
  for (let i = 0; i < input.length; i += 1) {
    const sample = Math.max(-1, Math.min(1, input[i]));
    view.setInt16(i * 2, sample < 0 ? sample * 0x8000 : sample * 0x7fff, true);
  }
  return out;
}

export class QwenDemoCall {
  private ws: WebSocket | null = null;
  private micCtx: AudioContext | null = null;
  private playCtx: AudioContext | null = null;
  private processor: ScriptProcessorNode | null = null;
  private playhead = 0;
  private scheduled: AudioBufferSourceNode[] = [];
  private ready = false;
  private stopped = false;
  private agentText = '';
  private watchdog: number | undefined;

  constructor(private readonly onEvent: (event: QwenDemoEvent) => void) {}

  async start(stream: MediaStream, opts: { locale?: string; context?: string; surface?: string }): Promise<void> {
    const token = await this.fetchToken(opts);
    // Browser harus bicara langsung ke API (bukan origin Next) karena proxy
    // rewrite tidak meng-upgrade WebSocket. Produksi sudah memakai
    // NEXT_PUBLIC_API_BASE_URL; dev memakai origin sendiri bila kosong.
    const apiBase = getApiBase();
    const wsBase = apiBase
      ? apiBase.replace(/^http/i, 'ws')
      : `${window.location.protocol === 'https:' ? 'wss' : 'ws'}://${window.location.host}`;
    const wsUrl = `${wsBase.replace(/\/$/, '')}/api/demo/qwen/ws?token=${encodeURIComponent(token)}`;
    const readyPromise = new Promise<void>((resolve, reject) => {
      this.watchdog = window.setTimeout(() => reject(new QwenFallbackError('qwen_ready_timeout')), READY_TIMEOUT_MS);
      const settle = () => {
        if (this.watchdog) window.clearTimeout(this.watchdog);
        this.watchdog = undefined;
        resolve();
      };
      try {
        const ws = new WebSocket(wsUrl);
        this.ws = ws;
        ws.binaryType = 'arraybuffer';
        ws.onopen = () => { this.startMic(stream); };
        ws.onmessage = (message) => {
          let payload: Record<string, unknown>;
          try {
            payload = JSON.parse(String(message.data)) as Record<string, unknown>;
          } catch {
            return;
          }
          const kind = String(payload.type || '');
          if (kind === 'ready') {
            this.ready = true;
            settle();
            this.onEvent({
              type: 'ready',
              model: String(payload.model || ''),
              voice: String(payload.voice || ''),
            });
            return;
          }
          if (kind === 'fallback' && !this.ready) {
            reject(new QwenFallbackError(String(payload.reason || 'qwen_fallback')));
            this.stop();
            return;
          }
          if (!this.ready) return;
          this.handleEvent(kind, payload);
        };
        ws.onerror = () => {
          if (!this.ready) reject(new QwenFallbackError('qwen_socket_error'));
        };
        ws.onclose = () => {
          if (this.watchdog) window.clearTimeout(this.watchdog);
          this.watchdog = undefined;
          if (!this.ready) reject(new QwenFallbackError('qwen_closed_before_ready'));
          else if (!this.stopped) this.onEvent({ type: 'closed' });
        };
      } catch {
        reject(new QwenFallbackError('qwen_ws_failed'));
      }
    });
    await readyPromise;
  }

  private async fetchToken(opts: { locale?: string; context?: string; surface?: string }): Promise<string> {
    let turnstile = '';
    try { turnstile = (await getTurnstileToken()) || ''; } catch { /* server memutuskan */ }
    const response = await fetch(`${getApiBase()}/api/demo/qwen/token`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        turnstile_token: turnstile || undefined,
        locale: opts.locale || 'id',
        context: opts.context || 'hero',
        surface: opts.surface || 'hero',
      }),
    });
    if (!response.ok) throw new QwenFallbackError(`qwen_token_${response.status}`);
    const body = await response.json().catch(() => null) as { token?: string } | null;
    if (!body?.token) throw new QwenFallbackError('qwen_token_missing');
    return body.token;
  }

  private startMic(stream: MediaStream): void {
    try {
      const ctx = new AudioContext({ sampleRate: MIC_RATE });
      this.micCtx = ctx;
      const source = ctx.createMediaStreamSource(stream);
      const processor = ctx.createScriptProcessor(4096, 1, 1);
      this.processor = processor;
      const silent = ctx.createGain();
      silent.gain.value = 0;
      source.connect(processor);
      processor.connect(silent);
      silent.connect(ctx.destination);
      processor.onaudioprocess = (event) => {
        const ws = this.ws;
        if (!ws || ws.readyState !== WebSocket.OPEN || !this.ready || this.stopped) return;
        const pcm = float32ToInt16(event.inputBuffer.getChannelData(0));
        try { ws.send(pcm); } catch { /* frame hilang, frame berikutnya tetap */ }
      };
    } catch {
      // Mikrofon tetap hidup lewat getUserMedia; tanpa ScriptProcessor tidak ada audio kirim.
    }
  }

  private handleEvent(kind: string, payload: Record<string, unknown>): void {
    if (kind === 'response.created') {
      this.agentText = '';
      return;
    }
    if (kind === 'response.audio.delta') {
      const delta = String(payload.delta || '');
      if (delta) this.onEvent({ type: 'audio', base64: delta });
      return;
    }
    if (kind === 'response.audio_transcript.delta') {
      const delta = String(payload.delta || '');
      if (delta) {
        this.agentText += delta;
        this.onEvent({ type: 'agent_transcript', text: this.agentText, final: false });
      }
      return;
    }
    if (kind === 'response.audio_transcript.done') {
      const text = String(payload.transcript || this.agentText || '').trim();
      this.agentText = '';
      if (text) this.onEvent({ type: 'agent_transcript', text, final: true });
      return;
    }
    if (kind === 'conversation.item.input_audio_transcription.delta') {
      const text = `${String(payload.text || '')}${String(payload.stash || '')}`.trim();
      if (text) this.onEvent({ type: 'user_transcript', text, final: false });
      return;
    }
    if (kind === 'conversation.item.input_audio_transcription.completed') {
      const text = String(payload.transcript || '').trim();
      if (text) this.onEvent({ type: 'user_transcript', text, final: true });
      return;
    }
    if (kind === 'input_audio_buffer.speech_started') {
      this.stopPlayback();
      this.onEvent({ type: 'speech_started' });
      return;
    }
    if (kind === 'tool_call') {
      this.onEvent({
        type: 'tool_call',
        callId: String(payload.call_id || ''),
        name: String(payload.name || ''),
        args: (payload.arguments || {}) as Record<string, unknown>,
      });
      return;
    }
    if (kind === 'tool_result') {
      this.onEvent({
        type: 'tool_result',
        callId: String(payload.call_id || ''),
        name: String(payload.name || ''),
        result: payload.result,
      });
      return;
    }
    if (kind === 'error') {
      const error = payload.error as { message?: string } | undefined;
      this.onEvent({ type: 'error', message: String(error?.message || 'conversation error') });
    }
  }

  /** Dipanggil setelah tool klien (navigate/calculator) selesai. */
  sendToolResult(callId: string, output: string): void {
    const ws = this.ws;
    if (!ws || ws.readyState !== WebSocket.OPEN || !callId) return;
    try {
      ws.send(JSON.stringify({ type: 'tool_result', call_id: callId, output }));
    } catch { /* abaikan */ }
  }

  /** Putar PCM24k dari base64; antrean dijaga agar tidak tumpang tindih. */
  play(base64: string): void {
    if (!this.playCtx) {
      try { this.playCtx = new AudioContext({ sampleRate: AUDIO_RATE }); } catch { return; }
    }
    const ctx = this.playCtx;
    if (!ctx) return;
    let pcm: Uint8Array;
    try { pcm = base64ToBytes(base64); } catch { return; }
    if (pcm.length < 2) return;
    const samples = new Float32Array(Math.floor(pcm.length / 2));
    const view = new DataView(pcm.buffer, pcm.byteOffset, pcm.byteLength);
    for (let i = 0; i < samples.length; i += 1) samples[i] = view.getInt16(i * 2, true) / 0x8000;
    const buffer = ctx.createBuffer(1, samples.length, AUDIO_RATE);
    buffer.copyToChannel(samples, 0);
    const source = ctx.createBufferSource();
    source.buffer = buffer;
    source.connect(ctx.destination);
    const at = Math.max(ctx.currentTime, this.playhead);
    source.start(at);
    this.playhead = at + buffer.duration;
    this.scheduled.push(source);
    source.onended = () => {
      this.scheduled = this.scheduled.filter((item) => item !== source);
    };
  }

  private stopPlayback(): void {
    for (const source of this.scheduled) {
      try { source.stop(); } catch { /* sudah berhenti */ }
    }
    this.scheduled = [];
    this.playhead = 0;
  }

  stop(): void {
    this.stopped = true;
    if (this.watchdog) window.clearTimeout(this.watchdog);
    this.watchdog = undefined;
    this.stopPlayback();
    try { this.processor?.disconnect(); } catch { /* noop */ }
    this.processor = null;
    try { void this.micCtx?.close(); } catch { /* noop */ }
    this.micCtx = null;
    try { void this.playCtx?.close(); } catch { /* noop */ }
    this.playCtx = null;
    try { this.ws?.close(); } catch { /* noop */ }
    this.ws = null;
    this.ready = false;
  }
}

export { bytesToBase64 };
