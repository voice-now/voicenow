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

test('inbox 3-pane: shared provider, Panel 2 queue pane, and Panel 3 workspace split cleanly', () => {
  const page = fs.readFileSync(
    path.join(WEB_DIR, 'app', '(app)', 'inbox', 'page.tsx'),
    'utf8',
  );
  const store = fs.readFileSync(
    path.join(WEB_DIR, 'components', 'inbox', 'inbox-workspace-store.tsx'),
    'utf8',
  );
  const queue = fs.readFileSync(
    path.join(WEB_DIR, 'components', 'inbox', 'inbox-queue-pane.tsx'),
    'utf8',
  );
  assert.match(store, /export function InboxWorkspaceProvider/, 'provider must be exported');
  assert.match(store, /export function useInboxWorkspaceOptional\(\)/, 'optional hook must be exported');
  assert.match(store, /export function useInboxWorkspace\(\)/, 'strict hook must be exported');
  assert.match(store, /enabled: active &&/, 'active must gate Inbox API queries');

  assert.doesNotMatch(page, /className="panel inbox-ai-workspace"/, 'workspace inbox tidak boleh dibungkus .panel');
  assert.doesNotMatch(page, /Pick a conversation to see contact details/i);
  assert.match(page, /<div className="flex h-full min-h-0 flex-col bg-card">/);
  assert.match(page, /data-testid="inbox-ai-workspace"/);
  assert.match(page, /data-has-selection=\{selected \? 'true' : 'false'\}/);
  assert.match(page, /\{selected && detailsOpen && \(/, 'inspector hanya dirender saat selected dan details terbuka');
  assert.match(page, /inbox-ai-context/, 'aside.inbox-ai-context harus tersedia');
  assert.match(page, /<ConsoleEmptyIllustration kind="empty"/);
  assert.match(page, /<InboxWorkspaceProvider active>/, 'page needs a standalone provider fallback');
  assert.match(page, /min-\[901px\]:hidden/, 'mobile queue fallback must hide at desktop width');
  assert.match(page, /data-testid="inbox-details-toggle"/, 'details drawer toggle lives in the thread header');

  assert.match(queue, /export function InboxQueuePane/, 'queue pane must be exported for Panel 2');
  assert.match(queue, /role="listbox"/);
  assert.match(queue, /ArrowDown[\s\S]{0,120}moveInList\(1\)/);
  assert.match(queue, /data-testid=\{`inbox-filter-\$\{tab\.key\}`\}/);
  assert.match(queue, /data-testid="inbox-channel-all"/);
  assert.match(queue, /data-testid=\{`inbox-channel-\$\{value\}`\}/);
});

test('inbox menghormati ?filter= dan memetakan legacy needs_human ke needs_you', () => {
  const store = fs.readFileSync(
    path.join(WEB_DIR, 'components', 'inbox', 'inbox-workspace-store.tsx'),
    'utf8',
  );
  assert.match(store, /readLocationParam\('filter'\)/);
  assert.match(store, /readLocationParam\('c'\)/);
  assert.match(store, /value === 'needs_human'[\s\S]{0,40}return 'needs_you'/);
  assert.match(store, /window\.history\.replaceState/, 'selection keeps the URL shareable');
});

test('settings is tab-free with a vertical Panel 2 nav and mobile-only select', () => {
  const settings = fs.readFileSync(
    path.join(WEB_DIR, 'app', '(app)', 'settings', 'page.tsx'),
    'utf8',
  );
  const nav = fs.readFileSync(
    path.join(WEB_DIR, 'components', 'app-shell', 'settings-nav-pane.tsx'),
    'utf8',
  );
  assert.doesNotMatch(settings, /from '@\/components\/ui\/tabs'/);
  assert.doesNotMatch(settings, /<Tabs[\s>]/);
  assert.doesNotMatch(settings, /TabsList|TabsTrigger|TabsContent/);
  assert.match(settings, /min-\[901px\]:hidden/);
  assert.match(settings, /data-testid="settings-section-select"/);
  for (const key of ['business', 'channels', 'agents', 'model', 'team', 'privacy', 'help']) {
    assert.match(settings, new RegExp(`id="set-${key}"`));
    assert.match(settings, new RegExp(`data-section="${key}"`));
  }
  assert.match(nav, /export function SettingsNavPane/);
  assert.match(nav, /queryKey: \['team-self'\]/);
  assert.match(nav, /vn-settings-section/);
  assert.match(nav, /hashchange/);
  assert.match(nav, /if \(isOwner\) \{/);
});

test('overview nav pane and pages provide dashboard/setup anchors and setup quick links', () => {
  const pane = fs.readFileSync(
    path.join(WEB_DIR, 'components', 'dashboard', 'overview-nav-pane.tsx'),
    'utf8',
  );
  const dashboard = fs.readFileSync(
    path.join(WEB_DIR, 'app', '(app)', 'dashboard', 'page.tsx'),
    'utf8',
  );
  const setup = fs.readFileSync(
    path.join(WEB_DIR, 'app', '(app)', 'setup', 'page.tsx'),
    'utf8',
  );
  assert.match(pane, /export function OverviewNavPane/);
  assert.match(pane, /mode: 'dashboard' \| 'setup'/);
  assert.match(pane, /useActivation\(\)/);
  assert.match(pane, /useAgentMe\(\)/);
  for (const label of ['Workspace & Agent', 'AI Model & MCP', 'Meta & WhatsApp', 'Publish & Test']) {
    assert.match(pane, new RegExp(label.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')));
  }
  for (const href of ['/start/model', '/setup#meta-wizard', '/setup#mcp-setup', '/agents/config']) {
    assert.match(pane, new RegExp(href.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')));
  }
  for (const anchor of ['dash-overview', 'dash-channels', 'dash-activity', 'dash-usage']) {
    assert.match(pane, new RegExp(`#${anchor}`));
    assert.match(dashboard, new RegExp(`id="${anchor}"`));
  }
  assert.match(setup, /id="meta-wizard"/);
  assert.match(setup, /id="mcp-setup"/);
});
