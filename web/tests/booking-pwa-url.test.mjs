import assert from 'node:assert/strict';
import { test } from 'node:test';
import { getBookingPwaUrl } from '../lib/booking-pwa-url.ts';

// Keep the deployment default deterministic regardless of the caller's shell env.
function withDefault(value, fn) {
  const prev = process.env.NEXT_PUBLIC_BOOKING_URL;
  try {
    if (value === undefined) delete process.env.NEXT_PUBLIC_BOOKING_URL;
    else process.env.NEXT_PUBLIC_BOOKING_URL = value;
    return fn();
  } finally {
    if (prev === undefined) delete process.env.NEXT_PUBLIC_BOOKING_URL;
    else process.env.NEXT_PUBLIC_BOOKING_URL = prev;
  }
}

test('the configured local staff board wins', () => {
  const board = 'http://127.0.0.1:3100/board';
  assert.equal(getBookingPwaUrl(board), board);
});

test('without an override the local self-host default is used', () => {
  withDefault(undefined, () => {
    assert.equal(getBookingPwaUrl(''), 'http://localhost:8787');
  });
});

test('NEXT_PUBLIC_BOOKING_URL configures the deployment default', () => {
  withDefault('http://127.0.0.1:8787/', () => {
    assert.equal(getBookingPwaUrl(''), 'http://127.0.0.1:8787');
  });
});

test('an invalid or insecure remote override falls back to the default', () => {
  withDefault(undefined, () => {
    for (const value of ['invalid', 'javascript:void(0)', 'http://booking.example.test']) {
      assert.equal(getBookingPwaUrl(value), 'http://localhost:8787');
    }
  });
});
