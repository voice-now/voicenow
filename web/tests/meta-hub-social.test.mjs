/**
 * Managed Cloud Social (Messenger & Instagram via Meta Hub) UI tests.
 *
 * Run: cd web && node --test tests/meta-hub-social.test.mjs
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

function load(relative, imports = {}, cache = new Map()) {
  const filename = path.join(ROOT, relative);
  if (cache.has(filename)) return cache.get(filename);
  const source = readFileSync(filename, 'utf8');
  const { outputText } = ts.transpileModule(source, {
    compilerOptions: {
      module: ts.ModuleKind.CommonJS,
      jsx: ts.JsxEmit.ReactJSX,
      target: ts.ScriptTarget.ES2022,
    },
  });
  const evaluated = { exports: {} };
  cache.set(filename, evaluated.exports);
  Function('module', 'exports', 'require', outputText)(evaluated, evaluated.exports, (id) => {
    if (id in imports) return imports[id];
    if (id.startsWith('.')) {
      const resolved = path.relative(ROOT, path.resolve(path.dirname(filename), id));
      return load(resolved.endsWith('.ts') || resolved.endsWith('.tsx') ? resolved : `${resolved}.ts`, imports, cache);
    }
    return require(id);
  });
  return evaluated.exports;
}

const metaSignupDict = load('lib/i18n/dictionaries/meta-signup.ts');
const socialEn = load('lib/i18n/dictionaries/meta-hub-social.en.ts').metaHubSocialEn;
const socialId = load('lib/i18n/dictionaries/meta-hub-social.id.ts').metaHubSocialId;
const icon = () => null;
const icons = new Proxy({}, { get: () => icon });

function loadSocialComponent(locale = 'en') {
  const shared = {
    'lucide-react': icons,
    sonner: { toast: { success() {}, error() {} } },
    'next/link': { default: ({ children, ...props }) => React.createElement('a', props, children) },
    '@/lib/i18n/use-t': { useT: () => ({ locale }) },
    '@/lib/i18n/dictionaries/meta-hub-social.en': { metaHubSocialEn: socialEn },
    '@/lib/i18n/dictionaries/meta-hub-social.id': { metaHubSocialId: socialId },
    '@/lib/i18n/dictionaries/meta-signup': metaSignupDict,
    '@/components/ui/alert': {
      Alert: ({ children, ...props }) => React.createElement('div', { role: 'alert', ...props }, children),
      AlertDescription: ({ children }) => React.createElement('div', null, children),
    },
    '@/components/ui/badge': {
      Badge: ({ children, ...props }) => React.createElement('span', props, children),
    },
    '@/components/ui/button': {
      Button: ({ children, loading, ...props }) => React.createElement('button', props, children),
    },
    '@/components/ui/card': {
      Card: ({ children, ...props }) => React.createElement('div', props, children),
      CardContent: ({ children, ...props }) => React.createElement('div', props, children),
      CardDescription: ({ children, ...props }) => React.createElement('p', props, children),
      CardHeader: ({ children, ...props }) => React.createElement('div', props, children),
      CardTitle: ({ children, ...props }) => React.createElement('h2', props, children),
    },
    '@/lib/api': {
      apiFetch: async () => ({ url: 'https://hub.example.test/connect' }),
      ApiError: class ApiError extends Error {},
    },
    '@/lib/onboarding': {
      disconnectChannel: async () => ({}),
    },
  };
  shared['@/components/integrations/meta-channel-mode'] = load(
    'components/integrations/meta-channel-mode.tsx',
    shared,
  );
  return load('components/integrations/meta-hub-connect.tsx', shared).MetaHubSocialConnect;
}

function shape(value, prefix = '') {
  return Object.entries(value).flatMap(([key, child]) => {
    const name = prefix ? `${prefix}.${key}` : key;
    if (typeof child === 'string') return [[name, 'string']];
    if (child && typeof child === 'object') return shape(child, name);
    return [[name, typeof child]];
  });
}

test('Meta Hub Social copy has EN and ID parity and both locales registered', () => {
  assert.deepEqual(shape(socialEn), shape(socialId));
  assert.equal(socialEn.connect, 'Connect Messenger & Instagram');
  assert.equal(socialId.connect, 'Hubungkan Messenger & Instagram');
  assert.equal(socialEn.reconnect, 'Reconnect');
  assert.equal(socialEn.disconnect, 'Disconnect');
  assert.equal(socialId.reconnect, 'Hubungkan ulang');
  assert.equal(socialId.disconnect, 'Putuskan koneksi');
  const useT = read('lib/i18n/use-t.ts');
  assert.match(useT, /metaHubSocial: metaHubSocialId/);
  assert.match(useT, /metaHubSocial: metaHubSocialEn/);
});

test('MetaHubSocialConnect renders flat connect CTA and statuses for both locales', () => {
  for (const locale of ['en', 'id']) {
    const MetaHubSocialConnect = loadSocialComponent(locale);
    const copy = locale === 'id' ? socialId : socialEn;
    const html = renderToStaticMarkup(
      React.createElement(MetaHubSocialConnect, {
        status: {
          configured: true,
          routes: [
            {
              channel: 'messenger',
              asset_id: '123456789012345',
              asset_name: 'VoiceNow Page',
              asset_handle: null,
              status: 'active',
            },
            {
              channel: 'instagram',
              asset_id: '17841400000000000',
              asset_name: 'VoiceNow IG',
              asset_handle: 'voicenow.test',
              parent_asset_id: '123456789012345',
              status: 'reauth_required',
            },
            {
              channel: 'messenger',
              asset_id: '999999999999999',
              asset_name: 'Old Page',
              asset_handle: null,
              status: 'disabled',
            },
          ],
        },
      }),
    );
    assert.ok(html.includes('data-testid="meta-hub-social"'));
    assert.ok(html.includes('data-testid="meta-hub-social-connect"'));
    assert.ok(html.includes(copy.connect.replace('&', '&amp;')));
    assert.ok(html.includes(copy.reconnect));
    assert.ok(html.includes(copy.disconnect));
    assert.ok(html.includes('VoiceNow Page'));
    assert.ok(html.includes('VoiceNow IG'));
    assert.ok(html.includes('@voicenow.test'));
    assert.ok(html.includes(copy.status.connected));
    assert.ok(html.includes(copy.status.reauthRequired));
    assert.ok(html.includes(copy.status.disabled));
    assert.ok(html.includes('data-testid="meta-hub-social-reconnect-messenger"'));
    assert.ok(html.includes('data-testid="meta-hub-social-disconnect-instagram"'));
  }
});

test('MetaHubSocialConnect shows connect only state when no route exists', () => {
  const MetaHubSocialConnect = loadSocialComponent('en');
  const html = renderToStaticMarkup(
    React.createElement(MetaHubSocialConnect, {
      status: { configured: true, routes: [] },
    }),
  );
  assert.ok(html.includes('Connect Messenger &amp; Instagram'));
  assert.ok(!html.includes('data-testid="meta-hub-social-routes"'));
  assert.ok(!html.includes('Reconnect'));
});

test('Meta Hub Social UI calls the exact handoff/status/disconnect endpoints', () => {
  const component = read('components/integrations/meta-hub-connect.tsx');
  assert.match(component, /\/api\/integrations\/meta\/hub-handoff\?mode=social/);
  assert.match(component, /\/api\/integrations\/meta\/hub-social\/status/);
  assert.match(component, /\/api\/integrations\/meta\/hub-social\/disconnect/);
  assert.match(component, /export function MetaHubSocialConnect/);
  assert.match(component, /export function MetaHubSocialPanel/);
  // Design system: no raw hex/rgb literals and no shadow-heavy/card-in-card.
  assert.doesNotMatch(component, /#[0-9a-fA-F]{3,8}\b/);
  assert.doesNotMatch(component, /\brgba?\(/);
  assert.doesNotMatch(component, /shadow-(?:lg|xl|2xl)/);
});

test('Hub-configured UI renders social panel while manual BYO panels stay intact', () => {
  const channels = read('components/settings/channels-integrations-section.tsx');
  assert.match(channels, /MetaHubSocialPanel/);
  assert.match(channels, /hubConfigured/);
  assert.match(channels, /<MessengerSetupPanel embedded \/>/);
  assert.match(channels, /<InstagramSetupPanel embedded \/>/);

  const setupPage = read('app/(app)/setup/page.tsx');
  assert.match(setupPage, /MetaHubSocialPanel/);
  assert.match(setupPage, /<MessengerSetupPanel \/>/);
  assert.match(setupPage, /<InstagramSetupPanel \/>/);

  const hook = read('lib/use-wa-status.ts');
  assert.match(hook, /hub_configured/);
  assert.match(hook, /hubConfigured: data\?\.hub_configured === true/);
});
