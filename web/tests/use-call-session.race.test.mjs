// Race-condition tests for web/hooks/use-call-session.ts (ElevenLabs signed-URL D-24).
// Zero new dependencies: node:test + real hook code (transpiled in-memory
// with the repo's own typescript) + a minimal React hook shim + mocked
// WebSocket/media/fetch globals. Run: node --test web/tests/use-call-session.race.test.mjs
import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import Module from 'node:module';
import { createRequire } from 'node:module';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const WEB_DIR = path.resolve(__dirname, '..');
const HOOK_TS = path.join(WEB_DIR, 'hooks', 'use-call-session.ts');
const requireTs = createRequire(path.join(WEB_DIR, 'package.json'));
const ts = requireTs('typescript');

function abortError() {
  const e = new Error('This operation was aborted');
  e.name = 'AbortError';
  return e;
}

// ---- minimal React shim (useState/useRef/useCallback/useMemo/useEffect) ----
function createReact() {
  const R = {
    states: [], refs: [], memos: [], cbs: [], effects: [],
    n: { s: 0, r: 0, m: 0, c: 0, e: 0 },
    api: null,
    render() {
      R.n = { s: 0, r: 0, m: 0, c: 0, e: 0 };
      R.api = R.comp();
      for (const ef of R.effects) {
        const changed = !ef.ran || ef.deps === undefined ||
          ef.deps.length !== (ef.prev?.length ?? -1) ||
          ef.deps.some((d, i) => !Object.is(d, ef.prev[i]));
        if (changed) {
          try { ef.cleanup?.(); } catch {}
          ef.cleanup = ef.fn() || undefined;
          ef.prev = ef.deps;
          ef.ran = true;
        }
      }
    },
    unmount() {
      for (const ef of R.effects) { try { ef.cleanup?.(); } catch {} }
      R.effects = [];
    },
  };
  const same = (a, b) => a !== undefined && b !== undefined &&
    a.length === b.length && a.every((d, i) => Object.is(d, b[i]));
  R.react = {
    useState(init) {
      const i = R.n.s++;
      if (!(i in R.states)) R.states[i] = { v: typeof init === 'function' ? init() : init };
      const cell = R.states[i];
      return [cell.v, (v) => { cell.v = typeof v === 'function' ? v(cell.v) : v; R.render(); }];
    },
    useRef(init) {
      const i = R.n.r++;
      if (!(i in R.refs)) R.refs[i] = { current: init };
      return R.refs[i];
    },
    useCallback(fn, deps) {
      const i = R.n.c++;
      if (!(i in R.cbs) || !same(deps, R.cbs[i].deps)) R.cbs[i] = { fn, deps };
      return R.cbs[i].fn;
    },
    useMemo(fn, deps) {
      const i = R.n.m++;
      if (!(i in R.memos) || !same(deps, R.memos[i].deps)) R.memos[i] = { v: fn(), deps };
      return R.memos[i].v;
    },
    useEffect(fn, deps) {
      const i = R.n.e++;
      if (!(i in R.effects)) R.effects[i] = { fn, deps, prev: undefined, ran: false };
      else { R.effects[i].fn = fn; R.effects[i].deps = deps; }
    },
  };
  return R;
}

class MockTrack {
  constructor() { this.enabled = true; this.stopped = false; }
  getSettings() { return {}; }
  stop() { this.stopped = true; }
}
class MockStream {
  constructor() { this.tracks = [new MockTrack()]; }
  getTracks() { return this.tracks; }
  getAudioTracks() { return this.tracks; }
}
class MockWS {
  static instances = [];
  static OPEN = 1;
  static CLOSED = 3;
  constructor(url) {
    this.url = url;
    this.readyState = MockWS.OPEN;
    this.closed = false;
    this.sent = [];
    this.onopen = null;
    this.onmessage = null;
    this.onerror = null;
    this.onclose = null;
    MockWS.instances.push(this);
  }
  send(data) { this.sent.push(data); }
  close() {
    this.closed = true;
    this.readyState = MockWS.CLOSED;
  }
}

function deferred() {
  let r, j;
  const p = new Promise((res, rej) => { r = res; j = rej; });
  return { p, r, j };
}

const tick = () => new Promise((r) => setTimeout(r, 0));

