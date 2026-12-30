/**
 * MetaHubConnect component & /settings/channels redirect tests.
 *
 * Run: cd web && node --test tests/meta-hub-connect.test.mjs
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

function load(relative, imports = {}) {
  const filename = path.join(ROOT, relative);
  const source = readFileSync(filename, 'utf8');
  const { outputText } = ts.transpileModule(source, {
    compilerOptions: {
      module: ts.ModuleKind.CommonJS,
      jsx: ts.JsxEmit.ReactJSX,
      target: ts.ScriptTarget.ES2022,
    },
  });
  const evaluated = { exports: {} };
  Function('module', 'exports', 'require', outputText)(
    evaluated,
    evaluated.exports,
    (id) => {
      if (id in imports) return imports[id];
      if (id.startsWith('.')) {
        return load(path.relative(ROOT, path.resolve(path.dirname(filename), id)), imports);
      }
      return require(id);
    },
  );
  return evaluated.exports;
}

const metaSignupDict = load('lib/i18n/dictionaries/meta-signup.ts');
const metaHubSocialEn = load('lib/i18n/dictionaries/meta-hub-social.en.ts').metaHubSocialEn;
const metaHubSocialId = load('lib/i18n/dictionaries/meta-hub-social.id.ts').metaHubSocialId;
const icon = () => null;
const icons = new Proxy({}, { get: () => icon });

function loadHubComponent(locale = 'en', { apiFetchImpl } = {}) {
  const shared = {
    'lucide-react': icons,
    sonner: { toast: { success() {}, error() {} } },
    'next/link': { default: ({ children, ...props }) => React.createElement('a', props, children) },
    '@/lib/i18n/use-t': { useT: () => ({ locale }) },
    '@/lib/i18n/dictionaries/meta-hub-social.en': { metaHubSocialEn },
    '@/lib/i18n/dictionaries/meta-hub-social.id': { metaHubSocialId },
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
      apiFetch: apiFetchImpl ?? (async () => ({})),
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
  return load('components/integrations/meta-hub-connect.tsx', shared).MetaHubConnect;
}

test('MetaHubConnect renders mode selector and disabled CTA until a mode is chosen when disconnected', () => {
  for (const locale of ['en', 'id']) {
    const MetaHubConnect = loadHubComponent(locale);
    const html = renderToStaticMarkup(
      React.createElement(MetaHubConnect, {
        status: { connected: false, hub_configured: true, coexistence_enabled: true },
      }),
    );
    assert.ok(html.includes('data-testid="meta-hub-connect"'));
    assert.ok(html.includes('data-testid="meta-hub-connect-cta"'));
    assert.match(html, /disabled=""/);
    assert.ok(html.includes(metaSignupDict.metaSignupLabel('modeCoexistenceAction', locale)));
  }
});

test('MetaHubConnect enables the CTA immediately when coexistence is disabled', () => {
  const MetaHubConnect = loadHubComponent('en');
  const html = renderToStaticMarkup(
    React.createElement(MetaHubConnect, {
      status: { connected: false, hub_configured: true, coexistence_enabled: false },
    }),
  );
  assert.doesNotMatch(html, /data-testid="meta-hub-connect-cta"[^>]*disabled/);
  assert.ok(html.includes('Continue in Meta Hub'));
});

test('MetaHubConnect shows masked suffix, mode, and WABA when connected', () => {
  const MetaHubConnect = loadHubComponent('en');
  const html = renderToStaticMarkup(
    React.createElement(MetaHubConnect, {
      status: {
        connected: true,
        hub_configured: true,
        coexistence_enabled: true,
        mode: 'coexistence',
        phone_suffix: '9700',
        waba_id: '1234567890',
      },
    }),
  );
  assert.ok(html.includes('Connected'));
  assert.ok(html.includes('••••9700'));
  assert.ok(html.includes('1234567890'));
  assert.ok(html.includes('Coexistence'));
});

test('/settings/channels redirects to /integrations while preserving Hub query flags', async () => {
  let redirectedTo = '';
  const mod = load('app/(app)/settings/channels/page.tsx', {
    'next/navigation': {
      redirect: (target) => {
        redirectedTo = target;
        throw new Error('NEXT_REDIRECT');
      },
    },
  });
  await assert.rejects(
    mod.default({
      searchParams: Promise.resolve({
        connected: '1',
        channel: 'whatsapp',
        mode: 'standard',
      }),
    }),
    /NEXT_REDIRECT/,
  );
  assert.equal(redirectedTo, '/integrations?connected=1&channel=whatsapp&mode=standard');
});
