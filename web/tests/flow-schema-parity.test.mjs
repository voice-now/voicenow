// Paritas tipe web dengan skema bersama.
//
// Bentuk kanonik ada di `shared/agent-flow.schema.json` dan
// `shared/automation.schema.json`; validator Python membacanya langsung. Web
// menyalin bentuknya di `web/lib/flow/types.ts` karena Next tidak boleh
// mengimpor berkas di luar root aplikasi. Tes ini menjaga salinan itu setia:
// setiap nilai enum dan setiap kunci yang dipakai skema harus ada di tipe, dan
// tipe tidak boleh mengarang nilai yang tidak dikenal skema.
//
// Run: node --test web/tests/flow-schema-parity.test.mjs
import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const WEB_DIR = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const SHARED = path.join(WEB_DIR, '..', 'shared');
const TYPES_SRC = fs.readFileSync(path.join(WEB_DIR, 'lib', 'flow', 'types.ts'), 'utf8');

const flowSchema = JSON.parse(fs.readFileSync(path.join(SHARED, 'agent-flow.schema.json'), 'utf8'));
const wfSchema = JSON.parse(fs.readFileSync(path.join(SHARED, 'automation.schema.json'), 'utf8'));

/** Isi satu alias tipe: union dibaca sampai `;`, objek sampai kurawal seimbang. */
function aliasBody(name) {
  const start = TYPES_SRC.indexOf(`export type ${name} =`);
  assert.ok(start >= 0, `tipe ${name} tidak ditemukan di types.ts`);
  const eq = TYPES_SRC.indexOf('=', start);
  const bodyStart = eq + 1;
  const brace = TYPES_SRC.indexOf('{', bodyStart);
  const semi = TYPES_SRC.indexOf(';', bodyStart);
  if (brace >= 0 && (semi < 0 || brace < semi)) {
    let depth = 0;
    for (let i = brace; i < TYPES_SRC.length; i += 1) {
      if (TYPES_SRC[i] === '{') depth += 1;
      else if (TYPES_SRC[i] === '}') {
        depth -= 1;
        if (depth === 0) return TYPES_SRC.slice(brace, i + 1);
      }
    }
  }
  assert.ok(semi >= 0, `tipe ${name} tidak ditutup`);
  return TYPES_SRC.slice(bodyStart, semi);
}

