import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import test from 'node:test';
import ts from 'typescript';

// META-ES-20261126: katalog kanal harus jujur — hanya WhatsApp yang bisa
// dihubungkan sekarang; Messenger/Instagram masih direncanakan (fase 2).
const source = readFileSync(new URL('../lib/channels.ts', import.meta.url), 'utf8');
const {outputText} = ts.transpileModule(source, {compilerOptions: {module:ts.ModuleKind.ESNext,target:ts.ScriptTarget.ES2022}});
const {CHANNEL_OPTIONS} = await import('data:text/javascript;base64,'+Buffer.from(outputText).toString('base64'));

test('lists each channel exactly once in a stable order', () => {
  assert.deepEqual(CHANNEL_OPTIONS.map(({id}) => id), ['whatsapp', 'messenger', 'instagram']);
});

test('only WhatsApp is available; Messenger and Instagram are planned', () => {
  assert.deepEqual(CHANNEL_OPTIONS.filter(({status}) => status === 'available').map(({id}) => id), ['whatsapp']);
  assert.deepEqual(CHANNEL_OPTIONS.filter(({status}) => status === 'planned').map(({id}) => id), ['messenger', 'instagram']);
  for (const channel of CHANNEL_OPTIONS) {
    assert.ok(['available', 'planned'].includes(channel.status), `${channel.id}: status tidak dikenal`);
    assert.ok(channel.icon === undefined || typeof channel.icon === 'string', `${channel.id}: icon harus string bila diisi`);
  }
});
