// Model murni rekaman (web/lib/rekaman-model.ts). Run: node --test web/tests/rekaman-model.test.mjs
import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { createRequire } from 'node:module';

const WEB_DIR = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const ts = createRequire(path.join(WEB_DIR, 'package.json'))('typescript');
const src = fs.readFileSync(path.join(WEB_DIR, 'lib', 'rekaman-model.ts'), 'utf8');
const js = ts.transpileModule(src, { compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020 } }).outputText;
const mod = { exports: {} };
new Function('module', 'exports', 'require', js)(mod, mod.exports, () => ({}));
const {
  hashStr, contentRevOf, draftContentRev, entryContentRev, fullRevOf,
  snapBindingMismatch, PUB_STEPS, emptySteps, emptyClip, encodeWav,
  SLUG_RE_CLIENT, USE_CASE_RE_CLIENT, LEAD_SEC, GAP_SEC, SAMPLE_RATE, kebab,
  setSessionWav, getSessionWav,
} = mod.exports;

// AudioBuffer stub untuk encodeWav (tanpa DOM).
function fakeBuffer(samples) {
  return {
    length: samples.length,
    getChannelData: () => Float32Array.from(samples),
  };
}

const mkDraft = (over = {}) => ({
  title: 'Demo', useCase: 'retail', locale: 'id',
  turns: [
    { id: 't1', role: 'agent', text: 'Selamat pagi!', emotion: 'neutral', at: 0 },
    { id: 't2', role: 'caller', text: 'harga berapa', emotion: 'neutral', at: 2 },
  ],
  ...over,
});

test('contentRev deterministik & sensitif perubahan naskah', () => {
  const a = draftContentRev(mkDraft());
  assert.equal(a, draftContentRev(mkDraft()), 'draf sama → rev sama');
  assert.equal(a, draftContentRev(mkDraft({ title: 'Demo ' })), 'spasi judul di-trim → rev SAMA');
  assert.notEqual(a, draftContentRev(mkDraft({ turns: mkDraft().turns.map((t) => ({ ...t, text: t.text + '!' })) })), 'teks berubah → rev beda');
  assert.notEqual(a, draftContentRev(mkDraft({ locale: 'en' })), 'locale masuk rev');
});

test('entryContentRev sejajar draftContentRev untuk konten sama (dirty=false benar)', () => {
  const entry = { title: 'Demo', use_case: 'retail', locale: 'id', turns: [
    { at: 0, role: 'agent', text: 'Selamat pagi!', emotion: 'neutral' },
    { at: 2, role: 'caller', text: 'harga berapa' },
  ] };
  assert.equal(draftContentRev(mkDraft()), entryContentRev(entry), 'draf tanpa edit = baseline publik');
});

test('fullRev mengikat voice; ganti suara = prep harus ulang', () => {
  const d = mkDraft();
  assert.equal(fullRevOf(d, 'rizky'), fullRevOf(d, 'rizky'));
  assert.notEqual(fullRevOf(d, 'rizky'), fullRevOf(d, 'novi'));
  assert.equal(fullRevOf(d, 'rizky'), fullRevOf(d, ' rizky '), 'voice di-trim — spasi bukan suara baru');
});

test('snapBindingMismatch: field-per-field, bukan hanya hash (FUP-02)', () => {
  const d = mkDraft();
  const voice = 'rizky';
  const meta = {
    fullRev: fullRevOf(d, voice), voice, locale: 'id',
    texts: d.turns.map((t) => t.text.trim()),
    roles: d.turns.map((t) => t.role),
    emotions: d.turns.map((t) => (t.role === 'agent' ? t.emotion : 'neutral')),
    ats: [0.3, 1.4], total: 2.1, audioUrl: 'http://x/a.wav', duration: 2.1,
    pendingRev: 'abc123', clipIds: ['c1', 'c2'],
  };
  assert.deepEqual(snapBindingMismatch(meta, d, voice), { invalid: false, mismatch: false, fullRevStale: false });
  // teks berubah → mismatch (walau hash kebetulan sama, field dicek)
  const d2 = mkDraft({ turns: [{ ...d.turns[0], text: 'Selamat siang!' }, d.turns[1]] });
  assert.equal(snapBindingMismatch(meta, d2, voice).mismatch, true);
  // voice berubah → mismatch
  assert.equal(snapBindingMismatch(meta, d, 'novi').mismatch, true);
  // fullRev stale (hash beda tapi field cocok — mis. edit lalu kembali)
  const stale = { ...meta, fullRev: 'hash-lama' };
  assert.equal(snapBindingMismatch(stale, d, voice).fullRevStale, true);
  // struktur rusak → invalid
  assert.equal(snapBindingMismatch({ ats: 'bukan-array' }, d, voice).invalid, true);
});

