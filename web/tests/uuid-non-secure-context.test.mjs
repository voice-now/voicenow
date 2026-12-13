/**
 * `randomUuid` must work outside a secure context.
 *
 * A self-hosted install opened over plain HTTP on a LAN/Tailscale address is
 * not a secure context, so `crypto.randomUUID` is undefined there. Building the
 * onboarding template's idempotency id with it threw `TypeError:
 * crypto.randomUUID is not a function` and the wizard showed "Could not save
 * yet." without ever sending a request.
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import { randomUuid } from '../lib/uuid.ts';

const V4 = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;

function withCrypto(overrides, run) {
  const crypto = globalThis.crypto;
  const saved = {};
  for (const [key, value] of Object.entries(overrides)) {
    saved[key] = crypto[key];
    Object.defineProperty(crypto, key, { value, configurable: true, writable: true });
  }
  try {
    return run();
  } finally {
    for (const [key, value] of Object.entries(saved)) {
      Object.defineProperty(crypto, key, { value, configurable: true, writable: true });
    }
  }
}

test('randomUuid returns an RFC 4122 v4 uuid', () => {
  const value = randomUuid();
  assert.match(value, V4);
});

test('randomUuid returns a different value each call', () => {
  const values = new Set(Array.from({ length: 100 }, () => randomUuid()));
  assert.equal(values.size, 100);
});

test('randomUuid still works when crypto.randomUUID is unavailable (plain-HTTP origin)', () => {
  const value = withCrypto({ randomUUID: undefined }, () => randomUuid());
  assert.match(value, V4);
});

test('randomUuid falls back to Math.random when no CSPRNG is exposed at all', () => {
  const value = withCrypto({ randomUUID: undefined, getRandomValues: undefined }, () => randomUuid());
  assert.match(value, V4);
});

test('randomUuid keeps the v4 version and variant bits under the fallback', () => {
  for (let index = 0; index < 64; index += 1) {
    const value = withCrypto({ randomUUID: undefined }, () => randomUuid());
    assert.equal(value[14], '4');
    assert.ok('89ab'.includes(value[19]));
  }
});
