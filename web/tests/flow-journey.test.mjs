// Contoh panggilan tab Alur agen: paritas dengan skenario `flow.check.mjs` prototipe.
// Run: node --test web/tests/flow-journey.test.mjs
import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { createRequire } from 'node:module';

const WEB_DIR = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const ts = createRequire(path.join(WEB_DIR, 'package.json'))('typescript');

function loadTs(rel) {
  const src = fs.readFileSync(path.join(WEB_DIR, rel), 'utf8');
  const js = ts.transpileModule(src, {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020 },
  }).outputText;
  const mod = { exports: {} };
  new Function('module', 'exports', 'require', js)(mod, mod.exports, () => ({}));
  return mod.exports;
}

const J = loadTs('lib/flow/journey.ts');
const catalog = JSON.parse(
  fs.readFileSync(path.join(WEB_DIR, '..', 'shared', 'flow-catalog.json'), 'utf8'),
);

/** Alur seperti hasil `build_flow('receptionist', 'restaurant')` di backend. */
function buildFlow(templateId, vertical) {
  const t = catalog.agentTemplates.find((x) => x.id === templateId) || catalog.agentTemplates[0];
  let libs = [];
  if (t.primary) {
    libs = [...(t.primary[vertical] || []), ...(t.always || [])];
  } else if (t.needs && !Array.isArray(t.needs)) {
    libs = [...(t.needs.base || []), ...(t.needs[vertical] || []), ...(t.always || [])];
  } else if (Array.isArray(t.needs)) {
    const first = (catalog.agentTemplates[0].primary?.[vertical] || [])[0];
    libs = t.primaryFirst ? [...t.needs, ...(first ? [first] : [])] : t.needs;
  }
  const needs = libs.map((lib, i) => {
    const entry = { ...catalog.needLibrary[lib] };
    delete entry.automation;
    return { id: `n_${lib}_${i + 1}`, lib, on: true, link: '', automation: '', ...entry };
  });
  return { version: 1, template: t.id, needs, rules: { ...catalog.defaultRules } };
}

const tenant = {
  name: 'Resto Jimbaran',
  hours: { mode: 'range', open: '10:00', close: '22:00' },
  services: [],
};
const noon = new Date();
noon.setHours(12, 0, 0, 0);
const late = new Date();
late.setHours(22, 30, 0, 0);
const flow = buildFlow('receptionist', 'restaurant');
const ctx = { tenant, automations: [], now: noon };

test('reservasi empat orang: jumlah dan tanggal terbaca, jam ditanya', () => {
  const j = J.journey(flow, ctx, 'Saya mau reservasi meja untuk empat orang besok malam.');
  assert.equal(j.need.name, 'Reservasi meja');
  assert.equal(j.fields[0].status, 'said');
  assert.equal(j.fields[0].v, '4 orang');
  assert.equal(j.fields[1].status, 'said');
  assert.equal(j.fields[1].v, 'besok');
  assert.equal(j.fields[2].status, 'asked');
  assert.match(j.fields[2].q, /jam berapa/i);
  assert.equal(j.end, 'request');
});

test('lebih dari batas angka: data sisanya dilewati dan diteruskan ke staf', () => {
  const j = J.journey(flow, ctx, 'Mau reservasi untuk 12 orang');
  assert.equal(j.fields[0].status, 'over');
  assert.equal(j.end, 'staff');
  assert.equal(j.fields[3].status, 'unreached');
});

test('minta bicara dengan orang: tidak memilih kebutuhan, diteruskan', () => {
  const j = J.journey(flow, ctx, 'Saya mau bicara dengan orang saja.');
  assert.equal(j.end, 'staff');
  assert.equal(j.human, true);
  assert.equal(j.need, null);
});

test('pertanyaan umum dijawab dari Pengetahuan tanpa mencatat', () => {
  const j = J.journey(flow, ctx, 'Jam buka sampai jam berapa?');
  assert.equal(j.end, 'answer');
  assert.equal(j.need, null);
  assert.match(j.text, /10:00 sampai 22:00/);
});

test('panggilan penawaran ditutup dan tidak dicatat', () => {
  const j = J.journey(flow, ctx, 'Halo, saya mau menawarkan promo pinjaman untuk usaha Anda.');
  assert.equal(j.end, 'spam');
});

test('di luar jam: aturan info menyampaikan jam buka', () => {
  const infoFlow = { ...flow, rules: { ...flow.rules, afterHours: 'info' } };
  const j = J.journey(infoFlow, { ...ctx, now: late }, 'Saya mau reservasi meja untuk empat orang besok malam.');
  assert.equal(j.end, 'info');
});

test('di luar jam: aturan capture tetap mencatat', () => {
  const j = J.journey(flow, { ...ctx, now: late }, 'Saya mau reservasi meja untuk empat orang besok malam.');
  assert.equal(j.end, 'request');
  assert.equal(j.closed, true);
  assert.match(j.text, /sudah tutup/);
});

