/**
 * Frontend catalogue for the Step 3 model wizard.
 *
 * The server owns which destinations are savable; this module only describes
 * the visual tiles, the provider destinations behind them, the endpoints shown
 * as hints and the capability flags the wizard needs to branch on. Nothing here
 * contains copy: every label is read from the onboarding dictionary so the EN
 * and ID screens stay in lockstep.
 *
 * `base_url` is a real contract field only for the two custom destinations, so
 * `isCustomDestination()` is the single authority the form uses before it even
 * renders a URL input.
 */

export type ProviderLogoId =
  | 'openai'
  | 'claude'
  | 'gemini'
  | 'opencode'
  | 'kimi'
  | 'minimax'
  | 'qwen'
  | 'deepseek'
  | 'ollama'
  | 'custom';

/** The nine visual tiles (Kimi and Other expand into segmented modes). */
export type ProviderGroupId =
  | 'openai'
  | 'claude'
  | 'gemini'
  | 'opencode'
  | 'kimi'
  | 'minimax'
  | 'qwen'
  | 'deepseek'
  | 'other';

/** The server-side `provider_id` values the wizard can send. */
export type ProviderDestinationId =
  | 'openai'
  | 'anthropic'
  | 'gemini'
  | 'opencode_go'
  | 'kimi_coding'
  | 'kimi_api'
  | 'minimax'
  | 'qwen'
  | 'deepseek'
  | 'custom_openai'
  | 'custom_anthropic'
  | 'bundled_ollama';

export type ProviderDestination = {
  id: ProviderDestinationId;
  group: ProviderGroupId;
  /** Endpoint hint. Custom destinations let the person edit this value. */
  endpoint: string;
  /** Suggested model ids; the field stays free-text. */
  models: readonly string[];
  defaultModel: string;
  /** A key is mandatory before the destination can be saved or tested. */
  requiresKey: boolean;
  /** The provider's own speech API can back Voice Call. */
  supportsVoice: boolean;
  /** `base_url` is required and editable (custom_openai / custom_anthropic). */
  isCustom: boolean;
  /** Runs inside this install; no key and no URL ever leave the browser. */
  isLocal: boolean;
  keyPlaceholder: string;
};

export type ProviderGroup = {
  id: ProviderGroupId;
  logo: ProviderLogoId;
  /** Where the person creates the key, shown as quiet technical text. */
  consoleLabel: string;
  destinations: readonly ProviderDestination[];
};

