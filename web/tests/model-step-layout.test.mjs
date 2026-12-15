/**
 * Step 3 (`/start/model`) layout: one card, three substeps, three mounted panels.
 *
 * The step is no longer a two-column workspace with underline tabs. It is one
 * `StartShell` card whose body is a 3-substep wizard — provider → Voice Call →
 * MCP — with one footer. These tests pin that shape, the nine provider tiles,
 * the brand SVG assets, and the rule that a substep switch hides a panel instead
 * of unmounting it, so unsaved keys and minted tokens survive.
 *
 * Run: cd web && node --test web/tests/model-step-layout.test.mjs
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

function read(relative) {
  return readFileSync(path.join(ROOT, relative), 'utf8');
}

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
      const base = path.resolve(path.dirname(filename), id);
      for (const ext of ['', '.tsx', '.ts']) {
        if (existsSync(base + ext)) return load(path.relative(ROOT, base + ext), imports);
      }
      for (const name of ['index.tsx', 'index.ts']) {
        if (existsSync(path.join(base, name))) return load(path.relative(ROOT, path.join(base, name)), imports);
      }
    }
    return require(id);
  });
  return evaluated.exports;
}

function cn(...values) {
  return values.filter(Boolean).join(' ');
}

const en = load('lib/i18n/dictionaries/onboarding.en.ts').onboardingEn;
const dict = { onboarding: en, common: { nav: { items: {} } } };

class ApiError extends Error {
  constructor(status, message, detail = '') {
    super(message);
    this.status = status;
    this.detail = detail;
    this.name = 'ApiError';
  }
}

const api = { ApiError, apiFetch: async () => ({}) };
const setupModule = load('lib/model/setup.ts', { '@/lib/api': api });
const voiceModule = load('lib/model/voice.ts', { '@/lib/api': api });
const tokenModule = load('lib/mcp/agent-tokens.ts', { '@/lib/api': api });
const providersModule = load('lib/model/providers.ts');
const endpointModule = load('lib/mcp-endpoint.ts');
const snippetsModule = load('lib/mcp/snippets.ts');

const ui = {
  '@/components/ui/button': {
    Button: ({ children, loading, variant, size, asChild, ...props }) => React.createElement('button', props, children),
  },
  '@/components/ui/input': { Input: (props) => React.createElement('input', props) },
  '@/components/ui/label': { Label: ({ children, ...props }) => React.createElement('label', props, children) },
  '@/components/ui/popover': {
    Popover: ({ children }) => React.createElement('div', null, children),
    PopoverContent: ({ children, ...props }) => React.createElement('div', props, children),
    PopoverTrigger: ({ children }) => React.createElement(React.Fragment, null, children),
  },
  '@/components/ui/select': {
    Select: ({ children }) => React.createElement('div', null, children),
    SelectContent: ({ children }) => React.createElement('div', null, children),
    SelectItem: ({ children, value }) => React.createElement('div', { 'data-value': value }, children),
    SelectTrigger: ({ children, ...props }) => React.createElement('button', props, children),
    SelectValue: () => React.createElement('span', null, 'value'),
  },
  '@/components/ui/switch': { Switch: (props) => React.createElement('input', { ...props, type: 'checkbox' }) },
  '@/lib/utils': { cn },
  'lucide-react': new Proxy({}, { get: () => () => React.createElement('svg') }),
  react: React,
  'next/link': { default: ({ children, ...props }) => React.createElement('a', props, children) },
  '@/lib/api': api,
  '@/lib/model/providers': providersModule,
  '@/lib/model/setup': setupModule,
  '@/lib/model/voice': voiceModule,
  '@/lib/mcp-endpoint': endpointModule,
  '@/lib/mcp/snippets': snippetsModule,
  '@/lib/mcp/agent-tokens': tokenModule,
};

const readyStatus = {
  ok: true,
  source: 'saved',
  state: 'verified',
  provider_id: 'openai',
  provider_label: 'OpenAI',
  adapter: 'openai',
  configured_model: 'gpt-4o-mini',
  model: 'gpt-4o-mini',
  reason: null,
  checked: 'catalog',
  key_saved: true,
  key_hint: 'sk-…abcd',
  verified_at: '2026-12-14T00:00:00Z',
  operator_managed: false,
  presets: [],
  storage: 'encrypted',
};

function wizardMarkup({ query, status = readyStatus } = {}) {
  const StartModelWizard = load('components/start/model-wizard/start-model-wizard.tsx', {
    ...ui,
    '@tanstack/react-query': { useQueryClient: () => ({ setQueryData() {} }) },
    '@/lib/model/use-model-status': {
      useModelStatus: () => query ?? { data: status, isPending: false, isError: false, refetch() {} },
      MODEL_STATUS_QUERY_KEY: ['model-status'],
    },
    '@/lib/i18n/use-t': { useT: () => ({ locale: 'en', t: dict }) },
  }).StartModelWizard;
  return renderToStaticMarkup(React.createElement(StartModelWizard, { onSkip() {}, onFinish() {} }));
}

// ---------------------------------------------------------------------------
// Page source: one wide shell card, one wizard, no legacy tabs or lead copy
// ---------------------------------------------------------------------------

test('the model page is one wide StartShell card that renders the wizard', () => {
  const page = read('app/(auth)/start/model/page.tsx');
  assert.match(page, /<StartShell[\s\S]{0,120}?\bwide\b/, 'the step must use the wide StartShell');
  assert.match(page, /activeStep=\{3\}/);
  assert.match(page, /title=\{copy\.modelWizard\.title\}/);
  assert.match(page, /<StartModelWizard onSkip=\{advance\} onFinish=\{advance\} \/>/);
  assert.match(page, /markModelStep/);
  assert.match(page, /router\.push\('\/start\/whatsapp'\)/);
  assert.match(page, /advancingRef\.current/, 'the finish action must be idempotent');
  assert.doesNotMatch(page, /ModelSettingsForm|VoiceSetup|ModelMcpConnect/);
  assert.doesNotMatch(page, /role="tab"/);
  assert.doesNotMatch(page, /modelLead/);
});

// ---------------------------------------------------------------------------
// Page render: the shell title and the wizard slot
// ---------------------------------------------------------------------------

test('the rendered page hands the AI card to the wizard', () => {
  const Page = load('app/(auth)/start/model/page.tsx', {
    ...ui,
    '@/lib/i18n/use-t': { useT: () => ({ locale: 'en', t: dict }) },
    '@/components/marketing/prelaunch': { ComingSoon: () => React.createElement('div', null, 'soon') },
    '@/components/prelaunch-state': { usePrelaunch: () => false },
    '@/components/start/start-draft': {
      useStartDraft: () => ({
        status: 'ready',
        tenant: { id: 't1', name: 'Demo', vertical: 'retail', status: 'draft', agent_config: null },
        retry() {},
      }),
      StartDraftNotice: () => React.createElement('div', null, 'draft'),
    },
    '@/components/start/start-shell': {
      StartShell: ({ stepLabel, title, activeStep, children }) => React.createElement(
        'section',
        { 'data-wide': 'shell', 'data-active-step': String(activeStep) },
        React.createElement('p', null, stepLabel),
        React.createElement('h1', null, title),
        children,
      ),
    },
    '@/components/start/model-wizard/start-model-wizard': {
      StartModelWizard: () => React.createElement('div', { 'data-testid': 'model-wizard' }, 'wizard'),
    },
    '@/lib/start/model': { markModelStep: async () => {} },
    'next/navigation': { useRouter: () => ({ push() {} }) },
  }).default;

  const markup = renderToStaticMarkup(React.createElement(Page));
  assert.match(markup, /data-wide="shell"/);
  assert.match(markup, /data-active-step="3"/);
  assert.match(markup, /Step 3 of 4 · AI &amp; Connections/);
  assert.match(markup, /Model LLM, Speech &amp; MCP/);
  assert.match(markup, /data-testid="model-wizard"/);
});

// ---------------------------------------------------------------------------
// Wizard source: three substeps, underline, checkmarks, one footer
// ---------------------------------------------------------------------------

test('the wizard renders a 3-substep underline strip and keeps every panel mounted', () => {
  const wizard = read('components/start/model-wizard/start-model-wizard.tsx');
  assert.match(wizard, /wizard\.substeps\.provider/);
  assert.match(wizard, /wizard\.substeps\.voice/);
  assert.match(wizard, /wizard\.substeps\.mcp/);
  assert.match(wizard, /aria-current=\{active \? 'step' : undefined\}/);
  assert.match(wizard, /border-b-2/);
  assert.match(wizard, /active \? 'border-primary text-foreground'/);
  assert.match(wizard, /\{done \? <Check size=\{12\} aria-hidden \/> : step\.number\}/);
  // Only the inactive panels hide; they stay mounted.
  assert.match(wizard, /substep === 1 \? 'block' : 'hidden'/);
  assert.match(wizard, /substep === 2 \? 'block' : 'hidden'/);
  assert.match(wizard, /substep === 3 \? 'block' : 'hidden'/);
  assert.doesNotMatch(wizard, /@\/components\/ui\/tabs/);
  // One footer: back on the left, skip + primary on the right.
  assert.match(wizard, /wizard\.backTemplate/);
  assert.match(wizard, /wizard\.backStep\.replace\('\{n\}'/);
  assert.match(wizard, /wizard\.skip/);
  assert.match(wizard, /wizard\.nextVoice/);
  assert.match(wizard, /wizard\.nextMcp/);
  assert.match(wizard, /wizard\.finish/);
  assert.match(wizard, /max-w-\[840px\]/);
  // Loading and error states keep the WhatsApp escape.
  assert.match(wizard, /wizard\.loading/);
  assert.match(wizard, /wizard\.loadFailed/);
  assert.match(wizard, /onSkip/);
});

test('the wizard renders the provider grid, the substep strip and the card footer', () => {
  const markup = wizardMarkup();
  assert.match(markup, /aria-label="AI setup substeps"/);
  assert.equal((markup.match(/aria-current="step"/g) || []).length, 1);
  for (const label of ['Choose LLM Provider', 'Speech &amp; voice notes', 'Connect MCP']) {
    assert.match(markup, new RegExp(label), `missing substep ${label}`);
  }
  for (const brand of ['OpenAI', 'Claude', 'Gemini', 'OpenCode Go', 'Kimi', 'MiniMax', 'Qwen', 'DeepSeek', 'Other']) {
    assert.match(markup, new RegExp(`>${brand}<`), `missing provider tile ${brand}`);
  }
  for (const logo of ['openai', 'claude', 'gemini', 'opencode', 'kimi', 'minimax', 'qwen', 'deepseek', 'custom']) {
    assert.match(markup, new RegExp(`src="/images/providers/${logo}\\.svg"`), `missing ${logo} logo`);
  }
  // Native voice still reuses the Step 1 key inside the hidden (mounted) panel.
  assert.match(markup, /Reusing the OpenAI API key from Step 1/);
  assert.match(markup, /Realtime Speech-to-Speech \(S2S\)/);
  assert.match(markup, /Live phone calls are not available in this build yet/);
  assert.match(markup, /Next: Speech &amp; voice notes -&gt;/);
  assert.match(markup, /Skip to WhatsApp/);
  assert.match(markup, /&lt;- Back to Template/);
  assert.equal((markup.match(/class="hidden"/g) || []).length >= 2, true, 'both later panels stay hidden, not unmounted');
});

test('an operator-managed install shows a read-only badge but keeps the substeps usable', () => {
  const markup = wizardMarkup({ status: { ...readyStatus, operator_managed: true, state: 'not_configured' } });
  assert.match(markup, /Operator managed/);
  assert.match(markup, /Next: Speech &amp; voice notes -&gt;/);
  assert.match(markup, /Skip to WhatsApp/);
  assert.match(markup, /disabled=""/, 'the provider controls must be read-only');
  assert.match(markup, /aria-label="AI setup substeps"/);
});

test('the model field is a clickable combobox dropdown with live fetch for every provider', () => {
  const providerStep = read('components/start/model-wizard/provider-step.tsx');
  const combobox = read('components/start/model-wizard/model-combobox.tsx');
  assert.match(providerStep, /ModelCombobox/);
  assert.match(providerStep, /onFetchCatalog/);
  assert.doesNotMatch(providerStep, /<datalist/);
  assert.match(combobox, /role="combobox"/);
  assert.match(combobox, /role="listbox"/);
  assert.match(combobox, /PopoverTrigger/);

  const wizard = read('components/start/model-wizard/start-model-wizard.tsx');
  assert.doesNotMatch(wizard, /if \(!destination\.isCustom\) return/);
  assert.match(wizard, /handleOpenModelMenu/);

  const voiceStep = read('components/start/model-wizard/voice-call-step.tsx');
  assert.match(voiceStep, /id="start-voice-model"/);
  assert.match(voiceStep, /id="start-voice-speaker"/);
  assert.match(voiceStep, /id="start-voice-stt-model"/);
  assert.match(voiceStep, /id="start-voice-tts-model"/);

  const markup = wizardMarkup();
  assert.match(markup, /role="combobox"/);
  assert.match(markup, /role="listbox"/);
  assert.match(markup, /gpt-4\.1-mini/);
  assert.match(markup, /gpt-4o-realtime-preview/);

  // Layout-shift stability: top-anchored StartShell, steady substep stage height,
  // fixed harness snippet height, and reserved feedback slots.
  const shell = read('components/start/start-shell.tsx');
  assert.doesNotMatch(shell, /sm:justify-center/);
  assert.match(shell, /sm:pt-12/);
  assert.match(wizard, /sm:min-h-\[476px\]/);
  const mcpStep = read('components/start/model-wizard/mcp-connect-step.tsx');
  assert.match(mcpStep, /h-44 overflow-auto/);
  assert.equal((mcpStep.match(/handleCopyPrompt/g) || []).length, 2, 'one definition + one copy button handler');
});

test('voice call S2S and Cascade comboboxes support live catalog fetching and Qwen 3.x voice models', () => {
  const ordered = providersModule.orderVoiceCatalogModels(
    ['qwen3.8-flash', 'qwen-audio-3.1-realtime-flash', 'qwen3-omni-flash-realtime', 'qwen-plus'],
    ['qwen-audio-3.1-realtime-flash', 'qwen2.5-omni-7b'],
    'realtime',
  );
  assert.deepEqual(ordered, [
    'qwen-audio-3.1-realtime-flash',
    'qwen3-omni-flash-realtime',
    'qwen3.8-flash',
    'qwen-plus',
    'qwen2.5-omni-7b',
  ]);
  assert.equal(providersModule.NATIVE_VOICE.qwen.defaultModel, 'qwen-audio-3.1-realtime-flash');
  assert.equal(providersModule.voiceEngine('qwen_realtime').defaultModel, 'qwen-audio-3.1-realtime-flash');

  const VoiceCallStep = load('components/start/model-wizard/voice-call-step.tsx', {
    ...ui,
    '@/lib/i18n/use-t': { useT: () => ({ t: dict }) },
  }).VoiceCallStep;
  const markup = renderToStaticMarkup(
    React.createElement(VoiceCallStep, {
      providerLabel: 'Qwen',
      providerLogo: 'qwen',
      nativeVoiceProvider: 'qwen',
      enabled: true,
      architecture: 'speech_to_speech',
      engineId: 'qwen_realtime',
      voiceModel: 'qwen-audio-3.1-realtime-flash',
      voiceSpeaker: 'longanlingxin_v3.1',
      cascadeSttModel: 'whisper-large-v3-turbo',
      cascadeTtsModel: 'qwen-audio-3.1-tts-flash',
      voiceApiKey: '',
      voiceKeySaved: false,
      voiceKeyHint: '',
      storageReady: true,
      loading: false,
      errorMessage: '',
      voiceCatalogState: 'ok',
      fetchedVoiceModels: ['qwen-omni-3.8-flash-live', 'qwen-audio-3.1-realtime-flash'],
      voiceFetching: false,
      onToggle() {},
      onArchitecture() {},
      onEngine() {},
      onVoiceModel() {},
      onVoiceSpeaker() {},
      onCascadeSttModel() {},
      onCascadeTtsModel() {},
      onVoiceKey() {},
      onOpenVoiceModelMenu() {},
      onFetchVoiceCatalog() {},
    }),
  );
  assert.match(markup, /id="start-voice-model"/);
  assert.match(markup, /2 models found/);
  assert.match(markup, /qwen-omni-3\.8-flash-live/);
  assert.match(markup, /qwen-audio-3\.1-realtime-flash/);

  const wizard = read('components/start/model-wizard/start-model-wizard.tsx');
  assert.match(wizard, /fetchVoiceCatalog/);
  assert.match(wizard, /handleOpenVoiceModelMenu/);
  assert.match(wizard, /openSubstep\(2/);
});

test('the wizard keeps a clean loading state with a WhatsApp escape', () => {
  const markup = wizardMarkup({ query: { data: undefined, isPending: true, isError: false, refetch() {} } });
  assert.match(markup, /Checking the model status/);
  assert.match(markup, /Skip to WhatsApp/);
  assert.doesNotMatch(markup, /images\/providers/, 'the form only renders after the status read');
});

// ---------------------------------------------------------------------------
// Brand SVG assets
// ---------------------------------------------------------------------------

test('every provider logo ships as a standalone SVG with an explicit fill', () => {
  const logos = ['openai', 'claude', 'gemini', 'opencode', 'kimi', 'minimax', 'qwen', 'deepseek', 'ollama', 'custom'];
  for (const logo of logos) {
    const file = path.join(ROOT, 'public', 'images', 'providers', `${logo}.svg`);
    assert.equal(existsSync(file), true, `missing ${logo}.svg`);
    const source = readFileSync(file, 'utf8');
    assert.match(source, /<svg[^>]*width="24"[^>]*height="24"/, `${logo}.svg needs an intrinsic 24px size`);
    assert.match(source, /#09090b|#D97757|#3186FF|#1783FF|#082dff|#E2167E|#FE603C|#08B962|#F94543|#FABC12/, `${logo}.svg needs an explicit brand fill`);
    assert.doesNotMatch(source, /url\(#(?:g0|g1|g2|mm0)\)/, `${logo}.svg keeps the prototype's colliding gradient ids`);
  }
  const providerStep = read('components/start/model-wizard/provider-step.tsx');
  assert.match(providerStep, /<img[\s\S]{0,160}src=\{providerLogoSrc\(/);
  assert.match(providerStep, /aria-hidden="true"/);
  assert.match(providerStep, /width=\{20\}/);
  assert.match(providerStep, /className="h-5 w-5 shrink-0 object-contain"/);
  assert.doesNotMatch(providerStep, /dangerouslySetInnerHTML/);
});

// ---------------------------------------------------------------------------
// Shared model form: providers on one row, breathing room for the key
// ---------------------------------------------------------------------------

test('the model form puts all three providers on one row and spaces the key field', () => {
  const form = read('components/model/model-settings-form.tsx');
  assert.match(form, /grid gap-2\.5 sm:grid-cols-3/);
  assert.doesNotMatch(form, /grid gap-2 sm:grid-cols-2/, 'the orphan provider row is gone');
  assert.match(form, /has-\[:focus-visible\]:outline-none has-\[:focus-visible\]:ring-2/);
  assert.match(form, /has-\[:disabled\]:opacity-50/);
  assert.match(form, /active:scale-\[0\.99\]/);

  // The status banner separates the label/model pair from the pill.
  assert.match(form, /flex flex-wrap items-center justify-between gap-x-3 gap-y-1\.5/);
  assert.match(form, /rounded-\[var\(--radius-control\)\] border border-border bg-muted\/40 px-3\.5 py-2\.5/);
  assert.match(form, /font-mono text-sm tabular-nums/);

  // The key input joins the model field only when the provider needs one.
  assert.match(form, /cn\('grid gap-4', selected\?\.requires_key && 'sm:grid-cols-2'\)/);
  assert.match(form, /text-\[13px\] font-medium/);

  // Every destination the API can return has a graceful label on Settings.
  for (const id of [
    'gemini', 'opencode_go', 'kimi_coding', 'kimi_api',
    'minimax', 'qwen', 'deepseek', 'custom_openai', 'custom_anthropic',
  ]) {
    assert.match(form, new RegExp(`preset\\.id === '${id}'`), `providerCopy misses ${id}`);
  }
});

// ---------------------------------------------------------------------------
// Voice section (Settings): defaultOpen + clean underline sub-tabs
// ---------------------------------------------------------------------------

test('the voice section takes defaultOpen and hides a tab instead of unmounting it', () => {
  const voice = read('components/start/voice-setup.tsx');
  assert.match(voice, /\{ defaultOpen = false \}: \{ defaultOpen\?: boolean \}/);
  assert.match(voice, /open=\{defaultOpen \|\| undefined\}/);
  assert.match(voice, /data-testid="voice-setup"/);
  assert.match(voice, /role="tablist"/);
  assert.match(voice, /aria-selected=\{activeTab === 'notes'\}/);
  assert.match(voice, /aria-selected=\{activeTab === 'calls'\}/);
  assert.match(voice, /activeTab !== 'notes' && 'hidden'/);
  assert.match(voice, /activeTab !== 'calls' && 'hidden'/);
  assert.doesNotMatch(voice, /@\/components\/ui\/tabs/);

  // Roomier speech groups; the cramped `grid-cols-2` inside `sm:grid-cols-2`
  // that clipped `eleven_flash_v2_5` / `whisper-large-v3-turbo` is gone.
  assert.match(voice, /grid gap-5 md:grid-cols-2/);
  assert.match(voice, /className="h-11 w-full min-w-0 font-mono text-\[13px\]"/);
  assert.doesNotMatch(voice, /(^|[^:\w])grid-cols-2/, 'no bare nested two-column grid remains');
  assert.doesNotMatch(voice, /console\.(log|info|debug|warn|error)/);
});

function voiceMarkup(props) {
  const VoiceSetup = load('components/start/voice-setup.tsx', {
    ...ui,
    '@/lib/i18n/use-t': { useT: () => ({ t: { onboarding: { start: { voice: en.start.voice } } } }) },
  }).VoiceSetup;
  return renderToStaticMarkup(React.createElement(VoiceSetup, props));
}

test('the closed voice disclosure keeps both credential forms in static markup', () => {
  const markup = voiceMarkup();
  assert.match(markup, /data-testid="voice-setup"/);
  assert.doesNotMatch(markup, /<details[^>]*\bopen\b/);
  assert.match(markup, /WhatsApp voice notes/);
  assert.match(markup, /Voice calls/);
  assert.equal((markup.match(/<form/g) || []).length, 2);
  assert.match(markup, /id="voice-panel-notes"/);
  assert.match(markup, /id="voice-panel-calls"/);
  // The inactive form is present but hidden, so switching tabs keeps state.
  assert.match(markup, /class="space-y-4 pt-4 hidden"/);
  assert.match(markup, /data-testid="voice-call-transport"/);
  assert.match(markup, /media_bridge|media transport/);
});

test('defaultOpen opens the voice section without losing the collapse control', () => {
  const markup = voiceMarkup({ defaultOpen: true });
  assert.match(markup, /<details open=""/);
  assert.match(markup, /data-testid="voice-setup"/);
  assert.match(markup, /<summary/);
  assert.match(markup, /WhatsApp voice notes/);
  assert.match(markup, /Voice calls/);
});

// ---------------------------------------------------------------------------
// MCP section (Settings): closed by default, populated when opened
// ---------------------------------------------------------------------------

const mcpUi = {
  ...ui,
  '@/lib/i18n/use-t': { useT: () => ({ t: { onboarding: { start: { mcp: en.start.mcp } } } }) },
  '@/lib/mcp/snippets': snippetsModule,
};

test('the MCP disclosure stays closed by default and opens with defaultOpen', () => {
  const source = read('components/model/model-mcp-connect.tsx');
  assert.match(source, /\{ defaultOpen = false \}: \{ defaultOpen\?: boolean \}/);
  assert.match(source, /open=\{defaultOpen \|\| undefined\}/);
  assert.match(source, /data-testid="mcp-connect"/);
  assert.match(source, /autoLoaded\.current/);
  assert.match(source, /if \(!defaultOpen \|\| autoLoaded\.current\) return/);
  assert.match(source, /await listAgentTokens\(\)/);
  assert.match(source, /grid gap-2\.5 sm:grid-cols-2/);
  assert.equal((source.match(/max-h-56 overflow-auto/g) || []).length, 2);
  assert.doesNotMatch(source, /<form/);

  const ModelMcpConnect = load('components/model/model-mcp-connect.tsx', mcpUi).ModelMcpConnect;
  const closed = renderToStaticMarkup(React.createElement(ModelMcpConnect));
  assert.match(closed, /<details[^>]*data-testid="mcp-connect"/);
  assert.doesNotMatch(closed, /<details[^>]*\bopen\b/);
  assert.match(closed, /border-t border-border pt-4/);

  const opened = renderToStaticMarkup(React.createElement(ModelMcpConnect, { defaultOpen: true }));
  assert.match(opened, /<details open=""/);
  assert.match(opened, /data-testid="mcp-connect"/);
  assert.match(opened, /class="group"/);
});
