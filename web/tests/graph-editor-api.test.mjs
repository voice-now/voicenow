/**
 * Run 3a — the graph API client's testable seam.
 *
 * The client itself is `apiFetch`; what this run adds is the request shape and
 * the `{errors: [{path, message}]}` envelope. Both are exercised here with a
 * stub transport, so the contract is pinned without a browser or a live tenant.
 */
import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { createRequire } from 'node:module';

const web = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const ts = createRequire(path.join(web, 'package.json'))('typescript');

const calls = [];
const stub = {
  apiFetch: async (url, opts = {}) => {
    calls.push({ url, opts });
    return { ok: true };
  },
};

const source = fs.readFileSync(path.join(web, 'lib/flow/graph-api.ts'), 'utf8');
const js = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020 },
}).outputText;
const mod = { exports: {} };
new Function('module', 'exports', 'require', js)(mod, mod.exports, (specifier) => {
  if (specifier === '@/lib/api') return stub;
  throw new Error(`unexpected import ${specifier}`);
});
const { parseGraphErrors, graphErrorFallback, fetchFlowGraph, saveFlowGraph, migrateFlowGraph } =
  mod.exports;

function apiError(detail) {
  const error = new Error('HTTP 400');
  error.detail = detail;
  return error;
}

test('parseGraphErrors reads the top-level {errors} envelope', () => {
  const detail = JSON.stringify({
    errors: [
      { path: 'nodes[1].channel', message: 'channel must be one of customer, team' },
      { path: 'nodes[1].edges[0].forward_condition', message: 'forward_condition must be an object' },
    ],
  });
  assert.deepEqual(parseGraphErrors(apiError(detail)), [
    { path: 'nodes[1].channel', message: 'channel must be one of customer, team' },
    { path: 'nodes[1].edges[0].forward_condition', message: 'forward_condition must be an object' },
  ]);
});

test('parseGraphErrors also reads the FastAPI {detail: {errors}} envelope', () => {
  const detail = JSON.stringify({
    detail: { errors: [{ path: 'nodes[0].type', message: 'unknown node type' }] },
  });
  assert.deepEqual(parseGraphErrors(apiError(detail)), [
    { path: 'nodes[0].type', message: 'unknown node type' },
  ]);
});

test('parseGraphErrors refuses malformed bodies instead of inventing entries', () => {
  assert.deepEqual(parseGraphErrors(apiError('not json')), []);
  assert.deepEqual(parseGraphErrors(apiError('')), []);
  assert.deepEqual(parseGraphErrors(new Error('no detail')), []);
  assert.deepEqual(
    parseGraphErrors(apiError(JSON.stringify({ errors: [{ path: 1 }, { message: 'x' }, null] }))),
    [],
  );
});

test('graphErrorFallback keeps the server sentence when there is no envelope', () => {
  assert.equal(graphErrorFallback(apiError('could not save the graph'), 'fallback'), 'could not save the graph');
  assert.equal(graphErrorFallback(new Error('x'), 'fallback'), 'fallback');
  assert.equal(graphErrorFallback(apiError(''), 'fallback'), 'fallback');
});

test('the client asks for the graph view and saves only flow_graph', async () => {
  calls.length = 0;
  await fetchFlowGraph();
  assert.deepEqual(calls[0], {
    url: '/api/agents/me/flow',
    opts: { params: { format: 'graph' } },
  });

  const graph = { version: 2, nodes: {}, edges: {} };
  await saveFlowGraph(graph);
  assert.equal(calls[1].url, '/api/agents/me/flow');
  assert.equal(calls[1].opts.method, 'PATCH');
  assert.deepEqual(JSON.parse(calls[1].opts.body), { flow_graph: graph });
  assert.equal(calls[1].opts.fullErrorBody, true, 'the whole envelope is needed for field paths');

  await migrateFlowGraph(true);
  assert.equal(calls[2].url, '/api/agents/me/flow/migrate');
  assert.equal(calls[2].opts.method, 'POST');
  assert.deepEqual(JSON.parse(calls[2].opts.body), { apply: true });
});
