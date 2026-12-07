import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { createRequire } from 'node:module';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';

const web = fileURLToPath(new URL('../', import.meta.url));
const require = createRequire(path.join(web, 'package.json'));
const ts = require('typescript');
const view = (type, props) => ({ type, props });
const past = () => new Date(Date.now() - 86_400_000).toISOString();
const future = () => new Date(Date.now() + 86_400_000).toISOString();

function render({
  locale = 'id', balance = 0, allocation = 0, topup = 0, meta,
  creditPending = false, creditError = false, quotaPending = false, quotaError = false,
  collapsed = false,
} = {}) {
  const dict = { current: { noPlan: locale === 'id' ? 'Belum ada paket' : 'No active plan' } };
  const credits = creditPending ? undefined : { remaining: balance, allocated: allocation, topupRemaining: topup, planCode: '' };
  const dataUpdatedAt = Date.now();
  const queries = {
    useAgentMe: () => ({ data: { tenant_id: 'tenant-qa', name: 'QA' } }),
    useBusinessSettings: () => ({}),
    useCredits: () => ({ data: credits, isPending: creditPending, isError: creditError, refetch() {} }),
    useQuota: () => ({ data: meta, dataUpdatedAt, isPending: quotaPending, isError: quotaError, refetch() {} }),
    useInboxQueue: () => ({}),
    useOpsState: () => ({}),
  };
  const deps = {
    'react': { useState: (value) => [value], useEffect() {} },
    'react/jsx-runtime': { jsx: view, jsxs: view },
    'next/link': { default: 'a' },
    'next/navigation': { usePathname: () => '/billing', useRouter: () => ({}) },
    'lucide-react': {
      ChevronsLeft: 'svg', ChevronsRight: 'svg', LogOut: 'svg',
      Info: 'svg', OctagonAlert: 'svg', TriangleAlert: 'svg',
    },
    '@/components/brand/logo': { Logo: 'svg' },
    '@/components/ui/button': { Button: 'button' },
    '@/lib/queries': queries,
    '@/lib/i18n/use-fmt': { useFmt: () => ({ num: (n) => new Intl.NumberFormat(locale).format(n), date: () => 'QA date' }) },
    '@/lib/use-role': { useRole: () => ({ role: 'owner' }) },
    '@/lib/use-wa-status': { useWaStatus: () => ({ waStatus: 'offline' }) },
    '@/lib/utils': { cn: (...values) => values.filter(Boolean).join(' ') },
    '@/lib/supabase': { getSupabase: () => ({}) },
    '@/lib/nav-config': { navConfig: [] },
    '@/lib/api': { ApiError: Error },
  };
  const cache = new Map();
  function load(relative) {
    const file = [relative, relative + '.ts', relative + '.tsx'].map((name) => path.join(web, name)).find(fs.existsSync);
    assert.ok(file, 'missing fixture module ' + relative);
    if (cache.has(file)) return cache.get(file);
    const js = ts.transpileModule(fs.readFileSync(file, 'utf8'), {
      compilerOptions: { target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX },
    }).outputText;
    const mod = { exports: {} };
    cache.set(file, mod.exports);
    new Function('module', 'exports', 'require', js)(mod, mod.exports, (name) => {
      if (Object.hasOwn(deps, name)) return deps[name];
      if (name.startsWith('@/')) return load(name.slice(2));
      if (name.startsWith('.')) return load(path.relative(web, path.resolve(path.dirname(file), name)));
      throw Error('unexpected fixture import ' + name);
    });
    return mod.exports;
  }
  const common = load(`lib/i18n/dictionaries/common.${locale}.ts`)[locale === 'id' ? 'commonId' : 'commonEn'];
  const labels = { common, account: { billing: dict }, pricing: { tiers: [] } };
  deps['@/lib/i18n/use-t'] = { useT: () => ({ t: labels, locale }) };
  const { AppSidebar } = load('components/app-shell/app-sidebar.tsx');
  const walk = (node) => {
    if (typeof node?.type === 'function') return walk(node.type(node.props));
    if (!node || typeof node !== 'object') return [];
    return [node, ...[node.props?.children].flat(Infinity).flatMap(walk)];
  };
  const text = (node) => {
    if (typeof node?.type === 'function') return text(node.type(node.props));
    if (typeof node === 'string' || typeof node === 'number') return String(node);
    return [node?.props?.children].flat(Infinity).filter((item) => item != null).map(text).join(' ');
  };
  const tree = AppSidebar({ collapsed });
  const card = walk(tree).find((node) => node.props?.['data-testid'] === 'sidebar-credit-card' || node.props?.className === 'vn-credit');
  const banner = text(load('components/app-shell/trial-banner.tsx').TrialBanner());
  return {
    card,
    copy: text(card),
    href: walk(card).find((node) => node.props?.href)?.props.href,
    track: walk(card).some((node) => node.props?.className === 'vn-credit-track'),
    sidebar: text(tree),
    banner,
  };
}

