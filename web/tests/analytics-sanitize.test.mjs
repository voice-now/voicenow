import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { createRequire } from 'node:module';

// POSTHOG-01: before_send membuang query/hash (token reset/OAuth), click id iklan,
// dan seluruh event halaman admin; error → event dibuang.
const web = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const ts = createRequire(path.join(web, 'package.json'))('typescript');
const js = ts.transpileModule(fs.readFileSync(path.join(web, 'lib/analytics.ts'), 'utf8'), {
  compilerOptions: { module: ts.ModuleKind.CommonJS },
}).outputText;
const mod = { exports: {} };
new Function('module', 'exports', 'require', js)(mod, mod.exports, () => ({}));
const { sanitizeEvent, track, bindAnalytics, installCtaTracking, trackSignupCompleted } = mod.exports;

function at(pathname) {
  globalThis.window = { location: { pathname, origin: 'https://voicenow.id', href: `https://voicenow.id${pathname}` } };
}

test('URLs keep only origin+path; referrer only origin; click ids dropped', () => {
  at('/reset-password');
  const e = sanitizeEvent({
    event: '$pageview',
    properties: {
      $current_url: 'https://voicenow.id/reset-password?x=1#access_token=secret',
      $referrer: 'https://www.google.com/search?q=nama+saya',
      utm_source: 'ig', gclid: 'abc', fbclid: 'def',
    },
    $set_once: { $initial_current_url: 'https://voicenow.id/auth/callback?code=xyz', $initial_gclid: 'abc' },
  });
  assert.equal(e.properties.$current_url, 'https://voicenow.id/reset-password');
  assert.equal(e.properties.$referrer, 'https://www.google.com');
  assert.equal(e.properties.utm_source, 'ig');
  assert.ok(!('gclid' in e.properties) && !('fbclid' in e.properties));
  assert.deepEqual(e.$set_once, { $initial_current_url: 'https://voicenow.id/auth/callback' });
  assert.ok(!JSON.stringify(e).includes('secret') && !JSON.stringify(e).includes('xyz'));
});

test('admin/internal pages and malformed events are dropped', () => {
  at('/admin/tenants/1');
  assert.equal(sanitizeEvent({ event: '$pageview', properties: {} }), null);
  at('/settings');
  assert.equal(sanitizeEvent({ event: 'x', get properties() { throw new Error('boom'); } }), null);
});

test('track is a silent no-op until the SDK is bound', () => {
  const sent = [];
  track('landing_viewed', {});
  bindAnalytics({ capture: (e, p) => sent.push([e, p]), identify() {}, reset() {} });
  track('demo_started', { context: 'hero' });
  assert.deepEqual(sent, [['demo_started', { context: 'hero' }]]);
});

test('analytics has no trial/plan funnel metadata and signup never reads plan_intent', () => {
  const source = fs.readFileSync(path.join(web, 'lib/analytics.ts'), 'utf8');
  assert.doesNotMatch(source, /trial_start_clicked|plan_intent|\bPLANS\b|'starter'|'pro'|'business'/);
  let localStorageReads = 0;
  globalThis.window = {
    location: { pathname: '/', origin: 'https://voicenow.id', href: 'https://voicenow.id/' },
    sessionStorage: { getItem: () => null },
    localStorage: { getItem: () => { localStorageReads++; return 'trial'; } },
  };
  const sent = [];
  bindAnalytics({ capture: (e, p) => sent.push([e, p]), identify() {}, reset() {} });
  trackSignupCompleted('user-1', 'email', false);
  assert.equal(localStorageReads, 0);
  assert.deepEqual(sent, [
    ['signup_completed', { method: 'email', email_confirmation_pending: false, after_demo: false }],
  ]);
});

test('demo agent navigation and calculator events stay tracked without trial CTA clicks', () => {
  const listeners = {};
  globalThis.document = { addEventListener: (type, fn) => { listeners[`document:${type}`] = fn; } };
  globalThis.window = {
    location: { pathname: '/', origin: 'https://voicenow.id', href: 'https://voicenow.id/' },
    addEventListener: (type, fn) => { listeners[type] = fn; },
    sessionStorage: { getItem: () => null },
  };
  const sent = [];
  bindAnalytics({ capture: (e, p) => sent.push([e, p]), identify() {}, reset() {} });
  installCtaTracking();
  assert.equal(listeners['document:click'], undefined);
  listeners['voice-now:navigate']({ detail: { url: '/signup?plan=trial' } });
  listeners['voice-now:calc']({ detail: { missed: 2, value: 150 } });
  assert.deepEqual(sent, [
    ['demo_agent_action', { action: 'navigate', target: '/signup' }],
    ['demo_agent_action', { action: 'calc', missed: 2, order_value: 150 }],
  ]);
});

test('raw campaign content and full entry URLs never leak from automatic SDK properties', () => {
  globalThis.window = { location: { pathname: '/' } };
  const event = { properties: { utm_content: 'private@example.invalid', $initial_utm_content: 'not a token',
    $session_entry_utm_content: 'untrusted', $session_entry_url: 'https://voicenow.id/?utm_content=untrusted',
    $set_once: { $initial_utm_content: 'untrusted' } } };
  assert.deepEqual(sanitizeEvent(event).properties, { $session_entry_url: 'https://voicenow.id/', $set_once: {} });
});