function mountHook() {
  MockWS.instances = [];
  const R = createReact();
  const fetchCalls = [];
  const signedUrlCalls = [];
  const gumImpl = { fn: async () => new MockStream() };

  const savedGlobals = new Map();
  const takeGlobal = (name, value) => {
    savedGlobals.set(name, Object.getOwnPropertyDescriptor(globalThis, name));
    Object.defineProperty(globalThis, name, { value, writable: true, configurable: true, enumerable: false });
  };
  takeGlobal('window', {
    isSecureContext: true,
    location: { protocol: 'https:', hostname: 'localhost', origin: 'http://localhost' },
    devicePixelRatio: 1,
    setTimeout: (...a) => setTimeout(...a),
    clearTimeout: (...a) => clearTimeout(...a),
    setInterval: (...a) => setInterval(...a),
    clearInterval: (...a) => clearInterval(...a),
    dispatchEvent: () => true,
    addEventListener: () => {},
    removeEventListener: () => {},
  });
  takeGlobal('navigator', {
    mediaDevices: {
      getUserMedia: (...a) => gumImpl.fn(...a),
      enumerateDevices: async () => [],
      addEventListener: () => {},
      removeEventListener: () => {},
    },
  });
  takeGlobal('WebSocket', MockWS);
  takeGlobal('AudioContext', class {
    currentTime = 0;
    destination = {};
    resume() { return Promise.resolve(); }
    close() { return Promise.resolve(); }
    createMediaStreamSource() { return { connect: () => {}, disconnect: () => {} }; }
    createAnalyser() { return { fftSize: 0, smoothingTimeConstant: 0, frequencyBinCount: 8, getByteTimeDomainData: (a) => a.fill(128) }; }
    createScriptProcessor() { return { connect: () => {}, disconnect: () => {}, onaudioprocess: null }; }
    createGain() { return { gain: { value: 1 }, connect: () => {} }; }
  });
  takeGlobal('HTMLCanvasElement', class {});
  const origWarn = console.warn;
  const visualizerWarnings = [];
  console.warn = (...a) => { visualizerWarnings.push(a.map(String).join(' ')); };
  takeGlobal('requestAnimationFrame', () => 0);
  takeGlobal('cancelAnimationFrame', () => {});
  takeGlobal('fetch', (url, opts = {}) => {
    const call = { url, signal: opts.signal, headers: opts.headers };
    fetchCalls.push(call);
    if (String(url).includes('/signed-url')) signedUrlCalls.push(call);
    const d = deferred();
    const { signal } = opts;
    if (signal?.aborted) { d.j(abortError()); }
    else signal?.addEventListener('abort', () => d.j(abortError()));
    call.resolve = d.r;
    call.reject = d.j;
    if (!String(url).includes('/signed-url')) d.r({ ok: false, json: async () => null });
    return d.p;
  });

  const src = fs.readFileSync(HOOK_TS, 'utf8');
  const js = ts.transpileModule(src, {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020 },
  }).outputText;
  const m = new Module(HOOK_TS, null);
  m.filename = HOOK_TS;
  m.paths = Module._nodeModulePaths(path.dirname(HOOK_TS));
  const depCache = new Map();
  const loadOwned = (req, parentFile) => {
    let file;
    if (req.startsWith('@/')) {
      const rel = req.slice(2);
      const cand = [path.join(WEB_DIR, rel + '.ts'), path.join(WEB_DIR, rel + '.tsx')];
      file = cand.find((f) => fs.existsSync(f));
    } else if (req.startsWith('./') || req.startsWith('../')) {
      const base = path.resolve(path.dirname(parentFile), req);
      const cand = [base + '.ts', base + '.tsx', base, path.join(base, 'index.ts')];
      file = cand.find((f) => fs.existsSync(f) && fs.statSync(f).isFile());
    }
    if (!file) return null;
    if (depCache.has(file)) return depCache.get(file).exports;
    const depJs = ts.transpileModule(fs.readFileSync(file, 'utf8'), {
      compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020 },
    }).outputText;
    const dm = new Module(file, m);
    dm.filename = file;
    dm.paths = Module._nodeModulePaths(path.dirname(file));
    depCache.set(file, dm);
    const childLoad = Module._load;
    Module._load = function (req2, ...rest2) {
      if (req2 === 'react') return R.react;
      const owned = loadOwned(req2, file);
      if (owned) return owned;
      return childLoad.call(this, req2, ...rest2);
    };
    try {
      dm._compile(depJs, file);
    } finally {
      Module._load = childLoad;
    }
    return dm.exports;
  };
  const origLoad = Module._load;
  Module._load = function (req, ...rest) {
    if (req === '@/lib/api') return { getAuthHeader: async () => ({ Authorization: 'Bearer synthetic-internal-demo' }) };
    if (req === 'react') return R.react;
    const owned = loadOwned(req, HOOK_TS);
    if (owned) return owned;
    return origLoad.call(this, req, ...rest);
  };
  try {
    m._compile(js, HOOK_TS);
  } finally {
    Module._load = origLoad;
  }
  R.comp = () => m.exports.useCallSession();
  R.render();
  return {
    R,
    env: { fetchCalls, gumImpl, signedUrlCalls, visualizerWarnings },
    cleanup() {
      R.unmount();
      console.warn = origWarn;
      for (const [name, desc] of savedGlobals) {
        if (desc) Object.defineProperty(globalThis, name, desc);
        else delete globalThis[name];
      }
    },
  };
}

const okSignedUrl = () => ({ ok: true, json: async () => ({ signed_url: 'wss://api.elevenlabs.io/v1/convai/conversation?agent_id=demo' }) });

