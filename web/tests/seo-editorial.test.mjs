// Editorial guard for comparison + guide pages (SEO-02, 12 Nov 2026).
// Run: node --test web/tests/seo-editorial.test.mjs
//
// The risk with competitor pages is drift: a price changes, a superlative sneaks
// in, or a source loses its date. These assertions fail when that happens.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';
import * as catalogue from '../lib/d24.ts';

const web = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const ts = createRequire(path.join(web, 'package.json'))('typescript');

function dictionary() {
  const source = fs.readFileSync(path.join(web, 'lib/i18n/dictionaries/id.ts'), 'utf8');
  const js = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.CommonJS } }).outputText;
  const mod = { exports: {} };
  new Function('module', 'exports', 'require', js)(mod, mod.exports, name => {
    assert.equal(name, '@/lib/d24');
    return catalogue;
  });
  return mod.exports.dict;
}

const { comparisons, guide } = await import('../lib/marketing/editorial.ts');
const dict = dictionary();
const LOCALES = ['id', 'en'];

// ID memakai titik ribuan, EN memakai koma — bandingkan dengan format masing-masing.
const rupiah = (value, locale) => value.toLocaleString(locale === 'id' ? 'id-ID' : 'en-US');

/** Walk every string so the "no invented superlative" rule is checked everywhere. */
function strings(value, out = []) {
  if (typeof value === 'string') out.push(value);
  else if (Array.isArray(value)) value.forEach((item) => strings(item, out));
  else if (value && typeof value === 'object') Object.values(value).forEach((item) => strings(item, out));
  return out;
}

test('every comparison is complete in both locales', () => {
  for (const slug of Object.keys(comparisons)) {
    for (const locale of LOCALES) {
      const content = comparisons[slug][locale];
      assert.ok(content.rows.length >= 6, `${slug}/${locale} needs a real table`);
      assert.ok(content.unknowns.length >= 3, `${slug}/${locale} must state unknowns`);
      assert.ok(content.verify.length >= 4, `${slug}/${locale} must give a checklist`);
      assert.ok(content.sources.length >= 2, `${slug}/${locale} must cite sources`);
      assert.match(content.accessed, /12 November 2026/, `${slug}/${locale} needs the access date`);
      for (const source of content.sources) {
        assert.match(source.url, /^https:\/\//, `${slug}/${locale} source must be absolute https`);
      }
    }
  }
});

test('sources point at the vendor domains the claims are about', () => {
  for (const locale of LOCALES) {
    const cekat = comparisons['cekat-ai'][locale];
    assert.ok(cekat.sources.every((s) => s.url.includes('cekat.ai')), `cekat ${locale}`);
    const respond = comparisons['respond-io'][locale];
    assert.ok(respond.sources.every((s) => s.url.includes('respond.io')), `respond ${locale}`);
  }
});

test('no invented superlatives or guarantees', () => {
  const banned = ['termurah', 'satu-satunya', 'paling murah', 'terbaik di', 'cheapest', 'the only', 'guaranteed #1'];
  const texts = [...strings(comparisons), ...strings(guide)];
  for (const text of texts) {
    for (const word of banned) {
      assert.ok(!text.toLowerCase().includes(word), `banned claim "${word}" in: ${text.slice(0, 80)}`);
    }
  }
});

test('VoiceNow prices quoted in comparisons match the single pricing catalogue', () => {
  const priced = dict.pricing.tiers.filter((tier) => tier.price !== null).map((tier) => tier.price);
  for (const locale of LOCALES) {
    for (const slug of Object.keys(comparisons)) {
      const row = comparisons[slug][locale].rows.find((r) => r.label.toLowerCase().includes('harga') || r.label.toLowerCase().includes('pricing'));
      assert.ok(row, `${slug}/${locale} must have a public pricing row`);
      for (const price of priced) {
        assert.ok(row.us.includes(rupiah(price, locale)), `${slug}/${locale} is missing ${rupiah(price, locale)}: ${row.us}`);
      }
    }
  }
});

test('guide keeps the ten test questions and the honest limits', () => {
  for (const locale of LOCALES) {
    const content = guide[locale];
    const testSection = content.sections.find((s) => s.points.length === 10);
    assert.ok(testSection, `${locale} needs the ten-question section`);
    const limits = content.sections.find((s) => s.points.some((p) => /konfirmasi|confirm/i.test(p.desc)));
    assert.ok(limits, `${locale} must state that staff still confirms`);
    assert.ok(content.closePoints.length >= 3);
    assert.match(content.updated, /12 November 2026/);
  }
});