export const PROVIDER_GROUPS: readonly ProviderGroup[] = [
  {
    id: 'openai',
    logo: 'openai',
    consoleLabel: 'platform.openai.com/api-keys',
    destinations: [
      {
        id: 'openai',
        group: 'openai',
        endpoint: 'https://api.openai.com/v1',
        models: ['gpt-4o-mini', 'gpt-4.1-mini', 'gpt-4o'],
        defaultModel: 'gpt-4o-mini',
        requiresKey: true,
        supportsVoice: true,
        isCustom: false,
        isLocal: false,
        keyPlaceholder: 'sk-proj-...',
      },
    ],
  },
  {
    id: 'claude',
    logo: 'claude',
    consoleLabel: 'console.anthropic.com',
    destinations: [
      {
        id: 'anthropic',
        group: 'claude',
        endpoint: 'https://api.anthropic.com',
        models: ['claude-sonnet-4-5', 'claude-haiku-4-5', 'claude-opus-4-5'],
        defaultModel: 'claude-sonnet-4-5',
        requiresKey: true,
        supportsVoice: false,
        isCustom: false,
        isLocal: false,
        keyPlaceholder: 'sk-ant-api03-...',
      },
    ],
  },
  {
    id: 'gemini',
    logo: 'gemini',
    consoleLabel: 'aistudio.google.com/apikey',
    destinations: [
      {
        id: 'gemini',
        group: 'gemini',
        endpoint: 'https://generativelanguage.googleapis.com/v1beta/openai',
        models: ['gemini-2.5-flash', 'gemini-2.5-pro'],
        defaultModel: 'gemini-2.5-flash',
        requiresKey: true,
        supportsVoice: true,
        isCustom: false,
        isLocal: false,
        keyPlaceholder: 'AIzaSy...',
      },
    ],
  },
  {
    id: 'opencode',
    logo: 'opencode',
    consoleLabel: 'opencode.ai/console',
    destinations: [
      {
        id: 'opencode_go',
        group: 'opencode',
        endpoint: 'https://opencode.ai/zen/go/v1',
        models: ['kimi-k2.5', 'minimax-m2.5', 'qwen3-coder-plus'],
        defaultModel: 'kimi-k2.5',
        requiresKey: true,
        supportsVoice: false,
        isCustom: false,
        isLocal: false,
        keyPlaceholder: 'opencode_...',
      },
    ],
  },
  {
    id: 'kimi',
    logo: 'kimi',
    consoleLabel: 'platform.moonshot.ai',
    destinations: [
      {
        id: 'kimi_coding',
        group: 'kimi',
        endpoint: 'https://api.moonshot.ai/coding/v1',
        models: ['kimi-for-coding'],
        defaultModel: 'kimi-for-coding',
        requiresKey: true,
        supportsVoice: false,
        isCustom: false,
        isLocal: false,
        keyPlaceholder: 'sk-kimi-...',
      },
      {
        id: 'kimi_api',
        group: 'kimi',
        endpoint: 'https://api.moonshot.ai/v1',
        models: ['kimi-k2-turbo-preview'],
        defaultModel: 'kimi-k2-turbo-preview',
        requiresKey: true,
        supportsVoice: false,
        isCustom: false,
        isLocal: false,
        keyPlaceholder: 'sk-...',
      },
    ],
  },
  {
    id: 'minimax',
    logo: 'minimax',
    consoleLabel: 'platform.minimax.io',
    destinations: [
      {
        id: 'minimax',
        group: 'minimax',
        endpoint: 'https://api.minimax.io/v1',
        models: ['MiniMax-M2.5', 'MiniMax-M2.7'],
        defaultModel: 'MiniMax-M2.5',
        requiresKey: true,
        supportsVoice: false,
        isCustom: false,
        isLocal: false,
        keyPlaceholder: 'eyJhbGci...',
      },
    ],
  },
  {
    id: 'qwen',
    logo: 'qwen',
    consoleLabel: 'modelstudio.console.alibabacloud.com',
    destinations: [
      {
        id: 'qwen',
        group: 'qwen',
        endpoint: 'https://dashscope-intl.aliyuncs.com/compatible-mode/v1',
        models: ['qwen-plus', 'qwen-max', 'qwen-turbo'],
        defaultModel: 'qwen-plus',
        requiresKey: true,
        supportsVoice: true,
        isCustom: false,
        isLocal: false,
        keyPlaceholder: 'sk-...',
      },
    ],
  },
  {
    id: 'deepseek',
    logo: 'deepseek',
    consoleLabel: 'platform.deepseek.com/api_keys',
    destinations: [
      {
        id: 'deepseek',
        group: 'deepseek',
        endpoint: 'https://api.deepseek.com/v1',
        models: ['deepseek-chat', 'deepseek-reasoner'],
        defaultModel: 'deepseek-chat',
        requiresKey: true,
        supportsVoice: false,
        isCustom: false,
        isLocal: false,
        keyPlaceholder: 'sk-...',
      },
    ],
  },
  {
    id: 'other',
    logo: 'custom',
    consoleLabel: 'Custom URL / Fetch Models',
    destinations: [
      {
        id: 'custom_openai',
        group: 'other',
        endpoint: 'https://openrouter.ai/api/v1',
        models: ['openai/gpt-4o-mini', 'anthropic/claude-sonnet-4', 'meta-llama/llama-3.3-70b-instruct'],
        defaultModel: 'openai/gpt-4o-mini',
        requiresKey: false,
        supportsVoice: false,
        isCustom: true,
        isLocal: false,
        keyPlaceholder: 'sk-...',
      },
      {
        id: 'custom_anthropic',
        group: 'other',
        endpoint: 'https://api.z.ai/api/anthropic',
        models: ['claude-sonnet-4-5', 'glm-4.7', 'MiniMax-M2.5'],
        defaultModel: 'claude-sonnet-4-5',
        requiresKey: false,
        supportsVoice: false,
        isCustom: true,
        isLocal: false,
        keyPlaceholder: 'sk-ant-...',
      },
      {
        id: 'bundled_ollama',
        group: 'other',
        endpoint: 'http://ollama:11434/v1',
        models: ['llama3.2:3b', 'qwen2.5:7b', 'deepseek-r1:8b'],
        defaultModel: 'llama3.2:3b',
        requiresKey: false,
        supportsVoice: false,
        isCustom: false,
        isLocal: true,
        keyPlaceholder: '',
      },
    ],
  },
];

