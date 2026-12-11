import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  getApiBase,
  getSupabaseAnonKey,
  getSupabaseUrl,
  resolveRuntimeValue,
  supabaseClientUrl,
  supabaseStorageKey,
} from '../lib/runtime-env.ts';
import { runtimeEnvOverrides, runtimeEnvScript } from '../lib/runtime-env.server.ts';

// The browser bundle reads NEXT_PUBLIC_* at build time; here they stand in for
// that build-time value while window.__ENV__ stands in for the injected runtime.
const BUILD = {
  NEXT_PUBLIC_SUPABASE_URL: 'http://localhost:54321',
  NEXT_PUBLIC_SUPABASE_ANON_KEY: 'build-anon-key',
  NEXT_PUBLIC_API_BASE_URL: 'http://localhost:3000',
};
const names = Object.keys(BUILD);

function setup(t, { build = BUILD, runtime } = {}) {
  const before = Object.fromEntries(names.map((name) => [name, process.env[name]]));
  for (const [name, value] of Object.entries(build)) {
    if (value === undefined) delete process.env[name];
    else process.env[name] = value;
  }
  if (runtime === undefined) delete globalThis.window;
  else {
    globalThis.window = {
      __ENV__: runtime,
      location: { origin: 'https://dashboard.example.test' },
    };
  }
  t.after(() => {
    for (const [name, value] of Object.entries(before)) {
      if (value === undefined) delete process.env[name];
      else process.env[name] = value;
    }
    delete globalThis.window;
  });
}

test('the runtime value wins when it is present', (t) => {
  setup(t, {
    runtime: {
      supabaseUrl: 'https://supabase.runtime.test',
      supabaseAnonKey: 'runtime-anon-key',
      apiBaseUrl: 'https://api.runtime.test',
    },
  });
  assert.equal(getSupabaseUrl(), 'https://supabase.runtime.test');
  assert.equal(getSupabaseAnonKey(), 'runtime-anon-key');
  assert.equal(getApiBase(), 'https://api.runtime.test');
  assert.equal(supabaseClientUrl(), 'https://supabase.runtime.test');
});

test('the build-time value is used when the runtime key is absent', (t) => {
  setup(t, { runtime: {} });
  assert.equal(getSupabaseUrl(), 'http://localhost:54321');
  assert.equal(getSupabaseAnonKey(), 'build-anon-key');
  assert.equal(getApiBase(), 'http://localhost:3000');
  assert.equal(supabaseClientUrl(), 'http://localhost:54321');
});

test('no injected config at all still falls back to the build-time values', (t) => {
  setup(t);
  assert.equal(getSupabaseUrl(), 'http://localhost:54321');
  assert.equal(getApiBase(), 'http://localhost:3000');
});

test('an explicit empty Supabase URL means same-origin through the proxy', (t) => {
  setup(t, { runtime: { supabaseUrl: '' } });
  assert.equal(getSupabaseUrl(), '');
  assert.equal(supabaseClientUrl(), 'https://dashboard.example.test');
  // The storage key stays on the build-time project so the proxy switch does
  // not sign existing sessions out.
  assert.equal(supabaseStorageKey(), 'sb-localhost-auth-token');
});

test('the storage key does not move when the client URL becomes same-origin', (t) => {
  const key = 'sb-projectref-auth-token';
  setup(t, {
    build: { ...BUILD, NEXT_PUBLIC_SUPABASE_URL: 'https://projectref.supabase.co' },
    runtime: { supabaseUrl: 'https://projectref.supabase.co' },
  });
  assert.equal(supabaseStorageKey(), key);
  globalThis.window.__ENV__ = { supabaseUrl: '' };
  assert.equal(supabaseStorageKey(), key);
});

test('an explicit empty API base means same-origin requests', (t) => {
  setup(t, { runtime: { apiBaseUrl: '' } });
  assert.equal(getApiBase(), '');
});

test('a runtime anon key overrides the baked key', (t) => {
  setup(t, { runtime: { supabaseAnonKey: 'rotated-public-key' } });
  assert.equal(getSupabaseAnonKey(), 'rotated-public-key');
});

test('resolveRuntimeValue keeps an empty runtime value instead of falling back', () => {
  assert.equal(resolveRuntimeValue('apiBaseUrl', { apiBaseUrl: '' }, { apiBaseUrl: 'http://build' }), '');
  assert.equal(resolveRuntimeValue('apiBaseUrl', undefined, { apiBaseUrl: 'http://build' }), 'http://build');
  assert.equal(resolveRuntimeValue('apiBaseUrl', {}, { apiBaseUrl: 'http://build' }), 'http://build');
});

// -- server side: the values injected into the document ---------------------

test('PUBLIC_* is read at request time and wins over the build-time name', () => {
  const values = runtimeEnvOverrides({
    PUBLIC_SUPABASE_URL: 'https://supabase.runtime.test',
    PUBLIC_API_BASE_URL: '',
    PUBLIC_SUPABASE_ANON_KEY: 'runtime-anon-key',
    NEXT_PUBLIC_SUPABASE_URL: 'http://localhost:54321',
    NEXT_PUBLIC_API_BASE_URL: 'http://localhost:3000',
    NEXT_PUBLIC_SUPABASE_ANON_KEY: 'build-anon-key',
  });
  assert.deepEqual(values, {
    supabaseUrl: 'https://supabase.runtime.test',
    supabaseAnonKey: 'runtime-anon-key',
    apiBaseUrl: '',
  });
});

test('an absent PUBLIC_* falls back to the NEXT_PUBLIC_* value', () => {
  const values = runtimeEnvOverrides({
    NEXT_PUBLIC_SUPABASE_URL: 'http://localhost:54321',
    NEXT_PUBLIC_API_BASE_URL: 'http://localhost:3000',
    NEXT_PUBLIC_SUPABASE_ANON_KEY: 'build-anon-key',
  });
  assert.deepEqual(values, {
    supabaseUrl: 'http://localhost:54321',
    supabaseAnonKey: 'build-anon-key',
    apiBaseUrl: 'http://localhost:3000',
  });
});

test('the injected script is JSON that cannot close its own script tag', () => {
  const script = runtimeEnvScript({ supabaseUrl: '</script><script>alert(1)</script>' });
  assert.equal(script.startsWith('window.__ENV__='), true);
  assert.equal(script.includes('</script>'), false);
  assert.equal(JSON.parse(script.slice('window.__ENV__='.length)).supabaseUrl, '</script><script>alert(1)</script>');
});
