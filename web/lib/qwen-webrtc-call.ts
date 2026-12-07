/**
 * Transport demo Qwen-Audio 3.1 Realtime via WebRTC (D-24 Adendum 7 Des 2026).
 *
 * Browser ↔ Bailian: audio lewat track RTP, event lewat DataChannel. API key
 * tetap di server: offer SDP dikirim ke `/api/demo/qwen/webrtc/sdp` (proxy),
 * tool server dieksekusi lewat `/api/demo/qwen/webrtc/tool`.
 *
 * Alur sesuai dokumen Bailian: buat offer + DataChannel → tukar SDP → tunggu
 * `session.created` → kirim `session.update` → setelah `session.updated` baru
 * pasang track mikrofon (media gating).
 */

import { getApiBase } from '@/lib/env';
import { getTurnstileToken } from '@/lib/turnstile';
import { QwenFallbackError } from '@/lib/qwen-demo-call';
import type { QwenDemoEvent } from '@/lib/qwen-demo-call';

const READY_TIMEOUT_MS = 15_000;
const ICE_TIMEOUT_MS = 12_000;
const SERVER_TOOLS = new Set(['preview_ticket', 'search_business_info', 'escalate', 'fill_calculator']);
const CLIENT_TOOLS = new Set(['navigate_browser']);

type WebRTCConfig = {
  model: string;
  voice: string;
  instructions: string;
  language?: string;
  greeting_seed?: string;
  tools: Array<Record<string, unknown>>;
  turn_detection: Record<string, unknown>;
  greeting?: string;
};

function normalizeSdp(value: string): string {
  const normalized = value.trim().replace(/\r?\n/g, '\r\n');
  return normalized.endsWith('\r\n') ? normalized : `${normalized}\r\n`;
}

function parseArgs(raw: unknown): Record<string, unknown> {
  if (raw && typeof raw === 'object' && !Array.isArray(raw)) {
    return raw as Record<string, unknown>;
  }
  if (typeof raw === 'string') {
    try {
      const parsed: unknown = JSON.parse(raw);
      if (parsed && typeof parsed === 'object' && !Array.isArray(parsed)) {
        return parsed as Record<string, unknown>;
      }
    } catch {
      // argumen bukan JSON; model menerima hasil kosong
    }
  }
  return {};
}

function readFunctionCall(payload: Record<string, unknown>): { name: string; callId: string; args: Record<string, unknown> } | null {
  if (payload.type === 'response.function_call_arguments.done') {
    return {
      name: String(payload.name || ''),
      callId: String(payload.call_id || ''),
      args: parseArgs(payload.arguments),
    };
  }
  if (payload.type === 'response.output_item.done') {
    const item = payload.item;
    if (item && typeof item === 'object' && (item as Record<string, unknown>).type === 'function_call') {
      const row = item as Record<string, unknown>;
      return {
        name: String(row.name || ''),
        callId: String(row.call_id || ''),
        args: parseArgs(row.arguments),
      };
    }
  }
  return null;
}

export class QwenWebRTCCall {
  private pc: RTCPeerConnection | null = null;
  private channels = new Set<RTCDataChannel>();
  private eventChannel: RTCDataChannel | null = null;
  private sender: RTCRtpSender | null = null;
  private audioEl: HTMLAudioElement | null = null;
  private levelCtx: AudioContext | null = null;
  private levelRaf: number | undefined;
  private remoteStream: MediaStream | null = null;
  private token = '';
  private config: WebRTCConfig | null = null;
  private pendingTrack: MediaStreamTrack | null = null;
  private handledCalls = new Set<string>();
  private ready = false;
  private stopped = false;
  private sessionCreated = false;
  private updateSent = false;
  private agentText = '';
  private greetingSent = false;
  private watchdog: number | undefined;
  private resolveReady: (() => void) | null = null;
  private rejectReady: ((error: Error) => void) | null = null;

  constructor(
    private readonly onEvent: (event: QwenDemoEvent) => void,
    private readonly onAgentLevel?: (level: number) => void,
  ) {}

  async start(stream: MediaStream | null, opts: { locale?: string; context?: string; surface?: string }): Promise<void> {
    this.pendingTrack = stream?.getAudioTracks()[0] ?? null;
    this.token = await this.fetchToken(opts);
    this.config = await this.fetchConfig(opts);

    const readyPromise = new Promise<void>((resolve, reject) => {
      this.resolveReady = resolve;
      this.rejectReady = reject;
      this.watchdog = window.setTimeout(
        () => this.fail(new QwenFallbackError('qwen_webrtc_ready_timeout')),
        READY_TIMEOUT_MS,
      );
    });

    try {
      await this.connect();
    } catch (error) {
      this.fail(error instanceof Error ? error : new QwenFallbackError('qwen_webrtc_failed'));
    }
    await readyPromise;
  }