const GROUPS_BY_ID = new Map(PROVIDER_GROUPS.map((group) => [group.id, group]));

const DESTINATIONS: readonly ProviderDestination[] = PROVIDER_GROUPS.flatMap((group) => group.destinations);

const DESTINATIONS_BY_ID = new Map(DESTINATIONS.map((destination) => [destination.id, destination]));

export function providerGroup(groupId: ProviderGroupId): ProviderGroup {
  return GROUPS_BY_ID.get(groupId) ?? PROVIDER_GROUPS[0];
}

export function providerDestination(id: string | null | undefined): ProviderDestination | null {
  if (!id) return null;
  return DESTINATIONS_BY_ID.get(id as ProviderDestinationId) ?? null;
}

/** True only for the two destinations where `base_url` is part of the contract. */
export function isCustomDestination(id: string | null | undefined): boolean {
  return providerDestination(id)?.isCustom === true;
}

/** Only a provider's own speech API can reuse the Step 1 key for calls. */
export function supportsNativeVoice(id: string | null | undefined): boolean {
  return providerDestination(id)?.supportsVoice === true;
}

export function providerLogoSrc(logo: ProviderLogoId): string {
  return `/images/providers/${logo}.svg`;
}

/** The destination a group opens with when its tile is pressed. */
export function defaultDestination(groupId: ProviderGroupId): ProviderDestination {
  const group = providerGroup(groupId);
  return group.destinations[0];
}

export type VoiceEngineId =
  | 'local_whisper_kokoro'
  | 'openai_realtime'
  | 'gemini_live'
  | 'qwen_realtime'
  | 'minimax_tts';

export type VoiceEngine = {
  id: VoiceEngineId;
  logo: ProviderLogoId;
  architecture: 'cascade' | 'speech_to_speech';
  /** Realtime provider, or the TTS provider for the MiniMax cascade. */
  providerId: string;
  defaultModel: string;
  models: readonly string[];
  defaultVoice: string;
  voices: readonly string[];
  requiresKey: boolean;
};

/**
 * The five Voice Call engines offered when Step 1 is a text-only provider.
 * The local cascade needs no extra key; every cloud engine asks for a
 * developer speech key, never a consumer OAuth login.
 */
const QWEN_REALTIME_MODELS = [
  'qwen-audio-3.1-realtime-flash',
  'qwen-audio-3.1-realtime-plus',
  'qwen3-omni-flash-realtime',
  'qwen-omni-turbo-realtime',
  'qwen2.5-omni-7b',
] as const;

const QWEN_TTS_MODELS = [
  'qwen-audio-3.1-tts-flash',
  'qwen-audio-3.1-tts-plus',
  'qwen-audio-3.0-tts-flash',
  'qwen-audio-3.0-tts-plus',
  'qwen3-tts-flash',
] as const;

