import { apiFetch } from '@/lib/api';

/**
 * Multi-role voice credential contract (Stage 3 of /start).
 *
 * The server owns the allow-list of speech providers; this module can only
 * send the ids it lists, a bounded model/voice name and (when a preset needs
 * one) the key. Keys live in React component state for the one request and are
 * never written to storage, a URL or a cookie.
 *
 * Two roles share one endpoint:
 * - `voice_note`: WhatsApp voice notes (STT → LLM → TTS).
 * - `voice_call`: WhatsApp/browser/SIP calls, either a cascade
 *   (STT → LLM → TTS) or realtime speech-to-speech.
 *
 * `transport_ready` is the server's own statement that live call media works.
 * Until it is true the UI must say so; saved credentials are not live calls.
 */

export type SpeechPreset = {
  id: string;
  requires_key: boolean;
  default_model: string;
  default_voice?: string;
  is_local: boolean;
};

export type VoicePresets = {
  stt: SpeechPreset[];
  tts: SpeechPreset[];
  realtime: SpeechPreset[];
  llm: SpeechPreset[];
};

export type VoiceStageStatus = {
  provider_id: string;
  model: string;
  key_saved: boolean;
  key_hint: string;
};

export type VoiceTtsStatus = VoiceStageStatus & { voice: string };

export type VoiceLlmStatus = {
  llm_mode: 'use_chat_model' | 'custom';
  llm_provider_id: string;
  llm_model: string;
  llm_key_saved: boolean;
  llm_key_hint: string;
};

export type VoiceNoteStatus = VoiceLlmStatus & {
  configured: boolean;
  active: boolean;
  stt: VoiceStageStatus;
  tts: VoiceTtsStatus;
  updated_at: string | null;
};

export type VoiceCallStatus = {
  configured: boolean;
  architecture: 'cascade' | 'speech_to_speech';
  whatsapp_call_enabled: boolean;
  voice_call_enabled: boolean;
  transport_ready: boolean;
  media_bridge: string;
  blocker: string | null;
  realtime: VoiceTtsStatus;
  cascade: VoiceLlmStatus & {
    stt_provider_id: string;
    stt_model: string;
    stt_key_saved: boolean;
    stt_key_hint: string;
    tts_provider_id: string;
    tts_model: string;
    tts_voice: string;
    tts_key_saved: boolean;
    tts_key_hint: string;
  };
  updated_at: string | null;
};

export type VoiceStatus = {
  voice_note: VoiceNoteStatus;
  voice_call: VoiceCallStatus;
  presets: VoicePresets;
  storage_ready: boolean;
};

export type VoiceNotePayload = {
  role: 'voice_note';
  voice_note_enabled: boolean;
  stt_provider_id: string;
  stt_model: string;
  stt_api_key?: string;
  tts_provider_id: string;
  tts_model: string;
  tts_voice?: string;
  tts_api_key?: string;
  llm_mode: 'use_chat_model' | 'custom';
  llm_provider_id?: string;
  llm_model?: string;
  llm_api_key?: string;
};

export type VoiceCallPayload = {
  role: 'voice_call';
  architecture: 'cascade' | 'speech_to_speech';
  whatsapp_call_enabled: boolean;
  voice_call_enabled: boolean;
  realtime_provider_id?: string;
  realtime_model?: string;
  realtime_voice?: string;
  realtime_api_key?: string;
  llm_mode?: 'use_chat_model' | 'custom';
  llm_provider_id?: string;
  llm_model?: string;
  llm_api_key?: string;
  stt_provider_id?: string;
  stt_model?: string;
  stt_api_key?: string;
  tts_provider_id?: string;
  tts_model?: string;
  tts_voice?: string;
  tts_api_key?: string;
};

/**
 * The bundled local speech stack the contract documents. The server still owns
 * the live list; this copy only keeps the form renderable while `/status` is
 * loading, unreachable or unreadable, so the section never disappears.
 */
export const FALLBACK_VOICE_PRESETS: VoicePresets = {
  stt: [
    { id: 'bundled_whisper', requires_key: false, default_model: 'whisper-large-v3-turbo', is_local: true },
    { id: 'openai_stt', requires_key: true, default_model: 'whisper-1', is_local: false },
    { id: 'gemini_stt', requires_key: true, default_model: 'gemini-2.5-flash', is_local: false },
  ],
  tts: [
    { id: 'bundled_kokoro', requires_key: false, default_model: 'kokoro-82m', default_voice: 'af_heart', is_local: true },
    { id: 'openai_tts', requires_key: true, default_model: 'gpt-4o-mini-tts', default_voice: 'alloy', is_local: false },
    { id: 'qwen_tts', requires_key: true, default_model: 'qwen-audio-3.1-tts-plus', default_voice: 'longanlingxin_v3.1', is_local: false },
    { id: 'minimax_tts', requires_key: true, default_model: 'speech-2.8-turbo', default_voice: 'Wise_Woman', is_local: false },
  ],
  realtime: [
    { id: 'openai_realtime', requires_key: true, default_model: 'gpt-4o-realtime-preview', default_voice: 'alloy', is_local: false },
    { id: 'gemini_live', requires_key: true, default_model: 'gemini-live-2.5-flash-preview', default_voice: 'Puck', is_local: false },
    { id: 'qwen_realtime', requires_key: true, default_model: 'qwen-audio-3.1-realtime-flash', default_voice: 'longanlingxin_v3.1', is_local: false },
  ],
  // Every chat destination can also answer in the voice cascade; the server
  // still owns the live list and rejects a provider it does not implement.
  llm: [
    { id: 'bundled_ollama', requires_key: false, default_model: 'llama3.2', is_local: true },
    { id: 'openai', requires_key: true, default_model: 'gpt-4o-mini', is_local: false },
    { id: 'anthropic', requires_key: true, default_model: 'claude-3-5-haiku-latest', is_local: false },
    { id: 'gemini', requires_key: true, default_model: 'gemini-2.5-flash', is_local: false },
    { id: 'opencode_go', requires_key: true, default_model: 'kimi-k2.5', is_local: false },
    { id: 'kimi_coding', requires_key: true, default_model: 'kimi-for-coding', is_local: false },
    { id: 'kimi_api', requires_key: true, default_model: 'kimi-k2-turbo-preview', is_local: false },
    { id: 'minimax', requires_key: true, default_model: 'MiniMax-M2.5', is_local: false },
    { id: 'qwen', requires_key: true, default_model: 'qwen-plus', is_local: false },
    { id: 'deepseek', requires_key: true, default_model: 'deepseek-chat', is_local: false },
    { id: 'custom_openai', requires_key: false, default_model: '', is_local: false },
    { id: 'custom_anthropic', requires_key: false, default_model: '', is_local: false },
  ],
};

