// Actual route/component handlers with isolated auth/API boundaries; no cloud I/O.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { createRequire } from 'node:module';
const web = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const require = createRequire(path.join(web, 'package.json'));
const ts = require('typescript');
const IID = '12345678-1234-1234-1234-123456789abc';
const tick = () => new Promise(resolve => setImmediate(resolve));
function load(file, deps = {}, extra = '') {
  const src = fs.readFileSync(path.join(web, file), 'utf8') + extra;
  const js = ts.transpileModule(src, { compilerOptions: { module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX, target: ts.ScriptTarget.ES2022 } }).outputText;
  const mod = { exports: {} };
  new Function('module', 'exports', 'require', js)(mod, mod.exports, name => {
    if (name in deps) return deps[name];
    if (name === 'react/jsx-runtime') return { jsx: (type, props) => ({ type, props }), jsxs: (type, props) => ({ type, props }) };
    return new Proxy({}, { get: (_, key) => String(key) });
  });
  return mod.exports;
}
function hooks() {
  const state = [], refs = [], effects = [];
  let s, r, e;
  return {
    begin() { s = r = e = 0; },
    async flush() { for (const effect of effects) if (!effect.ran) { effect.ran = true; effect.cleanup = effect.fn(); } await tick(); },
    unmount() { for (const effect of effects) effect.cleanup?.(); },
    react: {
      useState(init) { const i = s++; if (!(i in state)) state[i] = typeof init === 'function' ? init() : init; return [state[i], v => { state[i] = typeof v === 'function' ? v(state[i]) : v; }]; },
      useRef(init) { const i = r++; return refs[i] ??= { current: init }; },
      useEffect(fn, deps) { const i = e++; if (!effects[i] || deps.some((d, j) => d !== effects[i].deps[j])) effects[i] = { fn, deps, ran: false }; },
    },
  };
}
function descendants(tree) { return tree && typeof tree === 'object' ? [tree, ...[tree.props?.children].flat(Infinity).flatMap(descendants)] : []; }
function fixture({ session = true, role = 'user', status = 'draft' } = {}) {
  const routes = [], queries = [];
  globalThis.window = { location: { pathname: '/onboarding', search: `?invoice=${IID}`, origin: 'https://app.example' } };
  const sessionValue = session ? { user: { id: 'owner-1' }, access_token: 'fake' } : null;
  const supabase = {
    auth: { getSession: async () => ({ data: { session: sessionValue } }) },
    from(table) {
      queries.push(table);
      const result = { data: table === 'profiles' ? { role } : [{ id: 'tenant-1', status, vertical: 'villa', agent_config: { onboarding_step: 4, persona_id: 'persona-1' } }] };
      const q = { then: (a, b) => Promise.resolve(result).then(a, b) };
      for (const name of ['select', 'eq', 'neq', 'order', 'limit', 'single']) q[name] = () => q;
      return q;
    },
  };
  const checkout = load('lib/checkout.ts', { './api': {} });
  const dict = load('lib/i18n/dictionaries/onboarding.id.ts').onboardingId;
  const t = { auth: load('lib/i18n/dictionaries/auth.id.ts').authId, onboarding: dict, common: { state: { loading: 'Loading' } } };
  const router = { push: p => routes.push(p), replace: p => routes.push(p) };
  const auth = { getSupabase: () => supabase };
  const postAuth = load('lib/post-auth-routing.ts', {
    '@/lib/supabase': auth, '@/lib/checkout': checkout,
    '@/lib/start/tenant': load('lib/start/tenant.ts', { '@/lib/supabase': auth }),
  });
  return { routes, queries, supabase, checkout, t, router, postAuth };
}

