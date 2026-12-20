// Regression for the first-owner signup race: concurrent post-auth entry
// points must share one in-flight POST /api/install/claim, an own-claim race
// must never sign the owner out, and a different second account still gets the
// install_claimed refusal.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import test from 'node:test';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';

const require = createRequire(import.meta.url);
const ts = require('typescript');
const WEB_DIR = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const read = (rel) => fs.readFileSync(path.join(WEB_DIR, rel), 'utf8');

function load(relative, imports = {}) {
  const source = read(relative);
  const { outputText } = ts.transpileModule(source, {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
  });
  const mod = { exports: {} };
  new Function('module', 'exports', 'require', outputText)(mod, mod.exports, (id) => (
    id in imports ? imports[id] : require(id)
  ));
  return mod.exports;
}

function deferred() {
  let resolve;
  let reject;
  const promise = new Promise((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

function apiErrorClass() {
  return class ApiError extends Error {
    constructor(status, message, detail = '') {
      super(message);
      this.status = status;
      this.detail = detail;
      this.name = 'ApiError';
    }
  };
}

const tick = () => new Promise((resolve) => setImmediate(resolve));

test('concurrent signup, reverse-gate and callback claims share one in-flight POST', async () => {
  const ApiError = apiErrorClass();
  const claimGate = deferred();
  let claimPosts = 0;
  const api = {
    ApiError,
    apiFetch: async (url) => {
      if (url === '/api/install/state') {
        return {
          claimed: false,
          business_name: null,
          tenant_id: null,
          signup_mode: 'owner_only',
          allow_additional_tenants: false,
          signup_open: true,
          refusal_message: 'Ask the owner for an invitation.',
          disabled_message: 'Public signup is disabled.',
        };
      }
      if (url === '/api/install/claim') {
        claimPosts += 1;
        return claimGate.promise;
      }
      throw new Error(`unexpected apiFetch ${url}`);
    },
  };
  let teamResolved = false;
  const teamGate = deferred();
  const team = {
    fetchTeamSelf: async () => {
      if (!teamResolved) {
        teamResolved = true;
        await teamGate.promise;
      }
      return { actor: null, invitations: [] };
    },
  };
  const mod = load('lib/install.ts', { '@/lib/api': api, '@/lib/team': team });

  // Signup submit + reverse auth gate call ensureInstallIdentity(); a direct
  // callback claimInstall() overlaps while the first claim is still pending.
  const first = mod.ensureInstallIdentity();
  const second = mod.ensureInstallIdentity();
  const directClaim = mod.claimInstall();
  await tick();
  assert.equal(claimPosts, 1, 'direct claim started a single request');
  teamGate.resolve();
  await tick();
  assert.equal(claimPosts, 1, 'ensureInstallIdentity joined the in-flight claim');
  claimGate.resolve({ status: 'owner', tenant_id: 't-1' });
  const [a, b, c] = await Promise.all([first, second, directClaim]);
  assert.equal(claimPosts, 1);
  assert.equal(a.status, 'owner');
  assert.equal(b.status, 'owner');
  assert.equal(c.status, 'owner');
  assert.equal(a.tenant_id, c.tenant_id);
});

test('claimInstall deduplicates concurrent callers and resets after settling', async () => {
  const ApiError = apiErrorClass();
  const gate = deferred();
  let claimPosts = 0;
  const api = {
    ApiError,
    apiFetch: async (url) => {
      if (url === '/api/install/claim') {
        claimPosts += 1;
        if (claimPosts === 1) return gate.promise;
        return { status: 'owner', tenant_id: 't-2' };
      }
      throw new Error(`unexpected apiFetch ${url}`);
    },
  };
  const mod = load('lib/install.ts', { '@/lib/api': api });
  const pending = [mod.claimInstall(), mod.claimInstall(), mod.claimInstall()];
  await tick();
  assert.equal(claimPosts, 1);
  gate.resolve({ status: 'owner', tenant_id: 't-1' });
  const results = await Promise.all(pending);
  assert.deepEqual(results.map((r) => r.tenant_id), ['t-1', 't-1', 't-1']);
  const next = await mod.claimInstall();
  assert.equal(claimPosts, 2, 'a later signup flow starts a new claim');
  assert.equal(next.tenant_id, 't-2');
});

test('own-claim race refused response re-reads membership and stays owner', async () => {
  const ApiError = apiErrorClass();
  let memberCalls = 0;
  const api = {
    ApiError,
    apiFetch: async (url) => {
      if (url === '/api/install/state') {
        return {
          claimed: false, business_name: null, tenant_id: null, signup_mode: 'owner_only',
          allow_additional_tenants: false, signup_open: true,
          refusal_message: 'Ask the owner for an invitation.', disabled_message: 'Public signup is disabled.',
        };
      }
      if (url === '/api/install/claim') {
        throw new ApiError(403, 'HTTP 403', JSON.stringify({
          detail: 'This install already has an owner.', code: 'install_claimed', status: 'refused',
        }));
      }
      throw new Error(`unexpected apiFetch ${url}`);
    },
  };
  const team = {
    fetchTeamSelf: async () => {
      memberCalls += 1;
      if (memberCalls === 1) return { actor: null, invitations: [] };
      return { actor: { tenant_id: 't-owner', user_id: 'u-owner', role: 'owner' }, invitations: [] };
    },
  };
  const mod = load('lib/install.ts', { '@/lib/api': api, '@/lib/team': team });
  const result = await mod.ensureInstallIdentity();
  assert.equal(result.status, 'owner');
  assert.equal(result.tenant_id, 't-owner');
  assert.equal(memberCalls, 2);
});

test('a different second account still resolves to the install_claimed refusal', async () => {
  const ApiError = apiErrorClass();
  const api = {
    ApiError,
    apiFetch: async (url) => {
      if (url === '/api/install/state') {
        return {
          claimed: true, business_name: 'Voice Now', tenant_id: 't-owner', signup_mode: 'owner_only',
          allow_additional_tenants: false, signup_open: false,
          refusal_message: 'Ask the owner for an invitation.', disabled_message: 'Public signup is disabled.',
        };
      }
      if (url === '/api/install/claim') {
        throw new ApiError(403, 'HTTP 403', JSON.stringify({
          detail: 'This install already has an owner.', code: 'install_claimed', status: 'refused',
        }));
      }
      throw new Error(`unexpected apiFetch ${url}`);
    },
  };
  const team = { fetchTeamSelf: async () => ({ actor: null, invitations: [] }) };
  const mod = load('lib/install.ts', { '@/lib/api': api, '@/lib/team': team });
  const result = await mod.ensureInstallIdentity();
  assert.equal(result.status, 'refused');
  assert.equal(result.code, 'install_claimed');
});

test('resolvePostAuthPath routes a duplicate own claim to /start without signing out', async () => {
  const calls = { signOut: 0 };
  const supabase = {
    auth: { getSession: async () => ({ data: { session: { user: { id: 'u-owner' } } } }) },
    from: () => ({
      select: () => ({
        eq: () => ({
          single: async () => ({ data: { role: 'user' }, error: null }),
        }),
      }),
    }),
  };
  const mod = load('lib/post-auth-routing.ts', {
    '@/lib/supabase': { getSupabase: () => supabase },
    '@/lib/runtime-env': { supabaseStorageKey: () => 'sb-key' },
    '@/lib/start/tenant': {
      hasCompletedStart: () => false,
      loadMyTenant: async () => ({ id: 't-owner', status: 'draft', agent_config: { onboarding_step: 1 } }),
    },
    '@/lib/install': {
      ensureInstallIdentity: async () => ({ status: 'owner', tenant_id: 't-owner' }),
      signOutLocally: async () => { calls.signOut += 1; },
    },
    '@/lib/team': { fetchTeamSelf: async () => ({ actor: null, invitations: [] }) },
  });
  assert.equal(await mod.resolvePostAuthPath(), '/start');
  assert.equal(calls.signOut, 0);
});

test('resolvePostAuthPath signs out and reports install_claimed only for a non-member', async () => {
  const calls = { signOut: 0 };
  const supabase = {
    auth: { getSession: async () => ({ data: { session: { user: { id: 'u-second' } } } }) },
    from: () => ({
      select: () => ({
        eq: () => ({
          single: async () => ({ data: { role: 'user' }, error: null }),
        }),
      }),
    }),
  };
  const mod = load('lib/post-auth-routing.ts', {
    '@/lib/supabase': { getSupabase: () => supabase },
    '@/lib/runtime-env': { supabaseStorageKey: () => 'sb-key' },
    '@/lib/start/tenant': { hasCompletedStart: () => false, loadMyTenant: async () => null },
    '@/lib/install': {
      ensureInstallIdentity: async () => ({ status: 'refused', message: 'Already claimed.' }),
      signOutLocally: async () => { calls.signOut += 1; },
    },
    '@/lib/team': { fetchTeamSelf: async () => ({ actor: null, invitations: [] }) },
  });
  assert.equal(await mod.resolvePostAuthPath(), '/signup?error=install_claimed');
  assert.equal(calls.signOut, 1);
});