  private async fetchToken(opts: { locale?: string; context?: string; surface?: string }): Promise<string> {
    let turnstile = '';
    try { turnstile = (await getTurnstileToken()) || ''; } catch { /* server memutuskan */ }
    const response = await fetch(`${getApiBase()}/api/demo/qwen/token`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        transport: 'webrtc',
        turnstile_token: turnstile || undefined,
        locale: opts.locale || 'id',
        context: opts.context || 'hero',
        surface: opts.surface || 'hero',
      }),
    });
    if (!response.ok) throw new QwenFallbackError(`qwen_token_${response.status}`);
    const body = await response.json().catch(() => null) as { token?: string; transport?: string } | null;
    if (!body?.token) throw new QwenFallbackError('qwen_token_missing');
    if (body.transport && body.transport !== 'webrtc') throw new QwenFallbackError('qwen_webrtc_not_enabled');
    return body.token;
  }

  private async fetchConfig(opts: { locale?: string; context?: string; surface?: string }): Promise<WebRTCConfig> {
    const response = await fetch(`${getApiBase()}/api/demo/qwen/webrtc/config`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-Demo-Token': this.token },
      body: JSON.stringify({ locale: opts.locale || 'id', context: opts.context || 'hero' }),
    });
    if (!response.ok) throw new QwenFallbackError(`qwen_webrtc_config_${response.status}`);
    const body = await response.json().catch(() => null) as WebRTCConfig | null;
    if (!body?.instructions) throw new QwenFallbackError('qwen_webrtc_config_missing');
    return body;
  }

  private async connect(): Promise<void> {
    const pc = new RTCPeerConnection({ iceServers: [] });
    this.pc = pc;
    this.remoteStream = new MediaStream();
    this.audioEl = document.createElement('audio');
    this.audioEl.autoplay = true;
    this.audioEl.setAttribute('playsinline', 'true');
    this.audioEl.style.display = 'none';
    document.body.appendChild(this.audioEl);

    pc.ontrack = (event) => {
      const track = event.track;
      if (track.kind !== 'audio' || !this.remoteStream || !this.audioEl) return;
      this.remoteStream.addTrack(track);
      this.audioEl.srcObject = this.remoteStream;
      void this.audioEl.play().catch(() => { /* autoplay diblokir; hook memutar via UI */ });
      this.startLevelMeter();
    };
    pc.onconnectionstatechange = () => {
      if (!this.pc) return;
      const state = this.pc.connectionState;
      if (state === 'failed' || state === 'closed' || state === 'disconnected') {
        if (!this.ready) this.fail(new QwenFallbackError('qwen_webrtc_disconnected'));
        else if (!this.stopped) this.onEvent({ type: 'closed' });
      }
    };
    pc.ondatachannel = (event) => this.bindChannel(event.channel);

    const transceiver = pc.addTransceiver('audio', { direction: 'sendrecv' });
    this.sender = transceiver.sender;
    this.bindChannel(pc.createDataChannel('oai-events'));

    const offer = await pc.createOffer();
    await pc.setLocalDescription(offer);
    await this.waitForIce(pc);
    const localSdp = pc.localDescription?.sdp;
    if (!localSdp) throw new QwenFallbackError('qwen_webrtc_offer_missing');

    const response = await fetch(`${getApiBase()}/api/demo/qwen/webrtc/sdp`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/sdp', 'X-Demo-Token': this.token },
      body: localSdp,
    });
    if (!response.ok) throw new QwenFallbackError(`qwen_webrtc_sdp_${response.status}`);
    const answer = await response.text();
    if (!answer.trim()) throw new QwenFallbackError('qwen_webrtc_answer_empty');
    await pc.setRemoteDescription({ type: 'answer', sdp: normalizeSdp(answer) });
  }

  private waitForIce(pc: RTCPeerConnection): Promise<void> {
    return new Promise((resolve, reject) => {
      const timer = window.setTimeout(() => {
        pc.removeEventListener('icegatheringstatechange', check);
        reject(new QwenFallbackError('qwen_webrtc_ice_timeout'));
      }, ICE_TIMEOUT_MS);
      const finish = () => {
        window.clearTimeout(timer);
        pc.removeEventListener('icegatheringstatechange', check);
        resolve();
      };
      const check = () => {
        if (pc.iceGatheringState === 'complete') finish();
      };
      pc.addEventListener('icegatheringstatechange', check);
      check();
    });
  }

  /** Level audio remote untuk caption bertiming dan orb; bukan pemutaran kedua. */
  private startLevelMeter(): void {
    if (!this.remoteStream || !this.onAgentLevel || this.levelCtx) return;
    try {
      const ctx = new AudioContext();
      void ctx.resume().catch(() => {});
      const source = ctx.createMediaStreamSource(this.remoteStream);
      const analyser = ctx.createAnalyser();
      analyser.fftSize = 256;
      source.connect(analyser);
      const data = new Uint8Array(analyser.fftSize);
      const tick = () => {
        if (this.stopped) return;
        analyser.getByteTimeDomainData(data);
        let peak = 0;
        for (let i = 0; i < data.length; i += 4) {
          peak = Math.max(peak, Math.abs(data[i] - 128) / 128);
        }
        this.onAgentLevel?.(peak);
        this.levelRaf = requestAnimationFrame(tick);
      };
      this.levelCtx = ctx;
      this.levelRaf = requestAnimationFrame(tick);
    } catch {
      // Analyser gagal: caption memakai fallback status final.
    }
  }

  private bindChannel(channel: RTCDataChannel): void {
    this.channels.add(channel);
    channel.onopen = () => this.maybeSendUpdate(channel);
    channel.onmessage = (event) => {
      let payload: Record<string, unknown>;
      try {
        payload = JSON.parse(String(event.data)) as Record<string, unknown>;
      } catch {
        return;
      }
      this.handleProviderEvent(payload, channel);
    };
    channel.onclose = () => {
      this.channels.delete(channel);
      if (!this.stopped && !this.ready) this.fail(new QwenFallbackError('qwen_webrtc_channel_closed'));
    };
  }

  private maybeSendUpdate(channel: RTCDataChannel): void {
    if (!this.sessionCreated || this.updateSent || this.stopped || !this.config) return;
    if (channel.readyState !== 'open') return;
    this.eventChannel = channel;
    const session: Record<string, unknown> = {
      modalities: ['text', 'audio'],
      voice: this.config.voice,
      instructions: this.config.instructions,
      input_audio_format: 'pcm',
      output_audio_format: 'pcm',
      turn_detection: this.config.turn_detection,
      tools: this.config.tools,
    };
    if (this.config.language) {
      session.input_audio_transcription = { language: this.config.language };
      session.output_audio = { language: this.config.language };
    }
    channel.send(JSON.stringify({
      event_id: `event_${Date.now()}`,
      type: 'session.update',
      session,
    }));
    this.updateSent = true;
  }

  private handleProviderEvent(payload: Record<string, unknown>, channel: RTCDataChannel): void {
    if (this.stopped) return;
    const kind = String(payload.type || '');
    if (kind === 'session.created') {
      this.sessionCreated = true;
      this.eventChannel = channel;
      this.maybeSendUpdate(channel);
      return;
    }
    if (kind === 'session.updated') {
      if (this.ready) return;
      void this.activate();
      return;
    }
    if (kind === 'error') {
      const error = payload.error as { message?: string } | undefined;
      if (!this.ready) this.fail(new QwenFallbackError('qwen_webrtc_provider_error'));
      else this.onEvent({ type: 'error', message: String(error?.message || 'conversation error') });
      return;
    }
    if (kind === 'response.created') {
      // Satu respons = satu giliran agen; delta transcript provider bersifat
      // potongan (bukan kumulatif), jadi akumulasikan sebelum dikirim ke UI.
      this.agentText = '';
      return;
    }
    const call = readFunctionCall(payload);
    if (call) {
      this.handleFunctionCall(call.name, call.callId, call.args);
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
      this.onEvent({ type: 'speech_started' });
    }
  }

  private async activate(): Promise<void> {
    if (this.ready || this.stopped) return;
    if (!this.greetingSent && this.config?.greeting) {
      // Turn pertama: minta model menyapa sebelum mikrofon dipasang.
      // Qwen-Audio 3.1 menolak response.create tanpa pesan user, jadi seed satu
      // giliran teks dulu (no-op untuk Omni 3.8).
      this.greetingSent = true;
      try {
        this.eventChannel?.send(JSON.stringify({
          type: 'conversation.item.create',
          item: {
            type: 'message',
            role: 'user',
            content: [{ type: 'input_text', text: this.config.greeting_seed || 'Halo' }],
          },
        }));
        this.eventChannel?.send(JSON.stringify({
          type: 'response.create',
          response: {
            instructions: `Ucapkan persis kalimat berikut tanpa menambah apa pun: "${this.config.greeting}"`,
            modalities: ['text', 'audio'],
          },
        }));
      } catch {
        // greeting gagal dikirim; sesi tetap bisa menunggu input user
      }
    }
    // Jangan tunggu replaceTrack: pada sebagian browser promise-nya baru
    // selesai setelah negosiasi berikutnya, dan status "Terhubung" tidak boleh
    // tertahan oleh itu. Track tetap terpasang saat promise selesai.
    void this.sender?.replaceTrack(this.pendingTrack).catch(() => {
      // Track gagal dipasang: sesi tetap bisa menerima audio (recv-only).
    });
    this.ready = true;
    if (this.watchdog) window.clearTimeout(this.watchdog);
    this.watchdog = undefined;
    this.onEvent({ type: 'ready', model: this.config?.model || '', voice: this.config?.voice || '' });
    this.resolveReady?.();
    this.resolveReady = null;
    this.rejectReady = null;
  }

  private fail(error: Error): void {
    if (this.ready || this.stopped) return;
    if (this.watchdog) window.clearTimeout(this.watchdog);
    this.watchdog = undefined;
    this.rejectReady?.(error);
    this.resolveReady = null;
    this.rejectReady = null;
    this.stop();
  }

  private handleFunctionCall(name: string, callId: string, args: Record<string, unknown>): void {
    if (!callId || this.handledCalls.has(callId)) return;
    this.handledCalls.add(callId);
    if (SERVER_TOOLS.has(name)) {
      void this.runServerTool(name, callId, args);
      return;
    }
    if (CLIENT_TOOLS.has(name)) {
      this.onEvent({ type: 'tool_call', callId, name, args });
      return;
    }
    this.sendFunctionOutput(callId, JSON.stringify({ ok: false, error: `tool tidak didukung: ${name}` }));
  }

  private async runServerTool(name: string, callId: string, args: Record<string, unknown>): Promise<void> {
    try {
      const response = await fetch(`${getApiBase()}/api/demo/qwen/webrtc/tool`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-Demo-Token': this.token },
        body: JSON.stringify({ name, arguments: args }),
      });
      const body = await response.json().catch(() => null) as { result?: unknown; error?: string } | null;
      if (!response.ok || !body) {
        this.sendFunctionOutput(callId, JSON.stringify({ ok: false, error: body?.error || 'tool_failed' }));
        return;
      }
      this.onEvent({ type: 'tool_result', callId, name, result: body.result });
      this.sendFunctionOutput(callId, JSON.stringify(body.result));
    } catch {
      this.sendFunctionOutput(callId, JSON.stringify({ ok: false, error: 'tool_unreachable' }));
    }
  }

  private sendFunctionOutput(callId: string, output: string): void {
    const channel = this.eventChannel;
    if (!channel || channel.readyState !== 'open') return;
    try {
      channel.send(JSON.stringify({
        type: 'conversation.item.create',
        item: { type: 'function_call_output', call_id: callId, output },
      }));
      channel.send(JSON.stringify({ type: 'response.create' }));
    } catch {
      // channel menutup di tengah; event berikutnya tidak dikirim
    }
  }

  /** Dipanggil setelah tool klien (navigate/calculator) selesai. */
  sendToolResult(callId: string, output: string): void {
    if (!callId) return;
    this.sendFunctionOutput(callId, output);
  }

  /** WebRTC memutar audio lewat elemen <audio>; method ini kompatibilitas interface. */
  play(_base64: string): void {}

  stop(): void {
    this.stopped = true;
    this.ready = false;
    if (this.watchdog) window.clearTimeout(this.watchdog);
    this.watchdog = undefined;
    this.resolveReady = null;
    this.rejectReady = null;
    for (const channel of this.channels) {
      try { channel.close(); } catch { /* noop */ }
    }
    this.channels.clear();
    this.eventChannel = null;
    try { this.pc?.close(); } catch { /* noop */ }
    this.pc = null;
    this.sender = null;
    if (this.audioEl) {
      try { this.audioEl.pause(); } catch { /* noop */ }
      this.audioEl.srcObject = null;
      this.audioEl.remove();
    }
    this.audioEl = null;
    this.remoteStream = null;
    this.token = '';
    if (this.levelRaf !== undefined) cancelAnimationFrame(this.levelRaf);
    this.levelRaf = undefined;
    try { void this.levelCtx?.close(); } catch { /* noop */ }
    this.levelCtx = null;
  }
}
