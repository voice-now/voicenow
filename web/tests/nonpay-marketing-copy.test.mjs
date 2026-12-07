import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';
import * as catalogue from '../lib/d24.ts';

const web = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const read = (p) => fs.readFileSync(path.join(web, p), 'utf8');
const ts = createRequire(path.join(web, 'package.json'))('typescript');
function dictionary(locale) {
  const mod = { exports: {} };
  const js = ts.transpileModule(read(`lib/i18n/dictionaries/${locale}.ts`), {
    compilerOptions: { module: ts.ModuleKind.CommonJS },
  }).outputText;
  new Function('module', 'exports', 'require', js)(mod, mod.exports, name => {
    assert.equal(name, '@/lib/d24');
    return catalogue;
  });
  return mod.exports[locale === 'id' ? 'dict' : 'enDict'];
}
const locales = { id: dictionary('id'), en: dictionary('en') };
const support = read('app/(marketing)/support/page.tsx');
const security = read('app/(marketing)/security/page.tsx');
const terms = read('app/(marketing)/terms/page.tsx');
const privacy = read('app/(marketing)/privacy/page.tsx');
const pricing = read('components/marketing/pricing-view.tsx');
const landing = read('components/marketing/landing-view.tsx');

test('both marketing catalogues retain D24 prices, credits, yearly prices and top-ups', () => {
  const catalogue = read('../supabase/migrations/20261128090000_d24_pooled_credits.sql');
  for (const t of Object.values(locales)) {
    assert.deepEqual(t.pricing.tiers.map(({ code, price, annualPrice, credits, minutes }) =>
      [code, price, annualPrice, credits, minutes]), [
      ['starter', 399000, 3990000, 1500, 75],
      ['pro', 999000, 9990000, 5500, 275],
      ['business', 2999000, 29990000, 20000, 1000],
      ['enterprise', null, null, null, null],
    ]);
    assert.deepEqual(t.pricing.topups.map(({ credits, price, minutes }) => ({ credits, price, minutes })), [
      { credits: 800, price: 150000, minutes: 40 },
      { credits: 3000, price: 500000, minutes: 150 },
      { credits: 6500, price: 1000000, minutes: 325 },
    ]);
    for (const tier of t.pricing.tiers.filter((p) => p.price !== null)) {
      for (const amount of [tier.price, tier.annualPrice, tier.credits]) {
        assert.ok(catalogue.includes(String(amount)));
      }
    }
  }
});

test('support trial FAQ and EN summary quote current D24 offers and preserve Starter reports', () => {
  const faq = support.slice(support.indexOf('Pertanyaan ringkas'));
  assert.match(faq, /Starter Rp399\.000\/1\.500 kredit, Pro Rp999\.000\/5\.500 kredit, atau Bisnis Rp2\.999\.000\/20\.000 kredit/);
  assert.doesNotMatch(support, /Rp (?:599\.000|1\.499\.000|3\.999\.000)/);
  assert.match(support, /Starter Rp399,000 for 1,500 credits/);
  assert.match(support, /Pro Rp999,000 for 5,500 credits/);
  assert.match(support, /Business Rp2,999,000 for 20,000 credits per 30-day cycle/);
  assert.match(support, /tersedia di paket Starter, Pro, Bisnis, dan Enterprise/);
  assert.match(support, /included in Starter, Pro, Business and Enterprise/);
});

test('quota summaries state hard-stop ai_paused_quota, Human Inbox fallback, and no unapproved overage', () => {
  const [idQuota] = locales.id.pricingPage.faq;
  const [enQuota] = locales.en.pricingPage.faq;
  assert.match(idQuota.a, /AI dijeda saat kredit atau trial habis.*Inbox/);
  assert.match(enQuota.a, /AI pauses when credits run out or the trial ends.*Inbox/);
  assert.doesNotMatch(support, /panggilan tidak pernah putus mendadak|toleransi 10%/);
});

test('plan change FAQ follows paid activation and the >31-day team path already in Terms', () => {
  assert.match(terms, /baru dimulai saat pembayaran diterima/);
  const idChange = locales.id.pricingPage.faq.at(-1).a;
  const enChange = locales.en.pricingPage.faq.at(-1).a;
  assert.match(idChange, /Paket baru mulai saat pembayaran diterima.*tanpa prorata atau pengalihan.*tim.*31 hari/);
  assert.match(enChange, /new plan starts when payment is received.*without proration or carryover.*team.*31 days/);
  assert.doesNotMatch(idChange, /siklus penagihan berikutnya/);
  assert.doesNotMatch(enChange, /next billing cycle/);
});