test('data tanpa contoh jawaban tetap menyelesaikan panggilan', () => {
  const custom = JSON.parse(JSON.stringify(flow));
  custom.needs[0].fields.push({ key: 'x', label: 'Alergi', type: 'text', req: true, ask: '' });
  const j = J.journey(custom, ctx, 'Saya mau reservasi meja untuk empat orang besok malam.');
  assert.equal(j.end, 'request');
});

test('ucapan yang cocok dengan kebutuhan lain memindahkan jalur', () => {
  const j = J.journey({ ...flow, needs: flow.needs }, ctx, 'Bisa untuk acara ulang tahun kantor?');
  assert.equal(j.need.name, 'Acara privat');
  assert.equal(j.end, 'request');
});

test('ucapan baru langsung memakai jalur yang cocok', () => {
  const custom = JSON.parse(JSON.stringify(flow));
  custom.needs[0].when.push('meja malam ini');
  const j = J.journey(custom, ctx, 'meja malam ini untuk dua orang');
  assert.equal(j.need.name, 'Reservasi meja');
  assert.equal(j.fields[0].status, 'said');
});

test('ubah batas angka langsung terlihat di contoh', () => {
  const custom = JSON.parse(JSON.stringify(flow));
  custom.needs[0].fields[0].max = 2;
  const j = J.journey(custom, ctx, 'Saya mau reservasi meja untuk empat orang besok malam.');
  assert.equal(j.fields[0].status, 'over');
  assert.equal(j.end, 'staff');
});

test('ubah jenis jawaban menjadi pilihan menyertakan opsinya', () => {
  const custom = JSON.parse(JSON.stringify(flow));
  custom.needs[0].fields[0] = {
    key: 'jumlah', label: 'Jumlah orang', type: 'choice',
    options: ['Dua', 'Empat'], req: true, ask: 'Untuk berapa orang?', sample: 'Empat',
  };
  const j = J.journey(custom, ctx, 'Saya mau reservasi meja besok malam.');
  assert.equal(j.fields[0].status, 'asked');
  assert.match(j.fields[0].q, /untuk berapa orang/i);
});

test('lima tahap selalu ada dan berurutan, dengan penanda dilewati', () => {
  const j = J.journey(flow, ctx, 'Jam buka sampai jam berapa?');
  const stages = J.stages(j, ctx);
  assert.deepEqual(stages.map((s) => s.n), [1, 2, 3, 4, 5]);
  assert.deepEqual(
    stages.map((s) => s.title),
    ['Menyapa', 'Mengenali kebutuhan', 'Menanyakan data', 'Menindaklanjuti', 'Setelah panggilan'],
  );
  assert.equal(stages[0].lines[0].who, 'agent');
  assert.match(stages[0].lines[0].text, /Resto Jimbaran/);
  assert.ok(stages[2].skipped, 'tanpa kebutuhan, tahap data ditandai dilewati');
  assert.ok(stages[3].skipped);
});

test('tahap 3 menampilkan kalimat tanya dan jawaban contoh, tahap 4 akibatnya', () => {
  const j = J.journey(flow, ctx, 'Saya mau reservasi meja untuk empat orang besok malam.');
  const stages = J.stages(j, ctx);
  const t3 = stages[2];
  assert.ok(t3.lines.some((l) => l.who === 'agent' && /jam berapa/i.test(l.text)));
  assert.ok(t3.lines.some((l) => l.who === 'customer'));
  assert.match(t3.outcome, /Terbaca tanpa ditanya: Jumlah orang: 4 orang, Tanggal: besok/);
  assert.match(stages[3].outcome, /papan/);
});

test('tahap 4 menyebut melewati batas dan sisa data yang tidak ditanya', () => {
  const j = J.journey(flow, ctx, 'Mau reservasi untuk 12 orang');
  const stages = J.stages(j, ctx);
  assert.match(stages[2].outcome, /melewati batas/);
  assert.match(stages[3].outcome, /staf/i);
});

test('tahap 5 menyebut otomasi yang berjalan bila kebutuhan menunjuknya', () => {
  const custom = JSON.parse(JSON.stringify(flow));
  custom.needs[0].automation = 'wf-1';
  const withWf = { ...ctx, automations: [{ id: 'wf-1', status: 'active', live: { name: 'Kirim info lanjutan' } }] };
  const j = J.journey(custom, withWf, 'Saya mau reservasi meja untuk empat orang besok malam.');
  const stages = J.stages(j, withWf);
  assert.match(stages[4].outcome, /Kirim info lanjutan/);
});

test('sapaan memakai sapaan Atur agen bila diisi', () => {
  const own = { ...tenant, greeting: 'Selamat datang di Resto Jimbaran.' };
  const j = J.journey(flow, { ...ctx, tenant: own }, 'Jam buka sampai jam berapa?');
  assert.equal(J.stages(j, { ...ctx, tenant: own })[0].lines[0].text, 'Selamat datang di Resto Jimbaran.');
});

test('jam contoh di tengah jam layanan, bukan jam nyata', () => {
  const mid = J.sampleNow(tenant.hours);
  assert.equal(mid.getHours(), 16);
  const closedExample = J.sampleNow(tenant.hours, true);
  assert.equal(closedExample.getHours(), 22);
  assert.equal(closedExample.getMinutes(), 30);
});

