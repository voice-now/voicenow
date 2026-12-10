// Tools page (Run 4b) — copy and rule parity between the two languages and the
// server. The dictionary type keeps `en` complete at compile time; this test
// also protects the values a build can compile but a user would read as blank,
// and pins the client-side name/description rules to the Python ones.
// Run: node --test web/tests/agent-tools-copy.test.mjs
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import test from 'node:test';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';

const WEB_DIR = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const ts = createRequire(path.join(WEB_DIR, 'package.json'))('typescript');

function load(relative) {
  const source = fs.readFileSync(path.join(WEB_DIR, relative), 'utf8');
  const { outputText } = ts.transpileModule(source, {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
  });
  const mod = { exports: {} };
  new Function('module', 'exports', 'require', outputText)(mod, mod.exports, () => ({}));
  return mod.exports;
}

function flatten(value, prefix = '', out = {}) {
  for (const [key, entry] of Object.entries(value)) {
    const full = prefix ? `${prefix}.${key}` : key;
    if (entry && typeof entry === 'object') flatten(entry, full, out);
    else out[full] = entry;
  }
  return out;
}

function assertParity(idDict, enDict, label) {
  const ids = flatten(idDict);
  const ens = flatten(enDict);
  assert.deepEqual(Object.keys(ens).sort(), Object.keys(ids).sort(), `${label}: en and id must have the same keys`);
  for (const [key, value] of Object.entries(ids)) {
    assert.equal(typeof value, 'string', `${label}.${key}: id must be a string`);
    assert.ok(value.trim().length > 0, `${label}.${key}: id copy is empty`);
    assert.ok(ens[key].trim().length > 0, `${label}.${key}: en copy is empty`);
  }
}

test('the tools dictionary is complete in both languages', () => {
  const { toolsId } = load('lib/i18n/dictionaries/tools.id.ts');
  const { toolsEn } = load('lib/i18n/dictionaries/tools.en.ts');

  assertParity(toolsId, toolsEn, 'tools');
});

test('the agent settings dictionary is complete in both languages', () => {
  const { agentConfigId } = load('lib/i18n/dictionaries/agent-config.id.ts');
  const { agentConfigEn } = load('lib/i18n/dictionaries/agent-config.en.ts');

  assertParity(agentConfigId, agentConfigEn, 'agentConfig');
});

test('the client name rule is the server name rule', () => {
  const client = fs.readFileSync(path.join(WEB_DIR, 'lib', 'agent-tools-api.ts'), 'utf8');
  const server = fs.readFileSync(path.join(WEB_DIR, '..', 'src', 'routes', 'tools.py'), 'utf8');

  const clientRe = client.match(/export const TOOL_NAME_RE = \/(.+)\/;/);
  const serverRe = server.match(/_NAME_RE = re\.compile\(r"(.+)"\)/);
  assert.ok(clientRe, 'TOOL_NAME_RE is missing from agent-tools-api.ts');
  assert.ok(serverRe, '_NAME_RE is missing from src/routes/tools.py');
  assert.equal(clientRe[1], serverRe[1], 'the client would accept a name the server refuses');

  const clientMax = client.match(/TOOL_DESCRIPTION_MAX = (\d+)/);
  const serverMax = server.match(/_DESCRIPTION_MAX = (\d+)/);
  assert.ok(clientMax && serverMax);
  assert.equal(clientMax[1], serverMax[1], 'description limits disagree');
});