/** Nilai string pada satu alias union, mis. FlowTemplate. */
function aliasLiterals(name) {
  return new Set([...aliasBody(name).matchAll(/'([^']+)'/g)].map((m) => m[1]));
}

/** Kunci objek pada satu alias objek, mis. FlowField. */
function aliasKeys(name) {
  return new Set(
    [...aliasBody(name).matchAll(/^\s{2}([A-Za-z_][\w]*)\??:/gm)].map((m) => m[1]),
  );
}

function schemaEnum(pathParts, schema = flowSchema) {
  let node = schema;
  for (const part of pathParts) {
    node = node[part];
    assert.ok(node, `skema tidak punya ${pathParts.join('.')}`);
  }
  return new Set(node.enum);
}

function assertSameSet(actual, expected, label) {
  const missing = [...expected].filter((v) => !actual.has(v));
  const extra = [...actual].filter((v) => !expected.has(v));
  assert.deepEqual(missing, [], `${label}: nilai skema yang hilang di types.ts`);
  assert.deepEqual(extra, [], `${label}: nilai di types.ts yang tidak ada di skema`);
}

// --------------------------------------------------------------- alur agen --

test('FlowTemplate setara dengan enum template pada skema', () => {
  assertSameSet(aliasLiterals('FlowTemplate'),
    new Set(flowSchema.properties.template.enum), 'FlowTemplate');
});

test('FieldType setara dengan enum type data', () => {
  assertSameSet(aliasLiterals('FieldType'),
    new Set(flowSchema.$defs.field.properties.type.enum), 'FieldType');
});

test('NeedAction setara dengan enum tindak lanjut', () => {
  assertSameSet(aliasLiterals('NeedAction'),
    new Set(flowSchema.$defs.need.properties.action.enum), 'NeedAction');
});

test('AfterHours setara dengan enum rules.afterHours', () => {
  assertSameSet(aliasLiterals('AfterHours'),
    new Set(flowSchema.$defs.rules.properties.afterHours.enum), 'AfterHours');
});

test('FlowField memakai kunci yang sama dengan $defs.field', () => {
  assertSameSet(aliasKeys('FlowField'),
    new Set(Object.keys(flowSchema.$defs.field.properties)), 'FlowField');
});

test('FlowNeed memakai kunci yang sama dengan $defs.need', () => {
  assertSameSet(aliasKeys('FlowNeed'),
    new Set(Object.keys(flowSchema.$defs.need.properties)), 'FlowNeed');
});

test('FlowUnsure setara dengan enum rules.unsure', () => {
  assertSameSet(aliasLiterals('FlowUnsure'),
    new Set(flowSchema.$defs.rules.properties.unsure.enum), 'FlowUnsure');
});

test('FlowRules memakai kunci yang sama dengan $defs.rules', () => {
  assertSameSet(aliasKeys('FlowRules'),
    new Set(Object.keys(flowSchema.$defs.rules.properties)), 'FlowRules');
});

test('Flow memakai kunci yang sama dengan properties dokumen', () => {
  assertSameSet(aliasKeys('Flow'), new Set(Object.keys(flowSchema.properties)), 'Flow');
});

test('enkode versi skema tercermin di konstanta tipe', () => {
  assert.equal(flowSchema.properties.version.enum[0], 1);
  assert.match(TYPES_SRC, /export const FLOW_VERSION = 1;/);
});

// ------------------------------------------------------------------ otomasi --

test('TriggerType setara dengan enum pemicu', () => {
  assertSameSet(aliasLiterals('TriggerType'),
    new Set(wfSchema.$defs.trigger.properties.type.enum), 'TriggerType');
});

test('StepType setara dengan enum jenis langkah', () => {
  assertSameSet(aliasLiterals('StepType'),
    new Set(wfSchema.$defs.step.properties.type.enum), 'StepType');
});

test('AnswerType setara dengan enum jenis jawaban', () => {
  assertSameSet(aliasLiterals('AnswerType'),
    new Set(wfSchema.$defs.step.properties.answer.enum), 'AnswerType');
});

test('BranchOp setara dengan enum operator cabang', () => {
  assertSameSet(aliasLiterals('BranchOp'),
    new Set(wfSchema.$defs.step.properties.op.enum), 'BranchOp');
});

test('WaitUnit setara dengan enum satuan tunggu', () => {
  assertSameSet(aliasLiterals('WaitUnit'),
    new Set(wfSchema.$defs.step.properties.unit.enum), 'WaitUnit');
});

test('RequestStatus setara dengan enum status permintaan', () => {
  assertSameSet(aliasLiterals('RequestStatus'),
    new Set(wfSchema.$defs.step.properties.status.enum), 'RequestStatus');
});

test('AutomationStep memuat setiap kunci yang dipakai skema langkah', () => {
  const schemaKeys = new Set(Object.keys(wfSchema.$defs.step.properties));
  const declared = aliasKeys('AutomationStep');
  const missing = [...schemaKeys].filter((k) => !declared.has(k));
  assert.deepEqual(missing, [], 'AutomationStep: kunci skema yang belum ditipekan');
});

test('AutomationTrigger memakai kunci yang sama dengan $defs.trigger', () => {
  assertSameSet(aliasKeys('AutomationTrigger'),
    new Set(Object.keys(wfSchema.$defs.trigger.properties)), 'AutomationTrigger');
});

test('AutomationVersion memakai kunci yang sama dengan properties versi', () => {
  assertSameSet(aliasKeys('AutomationVersion'),
    new Set(Object.keys(wfSchema.properties)), 'AutomationVersion');
});

test('AutomationStatus sama dengan constraint status di migrasi', () => {
  const migration = fs.readFileSync(
    path.join(WEB_DIR, '..', 'supabase', 'migrations', '20261117090000_automations.sql'),
    'utf8',
  );
  const hit = /status text not null default 'draft' check \(status in \(([^)]+)\)\)/.exec(migration);
  assert.ok(hit, 'constraint status tidak ditemukan di migrasi');
  const allowed = new Set([...hit[1].matchAll(/'([^']+)'/g)].map((m) => m[1]));
  assertSameSet(aliasLiterals('AutomationStatus'), allowed, 'AutomationStatus');
});

// ------------------------------------------------------------------ katalog --

test('katalog bersama memuat jumlah item yang dijanjikan keputusan', () => {
  const catalog = JSON.parse(fs.readFileSync(path.join(SHARED, 'flow-catalog.json'), 'utf8'));
  assert.equal(catalog.agentTemplates.length, 4, 'empat template agen (K17)');
  assert.equal(catalog.wfTemplates.length, 7, 'galeri tujuh template otomasi');
  assert.equal(Object.keys(catalog.triggers).length, 6, 'enam pemicu');
  assert.equal(Object.keys(catalog.stepTypes).length, 9, 'sembilan jenis langkah');
  const locked = catalog.rules.filter((r) => r.kind === 'locked').map((r) => r.id);
  assert.deepEqual(locked, ['human', 'noPromise', 'privacy'], 'tiga aturan terkunci');
});

test('setiap kebutuhan pustaka punya nama dan contoh ucapan', () => {
  const catalog = JSON.parse(fs.readFileSync(path.join(SHARED, 'flow-catalog.json'), 'utf8'));
  for (const [key, need] of Object.entries(catalog.needLibrary)) {
    assert.ok(need.name, `${key} punya nama`);
    assert.ok(Array.isArray(need.when) && need.when.length, `${key} punya contoh ucapan`);
    for (const field of need.fields) {
      assert.ok(field.key && field.label, `${key} punya data bernama`);
      if (field.type === 'choice') {
        assert.ok((field.options || []).length >= 2, `${key}.${field.key} punya dua opsi`);
      }
    }
  }
});

test('template otomasi yang mengirim ke pelanggan ditandai audiensnya', () => {
  const catalog = JSON.parse(fs.readFileSync(path.join(SHARED, 'flow-catalog.json'), 'utf8'));
  const walks = (steps) => steps.flatMap((s) => [s, ...walks(s.yes || []), ...walks(s.no || [])]);
  const audienceOf = (steps) => {
    let audience = 'team';
    for (const step of walks(steps)) {
      if (step.type === 'message' || step.type === 'ask') audience = 'customer';
      else if (step.type === 'webhook' && audience === 'team') audience = 'system';
    }
    return audience;
  };
  const customer = catalog.wfTemplates.filter((t) => audienceOf(t.steps) === 'customer').map((t) => t.id);
  assert.deepEqual(customer.sort(), ['csat', 'dropped_call', 'followup_info', 'reminder'],
    'otomasi ke pelanggan selalu mulai draf (K21)');
});