const QWEN_VOICES = ['longanlingxin_v3.1', 'Cherry', 'Serena', 'Ethan', 'Chelsie'] as const;

export const VOICE_ENGINES: readonly VoiceEngine[] = [
  {
    id: 'local_whisper_kokoro',
    logo: 'ollama',
    architecture: 'cascade',
    providerId: 'bundled_kokoro',
    defaultModel: 'whisper-large-v3-turbo + kokoro-82m',
    models: ['whisper-large-v3-turbo + kokoro-82m'],
    defaultVoice: 'af_heart',
    voices: ['af_heart'],
    requiresKey: false,
  },
  {
    id: 'openai_realtime',
    logo: 'openai',
    architecture: 'speech_to_speech',
    providerId: 'openai_realtime',
    defaultModel: 'gpt-4o-realtime-preview',
    models: ['gpt-4o-realtime-preview', 'gpt-4o-mini-realtime-preview', 'gpt-realtime'],
    defaultVoice: 'alloy',
    voices: ['alloy', 'ash', 'ballad', 'coral', 'echo', 'sage', 'shimmer', 'verse'],
    requiresKey: true,
  },
  {
    id: 'gemini_live',
    logo: 'gemini',
    architecture: 'speech_to_speech',
    providerId: 'gemini_live',
    defaultModel: 'gemini-2.0-flash-live-001',
    models: ['gemini-2.0-flash-live-001', 'gemini-live-2.5-flash-preview'],
    defaultVoice: 'Puck',
    voices: ['Puck', 'Charon', 'Kore', 'Fenrir', 'Aoede'],
    requiresKey: true,
  },
  {
    id: 'qwen_realtime',
    logo: 'qwen',
    architecture: 'speech_to_speech',
    providerId: 'qwen_realtime',
    defaultModel: 'qwen-audio-3.1-realtime-flash',
    models: QWEN_REALTIME_MODELS,
    defaultVoice: 'longanlingxin_v3.1',
    voices: QWEN_VOICES,
    requiresKey: true,
  },
  {
    id: 'minimax_tts',
    logo: 'minimax',
    architecture: 'cascade',
    providerId: 'minimax_tts',
    defaultModel: 'speech-2.8-hd',
    models: ['speech-2.8-hd', 'speech-2.8-turbo', 'speech-02-hd', 'speech-02-turbo'],
    defaultVoice: 'English_expressive_narrator',
    voices: ['English_expressive_narrator', 'Calm_Woman', 'Friendly_Person'],
    requiresKey: true,
  },
];

export function voiceEngine(id: string | null | undefined): VoiceEngine {
  return VOICE_ENGINES.find((engine) => engine.id === id) ?? VOICE_ENGINES[0];
}

export type NativeVoiceProviderId = 'openai' | 'gemini' | 'qwen';

export type NativeVoiceSpec = {
  providerId: string;
  defaultModel: string;
  models: readonly string[];
  defaultVoice: string;
  voices: readonly string[];
  cascade: {
    sttProviderId: string;
    sttDefaultModel: string;
    sttModels: readonly string[];
    ttsProviderId: string;
    ttsDefaultModel: string;
    ttsModels: readonly string[];
    defaultVoice: string;
    voices: readonly string[];
  };
};