test('pricing states the trial terms and links to the retention policy', () => {
  assert.match(locales.id.pricing.display.trial, /\{credits\} kredit sejak WhatsApp terhubung.*tanpa kartu/);
  assert.match(locales.en.pricing.display.trial, /\{credits\} credits when you connect WhatsApp.*no card/);
  assert.match(locales.id.pricing.display.trialAtLaunch, /\{days\} hari sejak WhatsApp terhubung/);
  assert.match(locales.en.pricing.display.trialAtLaunch, /\{days\} days from WhatsApp connection/);
  const detail = locale => locales[locale].pricingPage.faq.find(item => /trial/.test(item.q)).a;
  assert.match(detail('id'), /Sekali per nomor WhatsApp.*15 menit telepon atau 300 balasan AI.*Tanpa tagihan otomatis/);
  assert.match(detail('en'), /Once per WhatsApp number.*15 call minutes or 300 AI replies.*no automatic charge/i);
  assert.doesNotMatch(detail('id') + detail('en'), /snapshot|retensi|retention/);
  assert.match(pricing, /href="\/privacy"/);
  assert.match(privacy, /30 hari setelah permintaan penghapusan akun terverifikasi/);
  assert.match(privacy, /Log teknis disimpan 14 hari/);
  assert.match(privacy, /Catatan penghapusan disimpan minimal 37 hari/);
});

test('security summary requires caller notice and avoids unsupported risk promises in either locale', () => {
  assert.doesNotMatch(security, /Consent bersifat implisit|mendekati nol|ribuan akun bersih/);
  assert.match(security, /href="\/privacy#pasal-9"/);
  assert.match(security, /Starting a call does not replace your responsibility to inform callers/);
  assert.match(security, /Starter \/ Pro \/ Bisnis/);
  assert.match(security, /Starter \/ Pro \/ Business/);
  for (const t of Object.values(locales)) {
    const risk = t.faq.items.find((p) => /WhatsApp/.test(p.q) && /blokir|blocked/.test(p.q));
    assert.ok(risk);
    assert.doesNotMatch(risk.a, /risikonya rendah|risk profile is low/);
    assert.match(risk.a, /meninjau|review/);
  }
});

test('hero highlights the rounded D-24 staffing estimate in each language', () => {
  const { shifts, umkBadung2026, proMonthly, exact } = catalogue.HERO_SAVING_D24;
  assert.equal(exact, shifts * umkBadung2026 - proMonthly);
  assert.equal(exact, 10374006);
  const millions = Math.floor(exact / 100_000) / 10;
  for (const [locale, t] of Object.entries(locales)) {
    const amount = locale === 'en'
      ? `Rp ${millions.toLocaleString('en-US')} million`
      : `Rp ${millions.toLocaleString('id-ID')} juta`;
    assert.equal(t.hero.highlight, amount);
    assert.equal(t.hero.title, locale === 'en' ? `Save up to ${amount} every month.` : `Hemat hingga ${amount} tiap bulan.`);
    assert.match(t.hero.note, /2026.*\{minimum\}.*\{plan\}.*\{saving\}/);
  }
  assert.match(landing, /HERO_SAVING_D24\.exact/);
});

test('AI chat replies are included on Starter, Pro, and Business (D-24) and never listed as coming soon', () => {
  for (const t of Object.values(locales)) {
    const tier = (code) => t.pricing.tiers.find((p) => p.code === code);
    assert.ok(tier('starter').features.some((f) => /AI Inbox/i.test(f)));
    assert.ok(tier('pro').features.some((f) => /Semua fitur Starter|Everything in Starter/i.test(f)));
    assert.ok(tier('business').features.some((f) => /Semua fitur Pro|Everything in Pro/i.test(f)));
    for (const code of ['starter', 'pro', 'business']) assert.match(tier(code).usage, /chat AI|AI chat/i);
    for (const p of t.pricing.tiers) assert.ok(!p.soon.some((s) => /AI message/.test(s)));
    const trialCopy = [t.hero, t.navbar, t.pricing.subtitle, t.pricing.tiers.map((p) => p.trialNote), t.faq, t.pricingPage.subtitle];
    assert.doesNotMatch(JSON.stringify(trialCopy), /semua fitur Pro|every Pro feature/i);
  }
});
