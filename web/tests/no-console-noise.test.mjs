// Regression for BUG-7: client code must not call removed/commercial routes on
// ordinary page loads (401 /api/demo/status, 404 /api/support/conversation,
// 404 /api/integrations/meta/signup/status).
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const WEB_DIR = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const read = (rel) => readFileSync(path.join(WEB_DIR, rel), 'utf8');

test('no /api/demo/status probe on public auth pages', () => {
  const provider = read('components/marketing/call-session-provider.tsx');
  const hook = read('hooks/use-call-session.ts');
  assert.doesNotMatch(provider, /fetch\([^)]*\/api\/demo\/status/);
  assert.doesNotMatch(hook, /fetch\([^)]*\/api\/demo\/status/);
});

test('support widget does not poll the removed conversation endpoint on every page', () => {
  const widget = read('components/support/support-widget.tsx');
  assert.match(widget, /if \(!open \|\| !hasTeamConversation\) return;/);
  assert.doesNotMatch(widget, /setInterval\(\(\) => void refresh\(open\), open \? 5_000 : 30_000\)/);
});

test('meta signup status reads the existing owner Meta endpoint, not the removed route', () => {
  const signup = read('components/integrations/meta-signup.tsx');
  const channels = read('components/settings/channels-integrations-section.tsx');
  assert.doesNotMatch(signup, /apiFetch[^)]*\/signup\/status/);
  assert.match(signup, /apiFetch<\{[\s\S]*connected\?: boolean \| null;[\s\S]*verified\?: boolean \| null;[\s\S]*mode\?: MetaSignupMode \| null;[\s\S]*\}>\(root\)/);
  assert.doesNotMatch(channels, /useMetaSignupStatus/);
});