/** Realtime & cascade speech presets when Step 1 itself can speak (OpenAI/Gemini/Qwen). */
export const NATIVE_VOICE: Record<NativeVoiceProviderId, NativeVoiceSpec> = {
  openai: {
    providerId: 'openai_realtime',
    defaultModel: 'gpt-4o-realtime-preview',
    models: ['gpt-4o-realtime-preview', 'gpt-4o-mini-realtime-preview', 'gpt-realtime'],
    defaultVoice: 'alloy',
    voices: ['alloy', 'ash', 'ballad', 'coral', 'echo', 'sage', 'shimmer', 'verse'],
    cascade: {
      sttProviderId: 'openai_stt',
      sttDefaultModel: 'whisper-1',
      sttModels: ['whisper-1', 'gpt-4o-transcribe', 'gpt-4o-mini-transcribe'],
      ttsProviderId: 'openai_tts',
      ttsDefaultModel: 'gpt-4o-mini-tts',
      ttsModels: ['gpt-4o-mini-tts', 'tts-1', 'tts-1-hd'],
      defaultVoice: 'alloy',
      voices: ['alloy', 'ash', 'ballad', 'coral', 'echo', 'sage', 'shimmer', 'verse'],
    },
  },
  gemini: {
    providerId: 'gemini_live',
    defaultModel: 'gemini-2.0-flash-live-001',
    models: ['gemini-2.0-flash-live-001', 'gemini-live-2.5-flash-preview'],
    defaultVoice: 'Puck',
    voices: ['Puck', 'Charon', 'Kore', 'Fenrir', 'Aoede'],
    cascade: {
      sttProviderId: 'gemini_stt',
      sttDefaultModel: 'gemini-2.5-flash',
      sttModels: ['gemini-2.5-flash', 'gemini-2.5-pro'],
      ttsProviderId: 'bundled_kokoro',
      ttsDefaultModel: 'kokoro-82m',
      ttsModels: ['kokoro-82m'],
      defaultVoice: 'af_heart',
      voices: ['af_heart', 'af_bella', 'am_adam'],
    },
  },
  qwen: {
    providerId: 'qwen_realtime',
    defaultModel: 'qwen-audio-3.1-realtime-flash',
    models: QWEN_REALTIME_MODELS,
    defaultVoice: 'longanlingxin_v3.1',
    voices: QWEN_VOICES,
    cascade: {
      sttProviderId: 'bundled_whisper',
      sttDefaultModel: 'whisper-large-v3-turbo',
      sttModels: ['whisper-large-v3-turbo', 'whisper-1'],
      ttsProviderId: 'qwen_tts',
      ttsDefaultModel: 'qwen-audio-3.1-tts-flash',
      ttsModels: QWEN_TTS_MODELS,
      defaultVoice: 'longanlingxin_v3.1',
      voices: QWEN_VOICES,
    },
  },
};

const VOICE_ROLE_MATCHERS: Record<'realtime' | 'stt' | 'tts', RegExp> = {
  realtime: /(omni|realtime|live|audio|voice|native-audio)/i,
  stt: /(whisper|transcribe|asr|audio|omni|flash)/i,
  tts: /(tts|speech|audio|voice)/i,
};

/**
 * Put live vendor models matching a voice role first, then other live IDs
 * followed by curated defaults not returned directly by REST `/models`.
 */
export function orderVoiceCatalogModels(
  liveModels: readonly string[],
  curated: readonly string[],
  role: 'realtime' | 'stt' | 'tts',
): string[] {
  const matcher = VOICE_ROLE_MATCHERS[role];
  const preferred: string[] = [];
  const otherLive: string[] = [];
  const seen = new Set<string>();
  for (const raw of liveModels) {
    const id = raw.trim();
    if (!id || seen.has(id)) continue;
    seen.add(id);
    if (matcher.test(id)) preferred.push(id);
    else otherLive.push(id);
  }
  const combined = [...preferred, ...otherLive];
  for (const raw of curated) {
    const id = raw.trim();
    if (!id || seen.has(id)) continue;
    seen.add(id);
    combined.push(id);
  }
  return combined;
}

/** The zero-extra-key cascade: bundled Whisper + bundled Kokoro + the chat LLM. */
export const LOCAL_CASCADE = {
  sttProviderId: 'bundled_whisper',
  sttModel: 'whisper-large-v3-turbo',
  ttsProviderId: 'bundled_kokoro',
  ttsModel: 'kokoro-82m',
  ttsVoice: 'af_heart',
} as const;