test('merchant return survives anonymous onboarding -> login without an arbitrary return URL', async () => {
  const f = fixture({ session: false }); const h = hooks();
  const page = load('app/(auth)/onboarding/page.tsx', {
    react: h.react, 'next/navigation': { useRouter: () => f.router },
    '@/lib/supabase': { getSupabase: () => f.supabase }, '@/lib/checkout': f.checkout,
    '@/lib/i18n/use-t': { useT: () => ({ t: f.t }) },
  }, '\nexports.Inner = OnboardingInner;');
  h.begin(); page.Inner(); await h.flush();
  assert.deepEqual(f.routes, [`/login?invoice=${IID}`]);
  assert.deepEqual(f.queries, []);
});

test('post-auth routing restores only a valid invoice while preserving admin precedence and no-session behavior', async () => {
  for (const [settings, expected] of [[{}, `/onboarding?invoice=${IID}`], [{ role: 'admin' }, '/admin'], [{ session: false }, null]]) {
    const f = fixture(settings);
    assert.equal(await f.postAuth.resolvePostAuthPath(), expected);
  }
});

test('authenticated invoice return shows recovery before loading or mutating the wizard', async () => {
  const f = fixture(); const h = hooks();
  const page = load('app/(auth)/onboarding/page.tsx', {
    react: h.react, 'next/navigation': { useRouter: () => f.router },
    '@/lib/supabase': { getSupabase: () => f.supabase }, '@/lib/checkout': f.checkout,
    '@/lib/i18n/use-t': { useT: () => ({ t: f.t }) },
  }, '\nexports.Inner = OnboardingInner;');
  h.begin(); page.Inner(); await h.flush(); h.begin(); const tree = page.Inner();
  const card = descendants(tree).find(n => n.props?.invoiceId === IID);
  assert.ok(card, 'return must open invoice recovery rather than profile step');
  assert.equal(card.props.userId, 'owner-1');
  assert.deepEqual(f.queries, []);
});

test('invalid invoice and supplied return URLs cannot change post-auth destination', async () => {
  for (const bad of ['------------------------------------', 'https://evil.example', `${IID}/checkout`, 'not-an-invoice']) {
    const f = fixture(); window.location.search = `?invoice=${encodeURIComponent(bad)}&next=https://evil.example`;
    assert.equal(await f.postAuth.resolvePostAuthPath(), '/start');
    assert.equal(f.checkout.invoiceReturnPath('/login'), '/login');
  }
});

test('Google sign-in carries the invoice into the fixed callback URL', async () => {
  const f = fixture(); const h = hooks(); let options;
  f.supabase.auth.signInWithOAuth = async value => { options = value; return {}; };
  const { AuthSocialButtons } = load('components/auth/auth-brand.tsx', {
    react: h.react, '@/lib/supabase': { getSupabase: () => f.supabase }, '@/lib/checkout': f.checkout,
    '@/lib/i18n/use-t': { useT: () => ({ t: { auth: { brand: {} } } }) },
  });
  h.begin(); const tree = AuthSocialButtons({ mode: 'login' });
  await descendants(tree).find(n => n.props?.onClick).props.onClick();
  assert.deepEqual(options, { provider: 'google', options: { redirectTo: `https://app.example/auth/callback?invoice=${IID}` } });
});

test('continuing clears only the invoice, resumes saved draft and does not create/publish an order', async () => {
  const f = fixture(); const h = hooks();
  window.location.href = `https://app.example/onboarding?invoice=${IID}&context=keep#saved`;
  window.history = { replaceState(_state, _unused, url) { assert.equal(url, '/onboarding?context=keep#saved'); window.location.search = '?context=keep'; } };
  const page = load('app/(auth)/onboarding/page.tsx', {
    react: h.react, 'next/navigation': { useRouter: () => f.router },
    '@/lib/supabase': { getSupabase: () => f.supabase }, '@/lib/checkout': f.checkout,
    '@/lib/i18n/use-t': { useT: () => ({ t: f.t }) },
  }, '\nexports.Inner = OnboardingInner;');
  h.begin(); page.Inner(); await h.flush(); h.begin(); let tree = page.Inner();
  descendants(tree).find(n => n.props?.invoiceId === IID).props.onContinue();
  h.begin(); page.Inner(); await h.flush(); h.begin(); tree = page.Inner();
  assert.ok(descendants(tree).find(n => n.props?.tenant?.id === 'tenant-1'), 'saved draft resumes');
  assert.deepEqual(f.queries, ['tenants']);
  assert.deepEqual(f.routes, []);
});

