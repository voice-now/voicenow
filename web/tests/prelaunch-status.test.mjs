// No browser or server needed: exercise the fail-closed API contract.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { admissionClosed, readClosedCache, writeClosedCache } from '../lib/prelaunch-status.ts';

test('only an explicit false opens the presentation gate', () => {
  assert.equal(admissionClosed({ enabled: false }), false);
  for (const value of [null, undefined, false, 0, [], {}, { enabled: true },
    { enabled: 'false' }, { enabled: 0 }, { enabled: null }]) {
    assert.equal(admissionClosed(value), true);
  }
});

function fakeStorage() {
  const map = new Map();
  return {
    getItem: (k) => (map.has(k) ? map.get(k) : null),
    setItem: (k, v) => map.set(k, String(v)),
  };
}

test('cache round-trips the last successful verdict', () => {
  const storage = fakeStorage();
  assert.equal(readClosedCache(storage), null); // tanpa cache → null (fail-closed)
  writeClosedCache(false, storage);
  assert.equal(readClosedCache(storage), false);
  writeClosedCache(true, storage);
  assert.equal(readClosedCache(storage), true);
});

test('cache rejects malformed, foreign, and expired payloads', () => {
  const storage = fakeStorage();
  const key = 'vn.prelaunch.ui.closed';
  // TTL 8 jam (FORM-UX 1 Nov): 9 jam lalu = kedaluwarsa; 7 jam lalu = masih segar.
  const expired = JSON.stringify({ closed: false, at: Date.now() - 9 * 60 * 60 * 1000 });
  for (const raw of ['not json', JSON.stringify({ nope: 1 }), JSON.stringify({ closed: 'false', at: Date.now() }), expired]) {
    storage.setItem(key, raw);
    assert.equal(readClosedCache(storage), null, raw);
  }
  storage.setItem(key, JSON.stringify({ closed: false, at: Date.now() - 7 * 60 * 60 * 1000 })); // 7 jam lalu → segar
  assert.equal(readClosedCache(storage), false);
});

test('uncertainty does not become a confirmed coming soon verdict', async () => {
  const { displayVerdict } = await import('../lib/prelaunch-status.ts');
  assert.equal(displayVerdict({ enabled: true, status: 'unknown' }), null);
  assert.equal(displayVerdict({ enabled: true }), true);
  assert.equal(displayVerdict({ enabled: false }), false);
  assert.equal(displayVerdict({ enabled: 'false' }), null);
});
