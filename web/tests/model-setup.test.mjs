/**
 * Optional in-app AI model setup: contract, copy parity and the first-run page.
 *
 * The page is rendered to static markup with stubbed hooks; no network call is
 * made and no browser storage is touched. The library is exercised through its
 * real source with a fake `apiFetch`, so a request can never smuggle a URL or a
 * header from the browser.
 *
 * Run: cd web && node --test tests/*.test.mjs
 */
import assert from 'node:assert/strict';
import { existsSync, readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import path from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';

const require = createRequire(import.meta.url);
const ts = require('typescript');
const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');

function load(relative, imports = {}) {
  const filename = path.join(ROOT, relative);
  const source = readFileSync(filename, 'utf8');
  const { outputText } = ts.transpileModule(source, {
    compilerOptions: { module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX, target: ts.ScriptTarget.ES2022 },
  });
  const evaluated = { exports: {} };
  Function('module', 'exports', 'require', outputText)(evaluated, evaluated.exports, (id) => {
    if (id in imports) return imports[id];
    if (id.startsWith('.')) {
      const target = path.resolve(path.dirname(filename), id);
      const resolved = existsSync(target) ? target : `${target}.ts`;
      return load(path.relative(ROOT, resolved), imports);
    }
    return require(id);
  });
  return evaluated.exports;
}

class ApiError extends Error {
  constructor(status, message, detail = '') {
    super(message);
    this.status = status;
    this.detail = detail;
    this.name = 'ApiError';
  }
}

const calls = [];
const api = {
  ApiError,
  apiFetch: async (pathname, opts = {}) => {
    calls.push({ pathname, opts });
    return { ok: true, state: 'verified', presets: [] };
  },
};

const setup = load('lib/model/setup.ts', { '@/lib/api': api });

const en = load('lib/i18n/dictionaries/onboarding.en.ts').onboardingEn;
const id = load('lib/i18n/dictionaries/onboarding.id.ts').onboardingId;

// ---------------------------------------------------------------------------
// Request contract
// ---------------------------------------------------------------------------

test('status reads the owner route with no-store and an explicit refresh', async () => {
  calls.length = 0;
  await setup.fetchModelStatus();
  await setup.fetchModelStatus(true);
  assert.deepEqual(calls.map((call) => call.pathname), [
    '/api/model/status',
    '/api/model/status?refresh=true',
  ]);
  assert.equal(calls[0].opts.cache, 'no-store');
});

test('save sends only the server-defined id, model and optional key', async () => {
  calls.length = 0;
  await setup.saveModelSetup({ provider_id: 'openai', model: 'gpt-4o-mini', api_key: 'sk-test' });
  assert.equal(calls[0].pathname, '/api/model/save');
  assert.equal(calls[0].opts.method, 'POST');
  assert.deepEqual(JSON.parse(calls[0].opts.body), {
    provider_id: 'openai',
    model: 'gpt-4o-mini',
    api_key: 'sk-test',
  });
  assert.equal(calls[0].opts.headers, undefined, 'the browser must not add headers');
});

test('a bundled destination omits the key field entirely', async () => {
  calls.length = 0;
  await setup.saveModelSetup({ provider_id: 'bundled_ollama', model: 'llama3.2' });
  assert.deepEqual(Object.keys(JSON.parse(calls[0].opts.body)), ['provider_id', 'model']);
});

test('a custom destination may carry its base URL and the catalog posts the same shape', async () => {
  calls.length = 0;
  await setup.saveModelSetup({
    provider_id: 'custom_openai',
    model: 'openai/gpt-4o-mini',
    base_url: 'https://openrouter.ai/api/v1',
    api_key: 'sk-test',
  });
  assert.deepEqual(JSON.parse(calls[0].opts.body), {
    provider_id: 'custom_openai',
    model: 'openai/gpt-4o-mini',
    base_url: 'https://openrouter.ai/api/v1',
    api_key: 'sk-test',
  });

  calls.length = 0;
  await setup.fetchModelCatalog({ provider_id: 'custom_openai', base_url: 'https://openrouter.ai/api/v1' });
  assert.equal(calls[0].pathname, '/api/model/catalog');
  assert.equal(calls[0].opts.method, 'POST');
  assert.deepEqual(JSON.parse(calls[0].opts.body), {
    provider_id: 'custom_openai',
    base_url: 'https://openrouter.ai/api/v1',
  });
  assert.equal(typeof setup.fetchModelCatalog, 'function');
});

test('the catalog and URL error codes are bounded and land on the URL field', () => {
  const typed = (code) => JSON.stringify({ detail: { code } });
  assert.equal(setup.errorCodeFrom(new ApiError(422, 'HTTP 422', typed('invalid_base_url'))), 'invalid_base_url');
  assert.equal(setup.errorCodeFrom(new ApiError(422, 'HTTP 422', typed('catalog_unsupported'))), 'catalog_unsupported');
  assert.equal(setup.errorField('invalid_base_url'), 'url');
  assert.equal(setup.errorField('catalog_unsupported'), 'form');
});

test('error codes are bounded and never echo the server detail', () => {
  const typed = JSON.stringify({ detail: { code: 'invalid_key', message: 'secret sk-live-123' } });
  assert.equal(setup.errorCodeFrom(new ApiError(422, 'HTTP 422', typed)), 'invalid_key');
  assert.equal(setup.errorCodeFrom(new ApiError(429, 'HTTP 429', '')), 'rate_limited');
  assert.equal(setup.errorCodeFrom(new ApiError(403, 'HTTP 403', '')), 'operator_managed');
  assert.equal(setup.errorCodeFrom(new ApiError(500, 'HTTP 500', 'raw upstream text')), 'unknown');
  assert.equal(setup.errorCodeFrom(new Error('boom')), 'unknown');
  assert.equal(setup.errorField('invalid_key'), 'key');
  assert.equal(setup.errorField('model_missing'), 'model');
  assert.equal(setup.errorField('unreachable'), 'form');
});

test('only a verified status is ready and operator-managed installs are read-only', () => {
  assert.equal(setup.isModelReady({ state: 'verified' }), true);
  assert.equal(setup.isModelReady({ state: 'unreachable' }), false);
  assert.equal(setup.isModelReady(null), false);
  const presets = [{ id: 'openai', label: 'OpenAI', requires_key: true, is_bundled: false, default_model: '' }];
  assert.equal(setup.savablePresets({ operator_managed: true, presets }).length, 0);
  assert.equal(setup.savablePresets({ operator_managed: false, presets }).length, 1);
});

// ---------------------------------------------------------------------------
// Copy parity
// ---------------------------------------------------------------------------

test('the model-step copy exists in both dictionaries with the same keys', () => {
  // `templateNeedLabels` is intentionally empty in ID (the flow catalogue names
  // are already Indonesian), so key parity is the honest check here.
  assert.deepEqual(Object.keys(en.start).sort(), Object.keys(id.start).sort());
  assert.deepEqual(Object.keys(en.start.modelProviders).sort(), Object.keys(id.start.modelProviders).sort());
  for (const key of ['stepModel', 'modelTitle', 'modelSkip', 'modelSave', 'modelKeyHelp']) {
    assert.equal(typeof en.start[key], 'string', `missing EN ${key}`);
    assert.equal(typeof id.start[key], 'string', `missing ID ${key}`);
  }
  assert.equal(en.start.stepModel, 'Step 3');
  assert.equal(en.start.modelSave, 'Save and continue');
  assert.equal(en.start.modelSkip, 'Skip for now');
  assert.equal(en.start.modelTitle, 'Chat & Inbox model');
});

test('active progress labels do not name a removed fourth step', () => {
  const keys = ['step1', 'stepTemplate', 'stepModel'];
  for (const key of keys) {
    assert.doesNotMatch(en.start[key], /of\s+\d/i, `EN ${key} still counts steps`);
    assert.doesNotMatch(id.start[key], /dari\s+\d/i, `ID ${key} still counts steps`);
  }
  assert.equal(en.start.stepModel, 'Step 3');
  assert.equal(id.start.stepModel, 'Langkah 3');
  assert.equal(typeof en.start.redirectTitle, 'string');
  assert.equal(typeof id.start.redirectTitle, 'string');
});

test('the skip copy does not claim AI is ready', () => {
  const skipNote = en.start.modelSkipNote.toLowerCase();
  assert.match(skipNote, /optional/);
  assert.match(skipNote, /stay off/);
  assert.doesNotMatch(skipNote, /ready|configured|works|enabled/);
});

// ---------------------------------------------------------------------------
// Page source guarantees
// ---------------------------------------------------------------------------

test('the model page never puts the key in browser storage or a URL', () => {
  const source = readFileSync(path.join(ROOT, 'components/model/model-settings-form.tsx'), 'utf8');
  assert.doesNotMatch(source, /localStorage\.|sessionStorage\.|document\.cookie|indexedDB/);
  assert.match(source, /type="password"/);
  assert.match(source, /autoComplete="new-password"/);
  assert.match(source, /role="alert"/);
  assert.match(source, /aria-invalid=/);
  assert.match(source, /noValidate/);
  assert.match(source, /formId = variant === 'onboarding' \? 'start-model-form' : 'settings-model-form'/);
  assert.doesNotMatch(source, /https?:\/\//, 'the page must not name a provider URL');
});

test('the Step 3 wizard keeps keys in component state only', () => {
  for (const relative of [
    'components/start/model-wizard/start-model-wizard.tsx',
    'components/start/model-wizard/provider-step.tsx',
    'components/start/model-wizard/model-combobox.tsx',
    'components/start/model-wizard/voice-call-step.tsx',
    'components/start/model-wizard/mcp-connect-step.tsx',
  ]) {
    const source = readFileSync(path.join(ROOT, relative), 'utf8');
    assert.doesNotMatch(source, /localStorage\.|sessionStorage\.|document\.cookie|indexedDB/, relative);
    assert.doesNotMatch(source, /console\.(log|info|debug|warn|error)/, relative);
  }
  const provider = readFileSync(path.join(ROOT, 'components/start/model-wizard/provider-step.tsx'), 'utf8');
  assert.match(provider, /type=\{showKey \? 'text' : 'password'\}/);
  assert.match(provider, /autoComplete="new-password"/);
  assert.match(provider, /role="alert"/);
  assert.match(provider, /role="status"/);
  const wizard = readFileSync(path.join(ROOT, 'components/start/model-wizard/start-model-wizard.tsx'), 'utf8');
  assert.match(wizard, /testModelSetup/);
  assert.match(wizard, /saveModelSetup/);
  assert.match(wizard, /saveVoiceCall/);
});

test('the retired preview and voice URLs redirect to the model step', () => {
  for (const relative of ['app/(auth)/start/preview/page.tsx', 'app/(auth)/start/voice/page.tsx']) {
    const source = readFileSync(path.join(ROOT, relative), 'utf8');
    assert.match(source, /redirect\('\/start\/model'\)/, relative);
  }
  const consent = readFileSync(path.join(ROOT, 'app/(auth)/start/consent/page.tsx'), 'utf8');
  assert.doesNotMatch(consent, /recordConsent|ConsentCard/);
  assert.doesNotMatch(consent, /stepModel|modelTitle|modelLead/);
  assert.match(consent, /redirectTitle/);
  assert.match(consent, /role="status"/);
  assert.match(consent, /aria-live="polite"/);
  assert.match(consent, /\/dashboard/);
  assert.match(consent, /\/start\/model/);
});

test('the legacy consent URL renders a neutral redirect state', () => {
  const replaced = [];
  const Page = load('app/(auth)/start/consent/page.tsx', {
    '@/components/start/start-shell': {
      StartShell: (props) => React.createElement(
        'section',
        { 'data-step-label': props.stepLabel ?? '' },
        React.createElement('h1', null, props.title),
        React.createElement('p', null, props.lead),
        props.children,
      ),
    },
    '@/lib/supabase': {
      getSupabase: () => ({ auth: { getSession: async () => ({ data: { session: null } }) } }),
    },
    '@/lib/start/tenant': { hasCompletedStart: () => false, loadMyTenant: async () => null },
    'next/navigation': { useRouter: () => ({ replace: (to) => replaced.push(to) }) },
    '@/lib/i18n/use-t': {
      useT: () => ({
        t: {
          onboarding: { start: en.start },
          common: { state: { loading: 'Loading…' } },
        },
      }),
    },
  }).default;
  const markup = renderToStaticMarkup(React.createElement(Page));
  assert.match(markup, /Taking you to the next step/);
  assert.match(markup, /Nothing is saved on this page/);
  assert.match(markup, /role="status"/);
  assert.match(markup, /aria-live="polite"/);
  assert.match(markup, /data-step-label=""/, 'the redirect state must not show a step label');
  assert.doesNotMatch(markup, /Set up your AI model|Step 3/);
  assert.deepEqual(replaced, [], 'SSR must not run the redirect');
});

test('the model step merges progress instead of replacing agent_config', async () => {
  const writes = [];
  const stub = {
    from: () => ({
      select: () => ({
        eq: () => ({
          single: async () => ({
            data: { agent_config: { workflow_template: 'retail', admin_phone: '0812' } },
            error: null,
          }),
        }),
      }),
      update: (patch) => ({
        eq: async () => {
          writes.push(patch);
          return { error: null };
        },
      }),
    }),
  };
  const progress = load('lib/start/model.ts', { '@/lib/supabase': { getSupabase: () => stub } });
  await progress.markModelStep('t1');
  assert.equal(writes.length, 1);
  assert.deepEqual(writes[0].agent_config, {
    workflow_template: 'retail',
    admin_phone: '0812',
    onboarding_step: 5,
  });
});

test('a failed progress write surfaces instead of pretending it saved', async () => {
  const stub = {
    from: () => ({
      select: () => ({ eq: () => ({ single: async () => ({ data: { agent_config: null }, error: null }) }) }),
      update: () => ({ eq: async () => ({ error: new Error('offline') }) }),
    }),
  };
  const progress = load('lib/start/model.ts', { '@/lib/supabase': { getSupabase: () => stub } });
  await assert.rejects(() => progress.markModelStep('t1'));
});


// ---------------------------------------------------------------------------
// Voice credential contract (/api/model/voice/*)
// ---------------------------------------------------------------------------

const voice = load('lib/model/voice.ts', { '@/lib/api': api });

test('voice status reads the owner route with no-store', async () => {
  calls.length = 0;
  await voice.fetchVoiceStatus();
  assert.equal(calls[0].pathname, '/api/model/voice/status');
  assert.equal(calls[0].opts.cache, 'no-store');
});

test('voice-note save sends only the documented fields and no empty key', async () => {
  calls.length = 0;
  await voice.saveVoiceNote({
    role: 'voice_note',
    voice_note_enabled: true,
    stt_provider_id: 'bundled_whisper',
    stt_model: 'whisper-large-v3-turbo',
    tts_provider_id: 'bundled_kokoro',
    tts_model: 'kokoro-82m',
    tts_voice: 'af_heart',
    llm_mode: 'use_chat_model',
  });
  assert.equal(calls[0].pathname, '/api/model/voice/save');
  assert.equal(calls[0].opts.method, 'POST');
  const body = JSON.parse(calls[0].opts.body);
  assert.deepEqual(Object.keys(body).sort(), [
    'llm_mode', 'role', 'stt_model', 'stt_provider_id', 'tts_model', 'tts_provider_id', 'tts_voice', 'voice_note_enabled',
  ]);
  assert.equal(body.stt_api_key, undefined);
  assert.equal(body.tts_api_key, undefined);
});

test('voice-call save carries the architecture, both toggles and no absent key', async () => {
  calls.length = 0;
  await voice.saveVoiceCall({
    role: 'voice_call',
    architecture: 'speech_to_speech',
    whatsapp_call_enabled: true,
    voice_call_enabled: false,
    realtime_provider_id: 'openai_realtime',
    realtime_model: 'gpt-4o-realtime-preview',
    realtime_voice: 'alloy',
  });
  const body = JSON.parse(calls[0].opts.body);
  assert.deepEqual(body, {
    role: 'voice_call',
    architecture: 'speech_to_speech',
    whatsapp_call_enabled: true,
    voice_call_enabled: false,
    realtime_provider_id: 'openai_realtime',
    realtime_model: 'gpt-4o-realtime-preview',
    realtime_voice: 'alloy',
  });
});

test('the documented presets keep the voice form renderable without the API', () => {
  const status = voice.emptyVoiceStatus();
  const ids = (role) => status.presets[role].map((preset) => preset.id);
  assert.deepEqual(ids('stt'), ['bundled_whisper', 'openai_stt', 'gemini_stt']);
  assert.deepEqual(ids('tts'), ['bundled_kokoro', 'openai_tts', 'qwen_tts', 'minimax_tts']);
  assert.deepEqual(ids('realtime'), ['openai_realtime', 'gemini_live', 'qwen_realtime']);
  assert.deepEqual(ids('llm'), [
    'bundled_ollama', 'openai', 'anthropic', 'gemini', 'opencode_go',
    'kimi_coding', 'kimi_api', 'minimax', 'qwen', 'deepseek',
    'custom_openai', 'custom_anthropic',
  ]);
  assert.equal(status.storage_ready, true);
  assert.equal(voice.withVoicePresetFallback(null).presets.stt.length, 3);
  assert.equal(voice.withVoicePresetFallback({ ...status, presets: { stt: [], tts: [], realtime: [], llm: [] } }).presets.tts.length, 4);
  assert.match(voice.voicePresetLabel('minimax_tts'), /MiniMax/);
  assert.match(voice.voicePresetLabel('gemini_stt'), /Gemini/);
});

test('live calls are only ready when the server says transport_ready', () => {
  const status = voice.emptyVoiceStatus();
  assert.equal(voice.isCallTransportReady(status.voice_call), false);
  assert.equal(voice.isCallTransportReady({ ...status.voice_call, configured: true }), false);
  assert.equal(voice.isCallTransportReady({ ...status.voice_call, configured: true, transport_ready: true }), true);
  assert.equal(voice.voiceNoteState(null), 'off');
  assert.equal(voice.voiceNoteState({ ...status.voice_note, configured: true }), 'ready');
  assert.equal(voice.voiceNoteState({ ...status.voice_note, configured: true, active: true }), 'active');
});

test('the voice section keeps keys in component state only and states the transport truth', () => {
  const source = readFileSync(path.join(ROOT, 'components/start/voice-setup.tsx'), 'utf8');
  assert.doesNotMatch(source, /localStorage\.|sessionStorage\.|document\.cookie|indexedDB/);
  assert.doesNotMatch(source, /console\.(log|info|debug|warn|error)/);
  assert.match(source, /type="password"/);
  assert.match(source, /autoComplete="new-password"/);
  assert.match(source, /fetchVoiceStatus/);
  assert.match(source, /saveVoiceNote/);
  assert.match(source, /saveVoiceCall/);
  assert.match(source, /transport_ready|isCallTransportReady/);
  assert.match(source, /media_bridge|transportPending/);
  assert.match(source, /role="alert"/);
});

test('the voice dictionary states that saved credentials are not live calls', () => {
  assert.match(en.start.voice.transportPending, /Credentials saved/);
  assert.match(en.start.voice.transportPending, /media_bridge/);
  assert.match(en.start.voice.transportPending, /not active yet/);
  assert.match(id.start.voice.transportPending, /media_bridge/);
  assert.deepEqual(Object.keys(en.start.voice).sort(), Object.keys(id.start.voice).sort());
});


test('the voice section renders a fallback form without the API', () => {
  const VoiceSetup = load('components/start/voice-setup.tsx', {
    react: React,
    'lucide-react': new Proxy({}, { get: () => () => React.createElement('svg') }),
    '@/components/ui/button': {
      Button: ({ children, loading, ...props }) => React.createElement('button', props, children),
    },
    '@/components/ui/input': { Input: (props) => React.createElement('input', props) },
    '@/components/ui/label': { Label: ({ children, ...props }) => React.createElement('label', props, children) },
    '@/components/ui/select': {
      Select: ({ children }) => React.createElement('div', null, children),
      SelectContent: ({ children }) => React.createElement('div', null, children),
      SelectItem: ({ children, value }) => React.createElement('div', { 'data-value': value }, children),
      SelectTrigger: ({ children, ...props }) => React.createElement('button', props, children),
      SelectValue: () => React.createElement('span', null, 'value'),
    },
    '@/components/ui/switch': { Switch: (props) => React.createElement('input', { ...props, type: 'checkbox' }) },
    '@/lib/i18n/use-t': { useT: () => ({ t: { onboarding: { start: { voice: en.start.voice } } } }) },
    '@/lib/model/voice': voice,
    '@/lib/utils': { cn: (...values) => values.filter(Boolean).join(' ') },
  }).VoiceSetup;

  const markup = renderToStaticMarkup(React.createElement(VoiceSetup));
  assert.match(markup, /data-testid="voice-setup"/);
  assert.match(markup, /Voice AI credentials/);
  assert.match(markup, /WhatsApp voice notes/);
  assert.match(markup, /Voice calls/);
  assert.match(markup, /data-testid="voice-call-transport"/);
  assert.match(markup, /media_bridge|media transport|media panggilan/);
});


// ---------------------------------------------------------------------------
// Render smoke test
// ---------------------------------------------------------------------------

const dict = { onboarding: en, common: { nav: { items: { whatsapp: 'WhatsApp' } } } };
const readyDraft = {
  status: 'ready',
  tenant: { id: 't1', name: 'Demo', vertical: 'retail', status: 'draft', agent_config: null },
  retry() {},
};

function pageMarkup(overrides = {}) {
  const imports = {
    react: React,
    '@/lib/i18n/use-t': { useT: () => ({ locale: 'en', t: dict }) },
    '@/components/ui/button': {
      Button: ({ children, loading, variant, ...props }) => React.createElement('button', props, children),
    },
    '@/components/ui/input': { Input: (props) => React.createElement('input', props) },
    '@/components/marketing/prelaunch': { ComingSoon: () => React.createElement('div', null, 'soon') },
    '@/components/prelaunch-state': { usePrelaunch: () => false },
    '@/components/start/start-draft': {
      useStartDraft: () => readyDraft,
      StartDraftNotice: () => React.createElement('div', null, 'draft'),
    },
    '@/components/start/start-shell': {
      StartShell: ({ stepLabel, title, children, footer }) =>
        React.createElement('section', null, React.createElement('p', null, stepLabel),
          React.createElement('h1', null, title), children, footer),
    },
    '@/lib/model/setup': { ...setup, fetchModelStatus: () => new Promise(() => {}) },
    '@/components/start/model-wizard/start-model-wizard': {
      StartModelWizard: () => React.createElement('div', { 'data-testid': 'model-wizard' }, 'model wizard'),
    },
    '@/lib/start/model': { markModelStep: async () => {} },
    '@/lib/utils': { cn: (...values) => values.filter(Boolean).join(' ') },
    'next/link': { default: ({ children, ...props }) => React.createElement('a', props, children) },
    'next/navigation': { useRouter: () => ({ push() {} }) },
    'lucide-react': new Proxy({}, { get: () => () => React.createElement('svg') }),
    ...overrides,
  };
  const Page = load('app/(auth)/start/model/page.tsx', imports).default;
  return renderToStaticMarkup(React.createElement(Page));
}

test('the model page renders the 3-substep wizard without a browser', () => {
  const markup = pageMarkup();
  assert.match(markup, /Model LLM, Speech &amp; MCP/);
  assert.match(markup, /Step 3 of 4 · AI &amp; Connections/);
  assert.match(markup, /data-testid="model-wizard"/);
  assert.doesNotMatch(markup, /Chat &amp; Inbox model/);
});
