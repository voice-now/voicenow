// AI-first Inbox view model: ownership, filters, waiting time, channel chips.
// Run: node --test web/tests/inbox-ai-first.test.mjs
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

const NOW = Date.parse('2026-12-01T12:00:00Z');

function conversation(overrides = {}) {
  return {
    conversation_id: 'site-local:abcdef1234567890',
    channel: 'webchat',
    mode: 'ai',
    state: 'ai_handling',
    generation: 1,
    title: 'Web visitor 567890',
    assignee: null,
    handoff_reason: null,
    handoff_category: null,
    waiting_since: '2026-12-01T11:58:00Z',
    last_message: 'Do you deliver?',
    last_message_at: '2026-12-01T11:58:00Z',
    last_sender: 'customer',
    ...overrides,
  };
}

test('channel chips label every first-class channel', () => {
  assert.equal(V.channelLabel('webchat'), 'Web chat');
  assert.equal(V.channelLabel('whatsapp'), 'WhatsApp');
  assert.equal(V.channelShort('webchat'), 'Web');
  assert.equal(V.channelShort('whatsapp'), 'WA');
});

test('owner is AI, a named staff member, or explicitly unassigned', () => {
  assert.equal(V.ownerLabel(conversation()), 'AI');
  assert.equal(V.ownerInitials(conversation()), 'AI');
  assert.equal(
    V.ownerLabel(conversation({ state: 'human', assignee: { id: 'u1', name: 'Ada Lovelace', initials: 'AL' } })),
    'Ada Lovelace',
  );
  assert.equal(V.ownerInitials(conversation({ state: 'human', assignee: { id: 'u1', name: 'Ada', initials: 'AL' } })), 'AL');
  assert.equal(V.ownerLabel(conversation({ state: 'needs_human' })), 'Unassigned');
});

test('state badges use words, tones and an aria label', () => {
  assert.equal(V.stateLabel('ai_handling'), 'AI handling');
  assert.equal(V.stateLabel('needs_human'), 'Needs a human');
  assert.equal(V.stateTone('needs_human'), 'amber');
  assert.equal(V.stateTone('closed'), 'gray');
  assert.equal(V.stateAriaLabel('human'), 'Conversation status: Human handling');
});

test('waiting time is relative and never negative', () => {
  assert.equal(V.waitingLabel('2026-12-01T11:59:30Z', NOW), 'now');
  assert.equal(V.waitingLabel('2026-12-01T11:58:00Z', NOW), '2m');
  assert.equal(V.waitingLabel('2026-12-01T09:00:00Z', NOW), '3h');
  assert.equal(V.waitingLabel('2026-11-29T12:00:00Z', NOW), '2d');
  assert.equal(V.waitingLabel('2026-12-02T00:00:00Z', NOW), 'now');
  assert.equal(V.waitingLabel(null, NOW), '—');
});

test('filters match the five visible tabs', () => {
  const mine = conversation({ state: 'human', assignee: { id: 'me', name: 'Me', initials: 'ME' } });
  const needs = conversation({ state: 'needs_human', handoff_reason: 'human_requested' });
  const ai = conversation();
  const closed = conversation({ state: 'closed' });
  assert.deepEqual(V.FILTERS.map((f) => f.key), ['all', 'needs_you', 'mine', 'ai_handling', 'closed']);
  assert.equal(V.matchesFilter(needs, 'needs_you', 'me'), true);
  assert.equal(V.matchesFilter(mine, 'mine', 'me'), true);
  assert.equal(V.matchesFilter(ai, 'mine', 'me'), false);
  assert.equal(V.matchesFilter(ai, 'ai_handling', 'me'), true);
  assert.equal(V.matchesFilter(closed, 'closed', 'me'), true);
  assert.equal(V.matchesFilter(closed, 'all', 'me'), true);
});

test('channel filter and search are combined without duplicates', () => {
  const wa = conversation({ conversation_id: '628111222333', channel: 'whatsapp', title: 'Sam' });
  const web = conversation();
  const items = [wa, web];
  assert.equal(V.matchesChannel(wa, 'all'), true);
  assert.equal(V.matchesChannel(wa, 'webchat'), false);
  assert.equal(V.matchesSearch(wa, 'sam'), true);
  assert.equal(V.matchesSearch(wa, '62811'), true);
  assert.equal(V.matchesSearch(web, 'deliver'), true);
  assert.deepEqual(V.visibleConversations(items, 'all', 'whatsapp', '', null), [wa]);
});

test('needs-you rows sort before newest AI rows', () => {
  const oldNeeds = conversation({ state: 'needs_human', last_message_at: '2026-11-01T00:00:00Z' });
  const freshAi = conversation({ conversation_id: 'x', last_message_at: '2026-12-01T00:00:00Z' });
  const sorted = V.sortConversations([freshAi, oldNeeds]);
  assert.equal(sorted[0], oldNeeds);
});

test('keyboard index walks the list and clamps at both ends', () => {
  assert.equal(V.nextIndex(-1, 3, 1), 0);
  assert.equal(V.nextIndex(0, 3, -1), 0);
  assert.equal(V.nextIndex(2, 3, 1), 2);
  assert.equal(V.nextIndex(-1, 0, 1), -1);
});

test('handoff reasons map to the four labels shown in the context column', () => {
  assert.equal(V.handoffCategoryLabel('usage_limit'), 'Usage limit reached');
  assert.equal(V.handoffCategoryLabel('customer_asked'), 'Customer asked for a person');
  assert.equal(V.handoffCategoryLabel('out_of_scope'), 'Out of scope');
  assert.equal(V.handoffCategoryLabel('error'), 'Agent error');
  assert.equal(V.handoffCategoryLabel(null), 'Agent error');
});

test('inbox page flush tanpa panel bersarang dan merender inspector hanya saat ada seleksi', () => {
  const page = fs.readFileSync(
    path.join(WEB_DIR, 'app', '(app)', 'inbox', 'page.tsx'),
    'utf8',
  );
  assert.doesNotMatch(page, /className="panel inbox-ai-workspace"/, 'workspace inbox tidak boleh dibungkus .panel');
  assert.doesNotMatch(page, /Pick a conversation to see contact details/i);
  assert.match(page, /<div className="flex h-full min-h-0 flex-col bg-card">/);
  assert.match(page, /data-testid="inbox-ai-workspace"/);
  assert.match(page, /data-has-selection=\{selected \? 'true' : 'false'\}/);
  assert.match(
    page,
    /\{selected && \(\s*<aside className="inbox-ai-pane inbox-ai-context"/,
    'aside.inbox-ai-context hanya dirender saat selected ada',
  );
  assert.match(page, /<ConsoleEmptyIllustration\s+kind="empty"/);
});

test('inbox page menghormati ?filter= dan memetakan legacy needs_human ke needs_you', () => {
  const page = fs.readFileSync(
    path.join(WEB_DIR, 'app', '(app)', 'inbox', 'page.tsx'),
    'utf8',
  );
  assert.match(page, /sp\.get\('filter'\)/);
  assert.match(page, /value === 'needs_human'[\s\S]{0,40}return 'needs_you'/);
});