const draft = { tenant_status: 'draft', trial_ends_at: null, plan_code: null };

for (const locale of ['id', 'en']) {
  test(`new business explains the trial quota and opens Connect in ${locale}`, () => {
    const { copy, href, track } = render({ locale, meta: draft });
    assert.match(copy, locale === 'id' ? /Kuota trial.*300.*WA belum terhubung/ : /Trial quota.*300.*WA not connected/);
    assert.match(copy, locale === 'id' ? /Hubungkan/ : /Connect/);
    assert.equal(href, '/connect');
    assert.equal(track, true);
    assert.doesNotMatch(copy, /Dari 0|Of 0/);
  });
}

test('loading and errors neither infer a trial nor draw a zero meter', () => {
  for (const input of [
    { meta: draft, creditPending: true, expected: /Memuat saldo kredit/ },
    { quotaPending: true, expected: /Memuat saldo kredit/ },
    { meta: draft, creditError: true, expected: /Saldo kredit belum dapat dimuat/ },
    { quotaError: true, expected: /Saldo kredit belum dapat dimuat/ },
  ]) {
    const { copy, href, track } = render(input);
    assert.match(copy, input.expected);
    assert.notEqual(href, '/connect');
    assert.equal(track, false);
    assert.doesNotMatch(copy, /Dari 0|Trial belum dimulai/);
  }
});

test('shell banner describes the credit cutoff and treats a positive credit as usable', () => {
  const trial = { tenant_status: 'active', plan_code: 'trial', trial_ends_at: future(), remaining: 0, allocated: 300 };
  const partial = render({ meta: { ...trial, raw: 1, cutoff: false }, balance: 1, allocation: 300 });
  assert.match(partial.banner, /Sisa 1 kredit/);
  assert.doesNotMatch(partial.banner, /habis|dijeda/);
  const empty = render({ meta: { ...trial, raw: 0, cutoff: true }, allocation: 300 });
  assert.match(empty.banner, /Kredit trial habis.*AI dijeda/);
  const ended = render({ locale: 'en', meta: { ...trial, tenant_status: 'suspended', plan_code: null, trial_ends_at: past(), raw: 0, cutoff: true } });
  assert.match(ended.banner, /Trial ended.*AI is paused/);
  assert.doesNotMatch(ended.banner, /grace|responds briefly/);
});

test('an active trial shows 300 credits, and exhaustion stays separate from expiry', () => {
  const current = { tenant_status: 'active', plan_code: 'trial', trial_ends_at: future(), remaining: 15, allocated: 300 };
  const active = render({ meta: current, balance: 300, allocation: 300 });
  assert.match(active.copy, /Sisa kredit.*300.*Dari 300 kredit/);
  assert.equal(active.track, true);
  const empty = render({ meta: current, allocation: 300 });
  assert.match(empty.copy, /Kredit trial habis.*0.*Dari 300 kredit/);
  assert.equal(empty.href, '/billing');
  for (const status of ['active', 'suspended']) {
    const ended = render({ meta: { tenant_status: status, plan_code: null, trial_ends_at: past() } });
    assert.match(ended.copy, /Masa coba berakhir/);
    assert.equal(ended.href, '/billing');
    assert.equal(ended.track, false);
  }
});

test('paid and standalone grants display their real balances without a misleading denominator', () => {
  const paid = { tenant_status: 'active', plan_code: 'pro', trial_ends_at: past(), remaining: 275, allocated: 5500 };
  const standard = render({ meta: paid, balance: 5500, allocation: 5500 });
  assert.match(standard.sidebar, /PRO/);
  assert.match(standard.copy, /5\.500.*Dari 5\.500 kredit/);
  assert.equal(standard.href, '/billing');
  const empty = render({ meta: paid, allocation: 5500 });
  assert.match(empty.copy, /Kredit habis/);
  assert.equal(empty.href, '/billing#topup-credits');
  for (const input of [{ meta: paid, balance: 6300, allocation: 5500, topup: 800 }, { meta: draft, balance: 800, topup: 800 }]) {
    const funded = render(input);
    assert.match(funded.copy, /Sisa kredit.*800|Termasuk 800 kredit top-up/);
    assert.match(funded.copy, /Termasuk 800 kredit top-up/);
    assert.doesNotMatch(funded.copy, /Dari \d|Trial belum dimulai/);
    assert.equal(funded.track, false);
    assert.equal(funded.href, '/billing');
  }
});

test('an unscoped or already verified business is never promised a trial', () => {
  for (const meta of [{ tenant_status: 'draft' }, { ...draft, tenant_status: 'active' }]) {
    const card = render({ meta });
    assert.notEqual(card.href, '/connect');
    assert.equal(card.track, false);
    assert.doesNotMatch(card.copy, /Trial belum dimulai|Dari 0/);
  }
});