const { QueryClient, QueryObserver } = require('@tanstack/react-query');
class ApiError extends Error { constructor(status) { super(`HTTP ${status}`); this.status = status; } }
function recovery(client, responder, userId = 'owner-1') {
  const f = fixture();
  const calls = [];
  const apiFetch = async (url, options) => { calls.push({ url, options }); return responder(url, options); };
  const checkout = load('lib/checkout.ts', { './api': { apiFetch } });
  let observer, unsubscribe;
  const { default: Component } = load('components/onboarding/payment-return.tsx', {
    '@tanstack/react-query': { useQuery(options) {
      if (!observer) { observer = new QueryObserver(client, options); unsubscribe = observer.subscribe(() => {}); }
      else observer.setOptions(options);
      return observer.getCurrentResult();
    } },
    '@/lib/checkout': checkout, '@/lib/api': { ApiError }, '@/lib/i18n/use-t': { useT: () => ({ t: f.t }) },
  });
  return {
    calls,
    render: () => Component({ invoiceId: IID, userId, onContinue() {}, onLogout() {}, loggingOut: false, logoutError: '' }),
    unmount: () => { unsubscribe?.(); observer?.destroy(); },
    copy: f.t.onboarding.paymentReturn,
  };
}
function status(tree) { return descendants(tree).find(n => n.props?.['data-testid'] === 'payment-return-status').props.children; }
function retry(tree) { return descendants(tree).find(n => n.props?.onClick && n.props?.children === 'Periksa lagi').props.onClick; }

test('single bounded sync renders pending/expired/paid truthfully with no checkout, invoice creation, or polling', async () => {
  for (const value of ['pending', 'expired', 'paid']) {
    const client = new QueryClient();
    const f = recovery(client, async () => ({ status: value }));
    try {
      assert.equal(status(f.render()), f.copy.checking);
      await tick();
      const tree = f.render();
      assert.equal(status(tree), f.copy[value]);
      assert.equal(f.calls.length, 1);
      assert.equal(f.calls[0].url, `/control/v1/invoices/${IID}/sync`);
      assert.equal(f.calls[0].options.method, 'POST');
      assert.ok(f.calls[0].options.signal instanceof AbortSignal, 'request has bounded timeout');
      await tick();
      assert.equal(f.calls.length, 1, 'pending must not poll');
    } finally { f.unmount(); client.clear(); }
  }
});

test('remount and double retry share one in-flight sync; cached result is scoped to account', async () => {
  const client = new QueryClient(); let finish;
  const promise = new Promise(resolve => { finish = resolve; });
  const a = recovery(client, () => promise);
  const b = recovery(client, () => promise);
  const c = recovery(client, async () => ({ status: 'pending' }), 'owner-2');
  try {
    a.render(); a.unmount(); b.render();
    assert.equal(a.calls.length + b.calls.length, 1, 'remount shares in-flight check');
    finish({ status: 'pending' }); await tick();
    const tree = b.render();
    const one = retry(tree)(); const two = retry(tree)();
    await Promise.all([one, two]);
    assert.equal(b.calls.length, 1, 'double retry sends one new check');
    c.render(); await tick();
    assert.equal(c.calls.length, 1, 'different account must authorize its own check');
  } finally { a.unmount(); b.unmount(); c.unmount(); client.clear(); }
});

