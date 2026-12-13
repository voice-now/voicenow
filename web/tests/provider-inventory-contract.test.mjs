import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import assert from 'node:assert/strict';

const root = new URL('..', import.meta.url);
const component = readFileSync(
  new URL('../components/integrations/provider-status-panel.tsx', import.meta.url),
  'utf8',
);
const en = readFileSync(
  new URL('../lib/i18n/dictionaries/agent-config.en.ts', import.meta.url),
  'utf8',
);
const id = readFileSync(
  new URL('../lib/i18n/dictionaries/agent-config.id.ts', import.meta.url),
  'utf8',
);

test('provider inventory is read-only and uses the existing agentConfig dictionary', () => {
  assert.match(component, /useT\(\)/);
  assert.match(component, /t\.agentConfig\.providers/);
  assert.match(component, /voice_calls/);
  assert.match(component, /catalogNotChecked/);
  assert.match(component, /inferenceNotTested/);
  assert.match(component, /callsUnsupported/);
  assert.match(component, /notTested/);
  assert.match(component, /callEntryFailClosed/);
  assert.match(component, /voiceNotesSeparate/);

  assert.doesNotMatch(component, /<button\b/i);
  assert.doesNotMatch(component, /onClick=/);
  assert.doesNotMatch(component, /<Select\b/);
  assert.doesNotMatch(component, /dangerouslySetInnerHTML/);
  assert.doesNotMatch(component, /https?:\/\/|wss?:\/\//);
  assert.doesNotMatch(component, /\.reason\b/);
  assert.doesNotMatch(component, /Self-hosted pipelines detected/);
});

test('EN and ID copy keep configured, supported and tested distinct', () => {
  for (const source of [en, id]) {
    for (const key of [
      'chatTitle',
      'liveCallsTitle',
      'callEntryFailClosed',
      'realtimePath',
      'cascadePath',
      'adaptersConfigured',
      'adaptersMissing',
      'callsSupported',
      'callsUnsupported',
      'tested',
      'notTested',
      'availableForCalls',
      'unavailableForCalls',
      'catalogNotChecked',
      'inferenceNotTested',
      'mediaBridgeUnavailable',
      'voiceNotesSeparate',
    ]) {
      assert.match(source, new RegExp(`\\b${key}:`), `${key} must exist`);
    }
  }
});

test('the panel has stable inventory test ids', () => {
  assert.ok(root);
  for (const idName of [
    'provider-status-chat',
    'provider-status-live-calls',
  ]) {
    assert.match(component, new RegExp(`data-testid="${idName}"`));
  }
});
