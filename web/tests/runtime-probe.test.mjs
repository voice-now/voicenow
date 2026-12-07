import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import { createRequire } from 'node:module';

const require = createRequire(import.meta.url);
const ts = require('typescript');
const source = fs.readFileSync(new URL('../app/internal/runtime/route.ts', import.meta.url), 'utf8');
const js = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 },
}).outputText;
const route = await import(`data:text/javascript;base64,${Buffer.from(js).toString('base64')}`);
const secret = 'test-only-ephemeral-probe-key-0123456789';
const base = {
  VERCEL_ENV: 'preview', VERCEL_GIT_COMMIT_REF: 'staging',
  VERCEL_URL: 'voice-now-fixture-team.vercel.app',
  VERCEL_GIT_COMMIT_SHA: 'a'.repeat(40), VOICE_NOW_RUNTIME_PROBE_TOKEN: secret,
};
const names = Object.keys(base);

function setup(t, overrides = {}) {
  const before = Object.fromEntries(names.map((name) => [name, process.env[name]]));
  for (const [name, value] of Object.entries({ ...base, ...overrides })) {
    if (value === undefined) delete process.env[name];
    else process.env[name] = value;
  }
  t.after(() => {
    for (const [name, value] of Object.entries(before)) {
      if (value === undefined) delete process.env[name];
      else process.env[name] = value;
    }
  });
}
function request(authorization) {
  return new Request('https://fixture.invalid/internal/runtime', {
    headers: authorization === undefined ? {} : { authorization },
  });
}
async function denied(response) {
  assert.equal(response.status, 404);
  assert.deepEqual(await response.json(), { error: 'Not found' });
  assert.match(response.headers.get('cache-control'), /no-store/);
}

test('probe is request-time Node execution with caching disabled', () => {
  assert.equal(route.runtime, 'nodejs');
  assert.equal(route.dynamic, 'force-dynamic');
});

for (const [name, overrides] of Object.entries({
  production: { VERCEL_ENV: 'production' },
  development: { VERCEL_ENV: 'development' },
  unknown_environment: { VERCEL_ENV: undefined },
  other_preview_branch: { VERCEL_GIT_COMMIT_REF: 'feature/example' },
  missing_secret: { VOICE_NOW_RUNTIME_PROBE_TOKEN: undefined },
  weak_secret: { VOICE_NOW_RUNTIME_PROBE_TOKEN: 'short' },
  missing_url: { VERCEL_URL: undefined },
  invalid_url: { VERCEL_URL: 'https://attacker.invalid/path' },
  missing_commit: { VERCEL_GIT_COMMIT_SHA: undefined },
  invalid_commit: { VERCEL_GIT_COMMIT_SHA: 'not-a-sha' },
})) {
  test(`fails closed with ${name} even with the correct bearer`, async (t) => {
    setup(t, overrides);
    await denied(route.GET(request(`Bearer ${secret}`)));
  });
}

for (const [name, authorization] of Object.entries({
  missing: undefined, wrong: `Bearer ${'z'.repeat(secret.length)}`,
  shorter: 'Bearer short', longer: `Bearer ${'z'.repeat(300)}`,
  malformed: `Basic ${secret}`, multiple: `Bearer ${secret}, Bearer ${secret}`,
  unicode: `Bearer ${'é'.repeat(40)}`,
})) {
  test(`does not expose runtime metadata for ${name} authorization`, async (t) => {
    setup(t);
    await denied(route.GET(request(authorization)));
  });
}

test('authorized staging probe returns only current process and deployment binding', async (t) => {
  setup(t);
  const before = Date.now();
  const response = route.GET(request(`Bearer ${secret}`));
  assert.equal(response.status, 200);
  assert.match(response.headers.get('cache-control'), /private.*no-store/);
  assert.equal(response.headers.get('vary'), 'Authorization');
  assert.equal(response.headers.get('x-content-type-options'), 'nosniff');
  const data = await response.json();
  assert.deepEqual(Object.keys(data).sort(), ['commitSha', 'deploymentUrl', 'node', 'observedAt', 'runtime']);
  assert.equal(data.node, process.version);
  assert.equal(data.runtime, 'nodejs');
  assert.equal(data.deploymentUrl, base.VERCEL_URL);
  assert.equal(data.commitSha, base.VERCEL_GIT_COMMIT_SHA);
  assert.ok(Date.parse(data.observedAt) >= before);
  assert.ok(Date.parse(data.observedAt) <= Date.now());
  assert.ok(!JSON.stringify(data).includes(secret));
});

test('authorization and deployment binding are evaluated afresh on every request', async (t) => {
  setup(t);
  assert.equal(route.GET(request(`Bearer ${secret}`)).status, 200);
  process.env.VERCEL_ENV = 'production';
  await denied(route.GET(request(`Bearer ${secret}`)));
  process.env.VERCEL_ENV = 'preview';
  process.env.VOICE_NOW_RUNTIME_PROBE_TOKEN = 'rotated-test-only-key-01234567890123456789';
  await denied(route.GET(request(`Bearer ${secret}`)));
});
