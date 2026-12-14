// Sales Lite lead tags in the Inbox view model: labels, tones, aria and filter.
// Run: node --test web/tests/inbox-lead-tags.test.mjs
import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { createRequire } from 'node:module';

const WEB_DIR = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const ts = createRequire(path.join(WEB_DIR, 'package.json'))('typescript');

function loadTs(rel) {
  const src = fs.readFileSync(path.join(WEB_DIR, rel), 'utf8');
  const js = ts.transpileModule(src, {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020 },
  }).outputText;
  const mod = { exports: {} };
  new Function('module', 'exports', 'require', js)(mod, mod.exports, () => ({}));
  return mod.exports;
}

const V = loadTs('lib/inbox-view.ts');

function conversation(overrides = {}) {
  return {
    conversation_id: '628111222333',
    channel: 'whatsapp',
    mode: 'ai',
    state: 'ai_handling',
    generation: 1,
    title: '+62 811-1222-333',
    assignee: null,
    handoff_reason: null,
    handoff_category: null,
    waiting_since: '2026-12-01T11:58:00Z',
    lead_tag: null,
    lead_context: null,
    ...overrides,
  };
}

test('every lead tag has a human label and a token tone', () => {
  assert.equal(V.leadTagLabel('hot'), 'Hot');
  assert.equal(V.leadTagLabel('warm'), 'Warm');
  assert.equal(V.leadTagLabel('not_interested'), 'Not Interested');
  assert.equal(V.leadTagLabel('qualified'), 'Qualified');
  assert.equal(V.leadTagTone('hot'), 'hot');
  assert.equal(V.leadTagTone('warm'), 'warm');
  assert.equal(V.leadTagTone('not_interested'), 'neutral');
  assert.equal(V.leadTagTone('qualified'), 'qualified');
});

test('an absent or unknown tag renders nothing instead of guessing', () => {
  assert.equal(V.leadTagLabel(null), null);
  assert.equal(V.leadTagLabel(undefined), null);
  assert.equal(V.leadTagLabel(''), null);
  assert.equal(V.leadTagLabel('bogus'), null);
  assert.equal(V.leadTagTone('bogus'), null);
  assert.equal(V.leadTagAriaLabel(null), 'Lead status: not classified');
});

test('lead badge aria labels name the status, never colour alone', () => {
  assert.equal(V.leadTagAriaLabel('hot'), 'Lead status: Hot');
  assert.equal(V.leadTagAriaLabel('not_interested'), 'Lead status: Not Interested');
});

test('lead tag filter keeps all rows for "all" and matches one tag otherwise', () => {
  const hot = conversation({ lead_tag: 'hot' });
  const warm = conversation({ conversation_id: '628111222444', lead_tag: 'warm' });
  assert.equal(V.matchesLeadTag(hot, 'all'), true);
  assert.equal(V.matchesLeadTag(warm, 'all'), true);
  assert.equal(V.matchesLeadTag(hot, 'hot'), true);
  assert.equal(V.matchesLeadTag(warm, 'hot'), false);
  assert.equal(V.matchesLeadTag(conversation(), 'hot'), false);
});

test('lead tags never hide the existing state badge rules', () => {
  const row = conversation({ lead_tag: 'hot', state: 'needs_human' });
  assert.equal(V.stateLabel(row.state), 'Needs a human');
  assert.equal(V.stateTone(row.state), 'amber');
  assert.equal(V.leadTagLabel(row.lead_tag), 'Hot');
});
