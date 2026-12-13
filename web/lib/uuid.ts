/**
 * RFC 4122 v4 UUID that also works outside a secure context.
 *
 * `crypto.randomUUID` is only exposed in secure contexts — HTTPS, or plain
 * HTTP on `localhost`/`127.0.0.1`. A self-hosted install opened over plain
 * HTTP on a LAN or private overlay address (`http://198.51.100.10:3001`) is *not* a
 * secure context, so calling `crypto.randomUUID()` there throws
 * `TypeError: crypto.randomUUID is not a function`. That turned the onboarding
 * template step into a dead end: the idempotency id was built before the
 * request, the throw landed in the generic catch, and the person saw
 * "Could not save yet." with no request ever sent.
 *
 * `crypto.getRandomValues` *is* available in those contexts, so the same UUID
 * v4 is assembled from 16 random bytes. Both paths produce a well-formed v4.
 */

/** Random bytes from the platform CSPRNG, or Math.random only if none exists. */
function randomBytes(length: number): Uint8Array {
  const bytes = new Uint8Array(length);
  const source = typeof globalThis !== 'undefined' ? globalThis.crypto : undefined;
  if (source && typeof source.getRandomValues === 'function') {
    source.getRandomValues(bytes);
    return bytes;
  }
  for (let index = 0; index < length; index += 1) {
    bytes[index] = Math.floor(Math.random() * 256);
  }
  return bytes;
}

/**
 * A v4 UUID. Prefers the platform implementation and falls back to
 * `getRandomValues`, so callers never need a secure context.
 */
export function randomUuid(): string {
  const source = typeof globalThis !== 'undefined' ? globalThis.crypto : undefined;
  if (source && typeof source.randomUUID === 'function') {
    try {
      return source.randomUUID();
    } catch {
      // Fall through to the getRandomValues path below.
    }
  }
  const bytes = randomBytes(16);
  bytes[6] = (bytes[6] & 0x0f) | 0x40; // version 4
  bytes[8] = (bytes[8] & 0x3f) | 0x80; // variant 10xx
  const hex = Array.from(bytes, (byte) => byte.toString(16).padStart(2, '0')).join('');
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
}
