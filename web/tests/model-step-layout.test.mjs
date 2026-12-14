/**
 * Step 3 (`/start/model`) workspace layout.
 *
 * The step used to be one cramped 400px column. It is now a wide two-column
 * workspace: the shared model form on the left, voice credentials and the MCP
 * disclosure behind one Clean Underline tab strip on the right. These tests pin
 * that layout, the 3-up provider row and the rule that a tab switch hides a
 * panel instead of unmounting it, so unsaved keys and minted tokens survive.
 *
 * Run: cd web && node --test web/tests/model-step-layout.test.mjs
 */
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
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
    if (id.startsWith('.')) return load(path.relative(ROOT, path.resolve(path.dirname(filename), id)), imports);
    return require(id);
  });
  return evaluated.exports;
}

const en = load('lib/i18n/dictionaries/onboarding.en.ts').onboardingEn;
const dict = { onboarding: en, common: { nav: { items: {} } } };

function cn(...values) {
  return values.filter(Boolean).join(' ');
}

const ui = {
  '@/components/ui/button': {
    Button: ({ children, loading, variant, size, ...props }) => React.createElement('button', props, children),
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
  '@/lib/utils': { cn },
  'lucide-react': new Proxy({}, { get: () => () => React.createElement('svg') }),
};

// ---------------------------------------------------------------------------
// Page source: wide shell, two columns, one underline tab strip
// ---------------------------------------------------------------------------

test('the model step is a wide two-column workspace with mounted tab panels', () => {
  const page = read('app/(auth)/start/model/page.tsx');
  assert.match(page, /<StartShell[\s\S]{0,120}?\bwide\b/, 'the step must use the wide StartShell');
  assert.match(page, /grid gap-8 lg:grid-cols-\[minmax\(0,1\.05fr\)_minmax\(0,0\.95fr\)\] lg:items-start/);
  assert.match(page, /min-w-0 space-y-4/, 'the form column keeps a shrinkable min-w-0');
  assert.match(
    page,
    /min-w-0 border-t border-border pt-6 lg:border-l lg:border-t-0 lg:pl-8 lg:pt-0/,
    'the tab column stacks below the form on mobile and becomes the right column on desktop',
  );

  // Clean Underline Tabs (DESIGN.md §5) are built from accessible HTML here:
  // the shared Tabs primitive is a client-only Radix import and is not used.
  assert.doesNotMatch(page, /@\/components\/ui\/tabs/);
  assert.equal((page.match(/role="tab"/g) || []).length, 2);
  assert.equal((page.match(/role="tabpanel"/g) || []).length, 2);
  assert.match(page, /role="tablist"/);
  assert.match(page, /focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2/);

  // Both panels stay in the DOM; only the inactive one gets `hidden`.
  assert.match(page, /panel === 'voice' \? 'pt-5' : 'hidden'/);
  assert.match(page, /panel === 'mcp' \? 'pt-5' : 'hidden'/);
  assert.match(page, /<VoiceSetup defaultOpen \/>/);
  assert.match(page, /<ModelMcpConnect defaultOpen \/>/);

  const order = ['ModelSettingsForm', 'VoiceSetup', 'ModelMcpConnect'].map((name) => page.indexOf(`<${name}`));
  assert.deepEqual(order.filter((index) => index < 0), [], 'the step renders all three sections');
  assert.ok(order[0] < order[1] && order[1] < order[2], 'sections render in reading order');

  // The retired lead paragraph stays retired.
  assert.doesNotMatch(page, /modelLead/);
});

// ---------------------------------------------------------------------------
// Page render: one selected tab, both panels still in the markup
// ---------------------------------------------------------------------------

test('the rendered step marks one tab selected and keeps both panels in static markup', () => {
  const Page = load('app/(auth)/start/model/page.tsx', {
    ...ui,
    react: React,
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
      StartShell: ({ stepLabel, title, children, footer }) => React.createElement(
        'section',
        { 'data-wide': 'shell' },
        React.createElement('p', null, stepLabel),
        React.createElement('h1', null, title),
        children,
        footer,
      ),
    },
    '@/components/model/model-settings-form': {
      ModelSettingsForm: () => React.createElement('div', { 'data-testid': 'model-form' }, 'model form'),
    },
    '@/components/start/voice-setup': {
      VoiceSetup: () => React.createElement('div', { 'data-testid': 'voice-setup' }, 'voice setup'),
    },
    '@/components/model/model-mcp-connect': {
      ModelMcpConnect: () => React.createElement('div', { 'data-testid': 'mcp-connect' }, 'mcp connect'),
    },
    '@/lib/start/model': { markModelStep: async () => {} },
    'next/link': { default: ({ children, ...props }) => React.createElement('a', props, children) },
    'next/navigation': { useRouter: () => ({ push() {} }) },
  }).default;

  const markup = renderToStaticMarkup(React.createElement(Page));
  assert.match(markup, /role="tablist"/);
  assert.equal((markup.match(/aria-selected="true"/g) || []).length, 1);
  assert.equal((markup.match(/aria-selected="false"/g) || []).length, 1);
  assert.match(markup, /role="tabpanel"[^>]*id="start-model-panel-voice"/);
  assert.match(markup, /role="tabpanel"[^>]*id="start-model-panel-mcp"[^>]*class="hidden"/);
  assert.match(markup, /Voice AI credentials/);
  assert.match(markup, /VoiceNow &amp; Meta MCP/);
  assert.match(markup, /data-testid="voice-setup"/);
  assert.match(markup, /data-testid="mcp-connect"/);
  assert.match(markup, /model form/);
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
});

// ---------------------------------------------------------------------------
// Voice section: defaultOpen + clean underline sub-tabs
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

const voiceModule = load('lib/model/voice.ts', {
  '@/lib/api': { ApiError: class extends Error {}, apiFetch: async () => ({}) },
});

function voiceMarkup(props) {
  const VoiceSetup = load('components/start/voice-setup.tsx', {
    ...ui,
    react: React,
    '@/lib/i18n/use-t': { useT: () => ({ t: { onboarding: { start: { voice: en.start.voice } } } }) },
    '@/lib/model/voice': voiceModule,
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
// MCP section: closed by default, populated when Step 3 opens it
// ---------------------------------------------------------------------------

const mcpUi = {
  ...ui,
  react: React,
  'next/link': { default: ({ children, ...props }) => React.createElement('a', props, children) },
  '@/lib/i18n/use-t': { useT: () => ({ t: { onboarding: { start: { mcp: en.start.mcp } } } }) },
  '@/lib/api': { ApiError: class extends Error {} },
  '@/lib/mcp-endpoint': {
    isMcpEndpointUsable: () => true,
    resolveMcpEndpoint: () => ({ url: '', isPublic: true, isPlaceholder: false }),
  },
  '@/lib/mcp/agent-tokens': load('lib/mcp/agent-tokens.ts', {
    '@/lib/api': { apiFetch: async () => ({}), ApiError: class extends Error {} },
  }),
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