test('contoh panggilan tidak pernah memanggil jaringan', () => {
  const src = fs.readFileSync(path.join(WEB_DIR, 'lib', 'flow', 'journey.ts'), 'utf8');
  assert.ok(!/\bfetch\s*\(/.test(src), 'modul contoh harus murni tanpa jaringan');
  assert.ok(!/from 'next\/navigation'/.test(src));
});

test('endLabel menjelaskan akhir panggilan dengan kata yang sama di UI', () => {
  assert.equal(J.endLabel('request'), 'Permintaan dicatat');
  assert.equal(J.endLabel('staff'), 'Diteruskan ke staf');
  assert.equal(J.endLabel(null), 'Belum selesai');
});

// --- §6.5: data nyata + tanpa baris ganda ---------------------------------

test('otomasi tahap 5 memakai nama otomasi nyata dari tenant', () => {
  const autos = [{ id: 'a-1', status: 'active', live: { name: 'Kirim ringkasan panggilan' } }];
  const withAuto = JSON.parse(JSON.stringify(flow));
  withAuto.needs[0].automation = 'a-1';
  const j = J.journey(withAuto, { ...ctx, automations: autos }, 'Saya mau reservasi meja untuk empat orang.');
  assert.match(J.stages(j, { ...ctx, automations: autos })[4].outcome, /Kirim ringkasan panggilan/);
});

test('otomasi yang sudah dihapus disebut apa adanya, bukan nama karangan', () => {
  const withAuto = JSON.parse(JSON.stringify(flow));
  withAuto.needs[0].automation = 'sudah-hilang';
  const j = J.journey(withAuto, { ...ctx, automations: [] }, 'Saya mau reservasi meja untuk empat orang.');
  assert.match(J.stages(j, { ...ctx, automations: [] })[4].outcome, /otomasi terhapus/);
});

test('kebutuhan tanpa otomasi tidak mengarang otomasi', () => {
  const none = JSON.parse(JSON.stringify(flow));
  none.needs[0].automation = '';
  const j = J.journey(none, { ...ctx, automations: [{ id: 'a-1', live: { name: 'Lain' } }] }, 'Saya mau reservasi meja.');
  assert.match(J.stages(j, { ...ctx, automations: [] })[4].outcome, /Tidak ada otomasi yang berjalan/);
});

// Audit 17 Nov: tenant Resto Jimbaran punya ringkasan panggilan (call_ended, all) dan
// otomasi permintaan baru, tetapi tahap 5 menulis "tidak ada otomasi".
const tenantAutos = [
  { id: 's', status: 'active', live: { name: 'Ringkasan panggilan', trigger: { type: 'call_ended', outcome: 'all' } } },
  { id: 'r', status: 'active', live: { name: 'Permintaan baru', trigger: { type: 'request_new' } } },
  { id: 'x', status: 'off', live: { name: 'Mati', trigger: { type: 'call_ended', outcome: 'all' } } },
  { id: 'f', status: 'active', live: { name: 'Hanya staf', trigger: { type: 'call_ended', outcome: 'staff' } } },
];

test('tahap 5 menyebut otomasi tenant yang benar-benar berjalan setelah permintaan dicatat', () => {
  const c = { ...ctx, automations: tenantAutos };
  const j = J.journey(flow, c, 'Saya mau reservasi meja untuk empat orang besok jam tujuh atas nama Rina.');
  const names = J.automationsAfter({ need: j.need, end: 'request' }, c);
  assert.deepEqual(names, ['Ringkasan panggilan', 'Permintaan baru']);
});

test('diteruskan ke staf tidak memicu "permintaan baru" tetapi memicu outcome staf', () => {
  const c = { ...ctx, automations: tenantAutos };
  assert.deepEqual(J.automationsAfter({ need: null, end: 'staff' }, c), ['Ringkasan panggilan', 'Hanya staf']);
});

test('otomasi yang dimatikan tidak disebut', () => {
  const c = { ...ctx, automations: tenantAutos };
  assert.ok(!J.automationsAfter({ need: null, end: 'answer' }, c).includes('Mati'));
});

test('alasan tahap 4 tidak mengulang kalimat tahap 2 saat pelanggan minta manusia', () => {
  const j = J.journey(flow, ctx, 'Saya mau bicara dengan orang.');
  const stages = J.stages(j, ctx);
  const stage2 = stages[1].outcome || '';
  const stage4 = stages[3].skipped || '';
  assert.ok(stage2.length > 0 && stage4.length > 0);
  assert.ok(!stage4.includes(stage2), 'kalimat tahap 2 tidak boleh disalin ke tahap 4');
  assert.match(stage4, /minta bicara dengan orang/);
});

test('jam contoh mengikuti jam layanan tenant bila diisi', () => {
  const own = { ...ctx, tenant: { ...tenant, hours: { mode: 'range', open: '08:00', close: '20:00' } } };
  const mid = J.sampleNow(own.tenant.hours);
  assert.equal(mid.getHours(), 14);
});