const emptyStage = (): VoiceStageStatus => ({ provider_id: '', model: '', key_saved: false, key_hint: '' });

const emptyTts = (): VoiceTtsStatus => ({ ...emptyStage(), voice: '' });

/** A safe shape to render before the first read and after a failed one. */
export function emptyVoiceStatus(): VoiceStatus {
  return {
    voice_note: {
      configured: false,
      active: false,
      stt: emptyStage(),
      tts: emptyTts(),
      llm_mode: 'use_chat_model',
      llm_provider_id: '',
      llm_model: '',
      llm_key_saved: false,
      llm_key_hint: '',
      updated_at: null,
    },
    voice_call: {
      configured: false,
      architecture: 'cascade',
      whatsapp_call_enabled: false,
      voice_call_enabled: false,
      transport_ready: false,
      media_bridge: '',
      blocker: null,
      realtime: emptyTts(),
      cascade: {
        llm_mode: 'use_chat_model',
        llm_provider_id: '',
        llm_model: '',
        llm_key_saved: false,
        llm_key_hint: '',
        stt_provider_id: '',
        stt_model: '',
        stt_key_saved: false,
        stt_key_hint: '',
        tts_provider_id: '',
        tts_model: '',
        tts_voice: '',
        tts_key_saved: false,
        tts_key_hint: '',
      },
      updated_at: null,
    },
    presets: FALLBACK_VOICE_PRESETS,
    storage_ready: true,
  };
}

const opts = { cache: 'no-store' as const };

export function fetchVoiceStatus(): Promise<VoiceStatus> {
  return apiFetch<VoiceStatus>('/api/model/voice/status', opts);
}

export function saveVoiceNote(payload: VoiceNotePayload): Promise<VoiceStatus> {
  return apiFetch<VoiceStatus>('/api/model/voice/save', {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export function saveVoiceCall(payload: VoiceCallPayload): Promise<VoiceStatus> {
  return apiFetch<VoiceStatus>('/api/model/voice/save', {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

/** Keep the server's live preset list, falling back per role when it is empty. */
export function withVoicePresetFallback(status: VoiceStatus | null): VoiceStatus {
  const base = status ?? emptyVoiceStatus();
  const presets = base.presets ?? FALLBACK_VOICE_PRESETS;
  return {
    ...base,
    presets: {
      stt: presets.stt?.length ? presets.stt : FALLBACK_VOICE_PRESETS.stt,
      tts: presets.tts?.length ? presets.tts : FALLBACK_VOICE_PRESETS.tts,
      realtime: presets.realtime?.length ? presets.realtime : FALLBACK_VOICE_PRESETS.realtime,
      llm: presets.llm?.length ? presets.llm : FALLBACK_VOICE_PRESETS.llm,
    },
  };
}

/** The honest state of WhatsApp voice notes, derived from what the server says. */
export function voiceNoteState(status: VoiceNoteStatus | null | undefined): 'active' | 'ready' | 'off' {
  if (!status) return 'off';
  if (status.active) return 'active';
  return status.configured ? 'ready' : 'off';
}

/** Live call media is the server's claim, never inferred from saved keys. */
export function isCallTransportReady(status: VoiceCallStatus | null | undefined): boolean {
  return Boolean(status?.transport_ready);
}

export function findSpeechPreset(presets: SpeechPreset[], id: string): SpeechPreset | null {
  return presets.find((preset) => preset.id === id) ?? null;
}

/** Provider ids are machine names; this only turns the slug into a readable label. */
export function voicePresetLabel(id: string): string {
  if (!id) return '';
  const known: Record<string, string> = {
    bundled_whisper: 'Whisper (bundled)',
    bundled_kokoro: 'Kokoro (bundled)',
    bundled_ollama: 'Ollama (bundled)',
    openai_stt: 'OpenAI STT',
    openai_tts: 'OpenAI TTS',
    openai_realtime: 'OpenAI Realtime',
    gemini_stt: 'Gemini STT',
    qwen_tts: 'Qwen TTS',
    qwen_realtime: 'Qwen Realtime',
    gemini_live: 'Gemini Live',
    minimax_tts: 'MiniMax Speech',
    custom_openai: 'Custom (OpenAI-compatible)',
    custom_anthropic: 'Custom (Anthropic-compatible)',
  };
  return known[id] ?? id.replace(/[_-]+/g, ' ').replace(/\b\w/g, (char) => char.toUpperCase());
}