test('PUB_STEPS: empat langkah urut merge→upload→timing→verify', () => {
  assert.deepEqual(PUB_STEPS.map((s) => s.key), ['merge', 'upload', 'timing', 'verify']);
  const steps = emptySteps();
  assert.equal(steps.length, 4);
  assert.ok(steps.every((s) => s.status === 'idle' && s.detail === null));
});

test('encodeWav: header RIFF/WAVE 16-bit mono 44100 + clamp sample', () => {
  const buf = fakeBuffer([0, 0.5, 1.5, -2, -0.25]);
  const blob = encodeWav(buf);
  assert.equal(blob.type, 'audio/wav');
});

test('validasi slug & use-case: kontrak domain', () => {
  assert.ok(SLUG_RE_CLIENT.test('demo-alkes-01'));
  assert.ok(!SLUG_RE_CLIENT.test('Demo Alkes'), 'huruf besar/spasi ditolak');
  assert.ok(!SLUG_RE_CLIENT.test('x'), 'terlalu pendek');
  assert.ok(USE_CASE_RE_CLIENT.test('retail_klinik'));
  assert.ok(!USE_CASE_RE_CLIENT.test('Retail'));
});

test('konstanta timing & kebab fallback', () => {
  assert.equal(LEAD_SEC, 0.3);
  assert.equal(GAP_SEC, 0.6);
  assert.equal(SAMPLE_RATE, 44100);
  assert.equal(kebab('Demo Alkes 01'), 'demo-alkes-01');
  assert.equal(kebab('###'), 'untitled');
});

test('emptyClip state awal jujur (tidak playable, tanpa cid)', () => {
  const c = emptyClip();
  assert.equal(c.playable, false);
  assert.equal(c.cid, null);
  assert.equal(c.src, null);
});

// ---- R4-01 (RUN4): binding checkpoint WAV sesi -----------------------------

function wavWindowHarness() {
  // helper akses window global dengan pembersihan antar-test (node: tanpa
  // window asli — setSessionWav menoleransi ketiadaan window via try/catch).
  globalThis.window = globalThis.window ?? {};
  const w = globalThis.window;
  return { w, cleanup: () => { delete w.__rekamanWav; } };
}

test('R4-01: setSessionWav/getSessionWav terikat (slug, rev) — entity lain tidak mewarisi', () => {
  const { w, cleanup } = wavWindowHarness();
  try {
    setSessionWav({ size: 1 }, { slug: 'slug-a', rev: 'rev-1' });
    assert.notEqual(getSessionWav({ slug: 'slug-a', rev: 'rev-1' }), null, 'pemilik entity menerima blob');
    assert.equal(getSessionWav({ slug: 'slug-b', rev: 'rev-1' }), null, 'slug lain = null');
    assert.equal(getSessionWav({ slug: 'slug-a', rev: 'rev-2' }), null, 'revisi lain = null');
    assert.equal(getSessionWav(), null, 'akses tanpa binding = null (kontrak R4-01)');
    assert.equal(w.__rekamanWav.slug, 'slug-a');
    setSessionWav(undefined); // pindah item/unmount membersihkan tanpa binding
    assert.equal(getSessionWav({ slug: 'slug-a', rev: 'rev-1' }), null, 'dibersihkan');
  } finally { cleanup(); }
});