test('public double click starts one session and opens one WebSocket', async () => {
  const { R, env, cleanup } = mountHook();
  try {
    const p1 = R.api.startCall({ demo: true });
    await tick();
    const p2 = R.api.startCall({ demo: true });
    await tick();
    assert.equal(env.signedUrlCalls.length, 1);
    assert.equal(env.signedUrlCalls[0].signal.aborted, false);
    env.signedUrlCalls[0].resolve(okSignedUrl());
    await Promise.all([p1, p2]);
    assert.equal(MockWS.instances.length, 1);
    assert.equal(R.api.error, '');
    R.api.hangup();
  } finally { cleanup(); }
});

test('voice preview double click starts one session and can start again after hangup', async () => {
  const { R, env, cleanup } = mountHook();
  try {
    const first = R.api.startCall({ preview: {} });
    await tick();
    const duplicate = R.api.startCall({ preview: {} });
    await tick();
    assert.equal(env.signedUrlCalls.length, 1);
    R.api.hangup();
    await Promise.all([first, duplicate]);
    const retry = R.api.startCall({ preview: {} });
    await tick();
    assert.equal(env.signedUrlCalls.length, 2);
    env.signedUrlCalls[1].resolve(okSignedUrl());
    await retry;
    assert.equal(MockWS.instances.length, 1);
    R.api.hangup();
  } finally { cleanup(); }
});

test('hangup during pending POST: silent abort, no throw, no error state', async () => {
  const { R, env, cleanup } = mountHook();
  try {
    const p = R.api.startCall({ demo: true });
    await tick();
    assert.equal(env.signedUrlCalls.length, 1, 'POST /signed-url sent');
    R.api.hangup();
    assert.equal(R.api.state, 'closed');
    assert.equal(env.signedUrlCalls[0].signal.aborted, true, 'pending POST aborted by hangup');
    env.signedUrlCalls[0].resolve(okSignedUrl());
    await p;
    assert.equal(R.api.error, '');
    assert.equal(R.api.errorCode, '');
    assert.equal(R.api.state, 'closed');
    assert.equal(MockWS.instances.length, 0);
  } finally { cleanup(); }
});

test('hangup-then-quick-start still works (generation, not busy-guard)', async () => {
  const { R, env, cleanup } = mountHook();
  try {
    const p1 = R.api.startCall({ demo: true });
    await tick();
    R.api.hangup();
    await p1;
    const p2 = R.api.startCall({ demo: true });
    await tick();
    assert.equal(env.signedUrlCalls.length, 2, 'new start sends a fresh POST after hangup');
    env.signedUrlCalls[1].resolve(okSignedUrl());
    await p2;
    assert.equal(MockWS.instances.length, 1);
    assert.equal(MockWS.instances[0].closed, false);
    assert.equal(R.api.error, '');
    R.api.hangup();
  } finally { cleanup(); }
});

test('stale socket events after hangup are ignored silently', async () => {
  const { R, env, cleanup } = mountHook();
  try {
    const p = R.api.startCall({ demo: true });
    await tick();
    env.signedUrlCalls[0].resolve(okSignedUrl());
    await p;
    const ws1 = MockWS.instances[0];
    R.api.hangup();
    assert.equal(ws1.closed, true);
    ws1.onerror?.();
    ws1.onclose?.({ code: 1006 });
    assert.equal(R.api.error, '');
    assert.equal(R.api.state, 'closed');
  } finally { cleanup(); }
});

test('normal path preserved: metadata switches to connected + mic_denied error mapping', async () => {
  const { R, env, cleanup } = mountHook();
  try {
    const p = R.api.startCall({ demo: true });
    await tick();
    env.signedUrlCalls[0].resolve(okSignedUrl());
    await p;
    assert.equal(MockWS.instances.length, 1);
    assert.equal(R.api.error, '');
    assert.equal(R.api.state, 'connecting');
    MockWS.instances[0].onmessage?.({ data: JSON.stringify({ type: 'conversation_initiation_metadata' }) });
    assert.equal(R.api.state, 'connected');

    R.api.hangup();
    const denied = new Error('denied');
    denied.name = 'NotAllowedError';
    env.gumImpl.fn = async () => { throw denied; };
    await R.api.startCall({ demo: true });
    assert.equal(R.api.errorCode, 'mic_denied');
    assert.match(R.api.error, /Mic permission denied/);
  } finally { cleanup(); }
});

test('source keeps the race guards (static regression net)', () => {
  const src = fs.readFileSync(HOOK_TS, 'utf8');
  for (const needle of [
    'sessionSeqRef',
    'sessionAbortRef',
    'closeResources',
    '/api/demo/signed-url',
  ]) assert.ok(src.includes(needle), `hook must contain: ${needle}`);
  assert.ok(!src.includes("'/offer'") && !src.includes('"/offer"'), 'legacy /offer fetch route must be gone');
});

test('internal capture signed-url request forwards existing session authorization through shared auth helper', async () => {
  const { R, env, cleanup } = mountHook();
  try {
    const pending = R.api.startCall({ demo: true, transcript_consent: 'synthetic-internal-notice' });
    await tick(); await tick();
    assert.equal(env.signedUrlCalls.length, 1);
    assert.equal(env.signedUrlCalls[0].headers.Authorization, 'Bearer synthetic-internal-demo');
    R.api.hangup(); await pending;
  } finally { cleanup(); }
});
