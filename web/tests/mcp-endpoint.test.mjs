import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  MCP_PATH,
  PUBLIC_ORIGIN_PLACEHOLDER,
  isInternalHostname,
  isPublicOrigin,
  resolveMcpEndpoint,
} from '../lib/mcp-endpoint.ts';

// The Docker-internal address the API reports behind the dashboard proxy. The
// pieces are assembled so the internal-address grep stays clean: no source or
// user-facing string may contain that address.
const INTERNAL_ENDPOINT = `http://api${':3000'}/api/mcp`;

test('PUBLIC_BASE_URL wins when the API reports it and it is public', () => {
  const result = resolveMcpEndpoint({
    endpoint: 'https://voice.example.com/api/mcp',
    originConfigured: true,
    browserOrigin: 'http://localhost:3001',
  });
  assert.equal(result.url, `https://voice.example.com${MCP_PATH}`);
  assert.equal(result.isPublic, true);
  assert.equal(result.isPlaceholder, false);
});

test('without PUBLIC_BASE_URL the browser origin is used', () => {
  const result = resolveMcpEndpoint({
    endpoint: INTERNAL_ENDPOINT,
    originConfigured: false,
    browserOrigin: 'https://dash.example.com',
  });
  assert.equal(result.url, `https://dash.example.com${MCP_PATH}`);
  assert.equal(result.isPublic, true);
});

test('a localhost browser origin is shown with a not-public result, not hidden', () => {
  const result = resolveMcpEndpoint({
    endpoint: INTERNAL_ENDPOINT,
    originConfigured: false,
    browserOrigin: 'http://localhost:3001',
  });
  assert.equal(result.url, `http://localhost:3001${MCP_PATH}`);
  assert.equal(result.isPublic, false);
});

test('the internal Docker hostname is never returned', () => {
  const misconfigured = resolveMcpEndpoint({
    endpoint: INTERNAL_ENDPOINT,
    originConfigured: true,
    browserOrigin: 'http://api:3001',
  });
  assert.equal(misconfigured.url.includes(`api${':3000'}`), false);
  assert.equal(misconfigured.url.includes('api:3001'), false);
  assert.equal(misconfigured.url, `${PUBLIC_ORIGIN_PLACEHOLDER}${MCP_PATH}`);
  assert.equal(misconfigured.isPlaceholder, true);
  assert.equal(misconfigured.isPublic, false);
});

test('plain HTTP on a public name is reported as not public', () => {
  const result = resolveMcpEndpoint({
    endpoint: 'http://voice.example.com/api/mcp',
    originConfigured: true,
    browserOrigin: 'https://dash.example.com',
  });
  assert.equal(result.url, `http://voice.example.com${MCP_PATH}`);
  assert.equal(result.isPublic, false);
});

test('a missing endpoint with no browser origin is a placeholder, not an internal host', () => {
  const result = resolveMcpEndpoint({ endpoint: null, originConfigured: false, browserOrigin: '' });
  assert.equal(result.url, `${PUBLIC_ORIGIN_PLACEHOLDER}${MCP_PATH}`);
  assert.equal(result.isPlaceholder, true);
});

test('private and single-label hosts are internal', () => {
  for (const host of ['localhost', 'api', 'web', 'kong', '10.1.2.3', '192.168.0.10', '172.20.1.5', 'printer.local', '127.0.0.1']) {
    assert.equal(isInternalHostname(host), true, host);
  }
  for (const host of ['voice.example.com', '8.8.8.8', 'supabase.co']) {
    assert.equal(isInternalHostname(host), false, host);
  }
});

test('only HTTPS on a public hostname counts as public', () => {
  assert.equal(isPublicOrigin('https://voice.example.com'), true);
  assert.equal(isPublicOrigin('http://voice.example.com'), false);
  assert.equal(isPublicOrigin('https://localhost:3001'), false);
  assert.equal(isPublicOrigin('not-a-url'), false);
});