test('denied/missing/network/unknown status never claim paid and allow explicit recovery without auto retry', async () => {
  for (const failure of [new ApiError(401), new ApiError(403), new ApiError(404), new ApiError(0), new Error('offline'), 'unknown']) {
    const client = new QueryClient();
    let recover = false;
    const f = recovery(client, async () => {
      if (recover) return { status: 'pending' };
      if (failure === 'unknown') return { status: 'failed' };
      throw failure;
    });
    try {
      f.render(); await tick(); let tree = f.render();
      assert.equal(status(tree), failure instanceof ApiError && [401, 403, 404].includes(failure.status) ? f.copy.denied : f.copy.failed);
      assert.equal(f.calls.length, 1, 'no automatic retry');
      recover = true; retry(tree)(); await tick(); tree = f.render();
      assert.equal(status(tree), f.copy.pending);
      assert.equal(f.calls.length, 2);
    } finally { f.unmount(); client.clear(); }
  }
});

test('reconciliation uses the configured API and current authenticated bearer; ownership errors stay errors', async () => {
  const previousFetch = globalThis.fetch;
  const calls = [];
  globalThis.window = { location: { origin: 'https://app.example' } };
  const api = load('lib/api.ts', {
    './env': { getApiBase: () => 'https://api.example' },
    './supabase': { getSupabase: () => ({ auth: { getSession: async () => ({ data: { session: { access_token: 'synthetic-owner-token' } } }) } }) },
  });
  const checkout = load('lib/checkout.ts', { './api': api });
  try {
    globalThis.fetch = async (url, options) => {
      calls.push({ url, options });
      return new Response(JSON.stringify({ invoice_id: IID, status: 'pending' }), { status: 200, headers: { 'Content-Type': 'application/json' } });
    };
    assert.equal(await checkout.waitForPayment(IID, 0, 0, AbortSignal.timeout(15_000)), 'pending');
    assert.equal(calls.length, 1);
    assert.equal(calls[0].url, `https://api.example/control/v1/invoices/${IID}/sync`);
    assert.equal(calls[0].options.headers.Authorization, 'Bearer synthetic-owner-token');
    assert.equal(calls[0].options.method, 'POST');
    globalThis.fetch = async () => new Response('not owned', { status: 403 });
    await assert.rejects(checkout.waitForPayment(IID, 0, 0), e => e instanceof api.ApiError && e.status === 403);
  } finally { globalThis.fetch = previousFetch; }
});

for (const search of [`?invoice=${IID}&next=https://evil.example`, '?invoice=not-a-uuid&next=https://evil.example', '']) {
  for (const trigger of ['anonymous session', 'SIGNED_OUT']) {
    test(`billing AuthGate ${trigger} preserves only a valid invoice from ${search || 'no query'}`, async () => {
      const f = fixture({ session: trigger === 'SIGNED_OUT' });
      globalThis.window.location.pathname = '/billing';
      globalThis.window.location.search = search;
      f.t.common.shell = { checkingSession: 'Checking session', loading: 'Loading' };
      const h = hooks();
      let authChange;
      let unsubscribed = false;
      f.supabase.auth.onAuthStateChange = fn => {
        authChange = fn;
        return { data: { subscription: { unsubscribe: () => { unsubscribed = true; } } } };
      };
      const { AuthGate } = load('components/auth/auth-gate.tsx', {
        react: h.react, 'next/navigation': { useRouter: () => f.router },
        '@/lib/supabase': { getSupabase: () => f.supabase },
        '@/lib/i18n/use-t': { useT: () => ({ t: f.t }) },
        '@/lib/checkout': f.checkout,
      });
      try {
        h.begin(); AuthGate({ children: null }); await h.flush();
        if (trigger === 'SIGNED_OUT') {
          assert.deepEqual(f.routes, []);
          authChange('SIGNED_OUT');
        }
        assert.deepEqual(f.routes, [search.includes(IID) ? `/login?invoice=${IID}` : '/login']);
        assert.deepEqual(f.queries, []);
      } finally { h.unmount(); }
      assert.equal(unsubscribed, true);
    });
  }
}
