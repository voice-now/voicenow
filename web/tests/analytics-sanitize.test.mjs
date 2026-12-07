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
const { sanitizeEvent, track, bindAnalytics, installCtaTracking } = mod.exports;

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
  at('/pricing');
  assert.equal(sanitizeEvent({ event: 'x', get properties() { throw new Error('boom'); } }), null);
});

test('track is a silent no-op until the SDK is bound', () => {
  const sent = [];
  track('landing_viewed', {});
  bindAnalytics({ capture: (e, p) => sent.push([e, p]), identify() {}, reset() {} });
  track('demo_started', { context: 'hero' });
  assert.deepEqual(sent, [['demo_started', { context: 'hero' }]]);
});

// LANDING-V3-T1: CTA hero/penutup kini punya id section; tautan wa.me = kontak sales, bukan trial.
test('CTA clicks carry their section id; wa.me links count as sales contact', () => {
  const handlers = {};
  globalThis.document = { addEventListener: (type, fn) => { handlers[type] = fn; } };
  globalThis.window = {
    location: { pathname: '/', origin: 'https://voicenow.id', href: 'https://voicenow.id/' },
    addEventListener() {},
    sessionStorage: { getItem: () => null },
  };
  const sent = [];
  bindAnalytics({ capture: (e, p) => sent.push([e, p]), identify() {}, reset() {} });
  installCtaTracking();
  const click = (href, id, tag = null, launchNotice = false) => {
    const box = { id, tagName: 'SECTION' };
    const tagged = tag ? { getAttribute: () => tag } : null;
    const a = { href, hasAttribute: (key) => key === 'data-launch-notice' && launchNotice, closest: (sel) => (sel === 'a[href]' ? a : sel === '[data-cta-section]' ? tagged : box) };
    handlers.click({ target: { closest: (sel) => a.closest(sel) } });
  };
  click('/signup?plan=trial', 'hero');
  click('https://wa.me/6289676949700?text=halo', 'harga');
  click('https://wa.me/6289676949700?text=launch', 'harga', null, true);
  click('/pricing', 'faq');
  // LANDING-V3-T2: kartu pasca-demo di dalam hero tetap terpisah dari tombol hero.
  click('/signup?plan=trial', 'hero', 'post_call');
  assert.deepEqual(sent, [
    ['trial_start_clicked', { source: 'link', plan: 'trial', cta_section: 'hero', after_demo: false }],
    ['sales_contact_clicked', { channel: 'whatsapp', cta_section: 'harga' }],
    ['trial_start_clicked', { source: 'link', plan: 'trial', cta_section: 'post_call', after_demo: false }],
  ]);
});

test('raw campaign content and full entry URLs never leak from automatic SDK properties', () => {
  globalThis.window = { location: { pathname: '/' } };
  const event = { properties: { utm_content: 'private@example.invalid', $initial_utm_content: 'not a token',
    $session_entry_utm_content: 'untrusted', $session_entry_url: 'https://voicenow.id/?utm_content=untrusted',
    $set_once: { $initial_utm_content: 'untrusted' } } };
  assert.deepEqual(sanitizeEvent(event).properties, { $session_entry_url: 'https://voicenow.id/', $set_once: {} });
});
