/**
 * Run 3a — the graph form editor's pure model under node --test.
 *
 * Covers the round-trip identity on all four templates, the rewiring the left
 * pane performs, the expression builder's JSON and the server-error pointer.
 */
import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { createRequire } from 'node:module';

const web = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const ts = createRequire(path.join(web, 'package.json'))('typescript');

function compile(file) {
  return ts.transpileModule(fs.readFileSync(file, 'utf8'), {
    compilerOptions: {
      module: ts.ModuleKind.CommonJS,
      target: ts.ScriptTarget.ES2020,
      esModuleInterop: true,
    },
  }).outputText;
}

/** Load a TS module with the repo's `@/` alias and its relative imports. */
function loadModule(file, aliases = {}) {
  const cache = new Map();
  function load(resolved) {
    if (cache.has(resolved)) return cache.get(resolved).exports;
    const mod = { exports: {} };
    cache.set(resolved, mod);
    const resolve = (specifier) => {
      if (aliases[specifier]) return aliases[specifier];
      if (specifier === '@/lib/flow/graph-types') {
        return load(path.join(web, 'lib/flow/graph-types.ts'));
      }
      if (specifier.startsWith('@/')) throw new Error(`unmapped alias ${specifier}`);
      if (specifier.startsWith('.')) {
        return load(path.resolve(path.dirname(resolved), `${specifier}.ts`));
      }
      throw new Error(`unexpected import ${specifier}`);
    };
    new Function('module', 'exports', 'require', compile(resolved))(mod, mod.exports, resolve);
    return mod.exports;
  }
  return load(file);
}

const editorDir = path.join(web, 'components/flow/graph-editor');
const model = loadModule(path.join(editorDir, 'model.ts'));
const templates = loadModule(path.join(editorDir, 'templates.ts'));
const { TEMPLATES, TEMPLATE_IDS, templateGraph } = templates;

const clone = (value) => JSON.parse(JSON.stringify(value));

// ------------------------------------------------------------ round trip ---

test('graph -> form state -> graph is the identity for all four templates', () => {
  assert.deepEqual(TEMPLATE_IDS, ['receptionist', 'support', 'sales', 'blank']);
  for (const id of TEMPLATE_IDS) {
    const doc = TEMPLATES[id];
    assert.deepEqual(model.toGraph(model.fromGraph(doc)), doc, id);
    // Key order is part of the identity: saving must not reorder the document.
    assert.equal(JSON.stringify(model.toGraph(model.fromGraph(doc))), JSON.stringify(doc), id);
  }
});

test('round-trip keeps audit keys and unknown fields a later run adds', () => {
  const doc = clone(TEMPLATES.blank);
  doc.nodes.greet['x-legacy-step'] = 0;
  doc.nodes.greet['x-future'] = { keep: true };
  const state = model.fromGraph(doc, 'greet');
  assert.equal(state.selected, 'greet');
  assert.deepEqual(model.toGraph(state), doc);
});

test('editing one node does not touch the rest of the document', () => {
  const doc = clone(TEMPLATES.blank);
  const next = model.patchNode(doc, 'greet', (node) => {
    node.message = { mode: 'literal', text: 'Halo' };
  });
  assert.equal(next.nodes.greet.message.text, 'Halo');
  assert.equal(doc.nodes.greet.message.text, 'Halo! Ada yang bisa saya bantu?', 'input is not mutated');
});

// ----------------------------------------------------------------- order ---

test('flow order walks edges from start, then appends anything unreachable', () => {
  assert.deepEqual(model.flowOrder(TEMPLATES.blank), ['start_node', 'greet', 'end_node']);
  const doc = clone(TEMPLATES.blank);
  doc.nodes.lonely = { type: 'say', message: { mode: 'literal', text: 'x' } };
  assert.deepEqual(model.flowOrder(doc), ['start_node', 'greet', 'end_node', 'lonely']);
});

test('an empty graph is start + end and is offered templates', () => {
  const doc = model.emptyGraph();
  assert.deepEqual(Object.keys(doc.nodes), ['start_node', 'end_node']);
  assert.equal(model.isEmptyGraph(doc), true);
  assert.equal(model.isEmptyGraph(TEMPLATES.blank), false);
});

// ------------------------------------------------------------ rewiring ----

test('adding a node inserts it in the chain after the selected node', () => {
  const result = model.insertNode(TEMPLATES.blank, 'say', 'greet');
  const doc = result.doc;
  assert.equal(doc.nodes[result.id].type, 'say');
  assert.deepEqual(model.flowOrder(doc), ['start_node', 'greet', result.id, 'end_node']);
  assert.equal(doc.edges['e_greet_end'].target, result.id);
  const out = model.outgoingEdges(doc, result.id);
  assert.equal(out.length, 1);
  assert.equal(out[0].edge.target, 'end_node');
});

test('a new wait node inherits the target it was inserted in front of', () => {
  const result = model.insertNode(TEMPLATES.blank, 'wait', 'greet');
  assert.equal(result.doc.nodes[result.id].on_timeout.target, 'end_node');
});

test('deleting a node reconnects its incoming edges to its single target', () => {
  const result = model.deleteNode(TEMPLATES.blank, 'greet');
  assert.equal(result.ok, true);
  assert.equal(result.doc.nodes.greet, undefined);
  assert.equal(result.doc.edges['e_start_greet'].target, 'end_node');
  assert.deepEqual(result.doc.nodes.start_node.edge_order, ['e_start_greet']);
  assert.deepEqual(Object.keys(result.doc.edges), ['e_start_greet']);
});

test('deleting a branching node is refused with a plain reason', () => {
  const result = model.deleteNode(TEMPLATES.receptionist, 'ask');
  assert.deepEqual(result, { ok: false, reason: 'multiple_outgoing' });
});

test('deleting a terminal node that others point at is refused', () => {
  assert.deepEqual(model.deleteNode(TEMPLATES.blank, 'end_node'), {
    ok: false,
    reason: 'terminal_with_incoming',
  });
  assert.deepEqual(model.deleteNode(TEMPLATES.blank, 'start_node'), {
    ok: false,
    reason: 'start_node',
  });
});

test('duplicating a node places the copy right after it and clones its edges', () => {
  const result = model.duplicateNode(TEMPLATES.blank, 'greet');
  const doc = result.doc;
  assert.equal(doc.nodes[result.id].message.text, 'Halo! Ada yang bisa saya bantu?');
  assert.equal(doc.edges['e_greet_end'].target, result.id, 'the original now leads to the copy');
  const copyOut = model.outgoingEdges(doc, result.id);
  assert.equal(copyOut.length, 1);
  assert.equal(copyOut[0].edge.target, 'end_node');
  assert.deepEqual(model.flowOrder(doc), ['start_node', 'greet', result.id, 'end_node']);
});

test('duplicating the start node is a no-op', () => {
  const result = model.duplicateNode(TEMPLATES.blank, 'start_node');
  assert.equal(result.id, '');
  assert.deepEqual(result.doc, TEMPLATES.blank);
});

test('move first rotates three edges without changing the node set', () => {
  const doc = {
    version: 2,
    nodes: {
      start_node: { type: 'start', edge_order: ['e1'] },
      a: { type: 'say', message: { mode: 'literal', text: 'a' }, edge_order: ['e2'] },
      b: { type: 'say', message: { mode: 'literal', text: 'b' }, edge_order: ['e3'] },
      c: { type: 'say', message: { mode: 'literal', text: 'c' }, edge_order: ['e4'] },
      end_node: { type: 'end', outcome: 'success' },
    },
    edges: {
      e1: { source: 'start_node', target: 'a', forward_condition: { type: 'unconditional' } },
      e2: { source: 'a', target: 'b', forward_condition: { type: 'unconditional' } },
      e3: { source: 'b', target: 'c', forward_condition: { type: 'unconditional' } },
      e4: { source: 'c', target: 'end_node', forward_condition: { type: 'unconditional' } },
    },
  };
  const result = model.moveNodeFirst(doc, 'c');
  assert.equal(result.ok, true);
  assert.deepEqual(model.flowOrder(result.doc), ['start_node', 'c', 'a', 'b', 'end_node']);
});

// ------------------------------------------------------------- builder ----

test('expression builder writes the exact JSON the schema expects', () => {
  assert.deepEqual(
    model.buildCondition({
      mode: 'expression',
      joiner: 'all_of',
      negate: false,
      rows: [
        { variable: 'detected_need', op: 'eq', value: 'reservation' },
        { variable: 'party_size', op: 'gte', value: '5' },
      ],
    }),
    {
      type: 'expression',
      expr: {
        all_of: [
          { eq: [{ $var: 'detected_need' }, 'reservation'] },
          { gte: [{ $var: 'party_size' }, '5'] },
        ],
      },
    },
  );
});

test('one row is written bare, any_of and not wrap the group', () => {
  assert.deepEqual(
    model.buildCondition({
      mode: 'expression',
      joiner: 'any_of',
      negate: false,
      rows: [{ variable: 'status', op: 'has', value: 'baru' }],
    }),
    { type: 'expression', expr: { has: [{ $var: 'status' }, 'baru'] } },
  );
  assert.deepEqual(
    model.buildCondition({
      mode: 'expression',
      joiner: 'all_of',
      negate: true,
      rows: [{ variable: 'x', op: 'neq', value: 'y' }],
    }),
    { type: 'expression', expr: { not: [{ neq: [{ $var: 'x' }, 'y'] }] } },
  );
});

test('parseCondition round-trips the builder shapes and refuses the rest', () => {
  const all = {
    type: 'expression',
    expr: {
      all_of: [
        { eq: [{ $var: 'a' }, '1'] },
        { lte: [{ $var: 'b' }, '2'] },
      ],
    },
  };
  assert.deepEqual(model.parseCondition(all), {
    mode: 'expression',
    joiner: 'all_of',
    negate: false,
    rows: [
      { variable: 'a', op: 'eq', value: '1' },
      { variable: 'b', op: 'lte', value: '2' },
    ],
  });
  assert.deepEqual(model.buildCondition(model.parseCondition(all)), all);
  assert.deepEqual(model.parseCondition({ type: 'unconditional' }), { mode: 'unconditional' });
  assert.deepEqual(model.parseCondition({ type: 'llm', sentence: 'yes?' }), {
    mode: 'llm',
    sentence: 'yes?',
  });
  assert.equal(
    model.parseCondition({ type: 'expression', expr: { add: [{ $var: 'a' }, 1] } }),
    null,
  );
});

// ---------------------------------------------------------------- edges ---

test('a node has at most one default edge and it stays last', () => {
  const doc = clone(TEMPLATES.receptionist);
  const added = model.addEdge(doc, 'ask');
  assert.equal(added.ok, true);
  const refused = model.setEdgeCondition(added.doc, added.id, { type: 'unconditional' });
  assert.deepEqual(refused, { ok: false, reason: 'default_edge_once' });
  const moved = model.moveEdge(added.doc, 'e_ask_handoff', -1);
  assert.deepEqual(moved, { ok: false, reason: 'default_edge_last' });
  const order = model.outgoing(added.doc, 'ask');
  assert.deepEqual(order, ['e_ask_reserve', added.id, 'e_ask_handoff']);
  assert.equal(added.doc.nodes.ask.edge_order.at(-1), 'e_ask_handoff', 'the default edge stays last');
});

test('a new edge starts with a condition the tenant must fill in', () => {
  const added = model.addEdge(TEMPLATES.receptionist, 'ask');
  const edge = added.doc.edges[added.id];
  assert.equal(edge.target, 'end_node');
  assert.deepEqual(edge.forward_condition, { type: 'expression', expr: { eq: [{ $var: '' }, ''] } });
  // A duplicate target is refused by the validator, so a second edge gets no
  // target until the tenant picks one.
  const blocked = model.addEdge(TEMPLATES.blank, 'greet');
  assert.equal(blocked.doc.edges[blocked.id].target, '');
});

// --------------------------------------------------------- error mapping ---

test('server paths map onto the node, the capture row and the edge', () => {
  const doc = clone(TEMPLATES.receptionist);
  const errors = [
    { path: 'nodes[2].channel', message: 'channel must be one of customer, team' },
    { path: 'nodes[2].capture[0].key', message: 'capture 0 requires a non-empty key' },
    { path: 'nodes[1].edges[1].forward_condition.expr', message: 'unsupported expression key' },
    { path: 'graph', message: 'exactly one start node is required' },
    { path: 'nodes[99].x', message: 'out of range' },
    { path: 'nodes[2]', message: 'node level' },
  ];
  const mapped = model.mapServerErrors(doc, errors);
  const ids = Object.keys(doc.nodes);
  assert.equal(mapped.total, 6);
  assert.deepEqual(mapped.byNode[ids[2]].map((item) => item.field), [
    'channel',
    'capture[0].key',
    '',
  ]);
  const edge = mapped.byNode[ids[1]].find((item) => item.kind === 'edge');
  assert.equal(edge.edgeId, model.outgoing(doc, ids[1])[1]);
  assert.equal(edge.fieldKey, 'forward_condition');
  assert.equal(mapped.graph.length, 2);
  assert.deepEqual(model.messagesAt(mapped, ids[2], 'capture'), ['capture 0 requires a non-empty key']);
  assert.deepEqual(model.messagesAt(mapped, ids[2], 'channel'), ['channel must be one of customer, team']);
});

// ------------------------------------------------------------ problems ----

test('server problems reach the node row, its fields and the pinned list', () => {
  const doc = clone(TEMPLATES.blank);
  const errors = [
    { path: 'nodes[1].channel', message: 'channel must be one of customer, team' },
    { path: 'nodes[1]', message: 'node level refusal' },
    { path: 'nodes[1].capture[0].key', message: 'capture 0 requires a non-empty key' },
    { path: 'graph', message: 'exactly one start node is required' },
  ];
  const mapped = model.mapServerErrors(doc, errors);

  assert.equal(mapped.total, 4);
  assert.equal(model.nodeProblemCount(mapped, 'greet'), 3);
  assert.equal(model.nodeProblemCount(mapped, 'end_node'), 0);
  assert.deepEqual(model.nodeProblemReasons(mapped, 'greet'), [
    'channel must be one of customer, team',
    'node level refusal',
    'capture 0 requires a non-empty key',
  ]);
  // Only the node-level message has no field to sit under; field messages stay
  // with their field so the form can render them inline.
  assert.deepEqual(model.nodeLevelMessages(mapped, 'greet'), ['node level refusal']);
  assert.deepEqual(model.messagesAt(mapped, 'greet', 'channel'), [
    'channel must be one of customer, team',
  ]);
  assert.deepEqual(model.messagesAt(mapped, 'greet', 'capture'), [
    'capture 0 requires a non-empty key',
  ]);
  // The pill reads the same mapped state, in flow order; graph-wide messages
  // are kept apart so the panel can show them without inventing a node.
  assert.deepEqual(model.problemGroups(mapped, model.flowOrder(doc)), [
    { nodeId: 'greet', messages: model.nodeProblemReasons(mapped, 'greet') },
  ]);
  assert.deepEqual(model.problemGroups(mapped, []), [
    { nodeId: 'greet', messages: model.nodeProblemReasons(mapped, 'greet') },
  ]);
  assert.equal(mapped.graph.length, 1);
});

// ---------------------------------------------------------------- palette --

test('the palette shows our seven types in the product order', () => {
  assert.deepEqual(model.PALETTE_TYPES, [
    'say',
    'prompt_agent',
    'tool',
    'update_state',
    'handoff',
    'wait',
    'end',
  ]);
});

test('arrow keys move the palette selection, Enter chooses, Escape closes', () => {
  assert.deepEqual(model.paletteIntent('ArrowDown', 0), { type: 'active', index: 1 });
  assert.deepEqual(model.paletteIntent('ArrowDown', 6), { type: 'active', index: 0 });
  assert.deepEqual(model.paletteIntent('ArrowUp', 0), { type: 'active', index: 6 });
  assert.deepEqual(model.paletteIntent('Home', 4), { type: 'active', index: 0 });
  assert.deepEqual(model.paletteIntent('End', 0), { type: 'active', index: 6 });
  assert.deepEqual(model.paletteIntent('Enter', 3), { type: 'choose', index: 3 });
  assert.deepEqual(model.paletteIntent(' ', 2), { type: 'choose', index: 2 });
  assert.deepEqual(model.paletteIntent('Escape', 2), { type: 'close' });
  assert.deepEqual(model.paletteIntent('Tab', 2), { type: 'close' });
  assert.deepEqual(model.paletteIntent('a', 2), { type: 'none' });
  // An out-of-range active row clamps instead of swallowing the key.
  assert.deepEqual(model.paletteIntent('ArrowDown', 99), { type: 'active', index: 0 });
  assert.deepEqual(model.paletteIntent('Enter', 99), { type: 'choose', index: 6 });
});

// --------------------------------------------------------------- variables --

test('the variable picker inserts {name} at the caret, in the engine syntax', () => {
  assert.deepEqual(model.insertVariable('Hi there', 'name', 3), {
    text: 'Hi {name}there',
    caret: 9,
  });
  assert.deepEqual(model.insertVariable('Hi ', 'name', 3), { text: 'Hi {name}', caret: 9 });
  // The helper opens on a typed brace; the brace is replaced, not doubled.
  assert.deepEqual(model.insertVariable('Hi {', 'name', 4), { text: 'Hi {name}', caret: 9 });
  assert.deepEqual(model.insertVariable('Hi {{', 'name', 5), { text: 'Hi {name}', caret: 9 });
  // A selection is replaced, and an empty message gets a bare token.
  assert.deepEqual(model.insertVariable('Hi Bob', 'name', 3, 6), {
    text: 'Hi {name}',
    caret: 9,
  });
  assert.deepEqual(model.insertVariable('', 'name', -2), { text: '{name}', caret: 6 });
  assert.ok(!model.insertVariable('', 'name', 0).text.includes('{{'));
});

// ------------------------------------------------------------- helpers ----

test('default nodes carry only fields their schema type allows', () => {
  const expected = {
    say: ['type', 'message', 'channel'],
    wait: ['type', 'on_timeout'],
    prompt_agent: ['type', 'additional_prompt', 'capture'],
    tool: ['type', 'tool', 'arguments', 'result_key', 'on_error'],
    update_state: ['type', 'updates'],
    handoff: ['type', 'reason'],
    end: ['type', 'outcome'],
  };
  for (const [type, keys] of Object.entries(expected)) {
    const node = model.defaultNode(type);
    assert.deepEqual(Object.keys(node), keys, type);
    assert.equal(node.edge_order, undefined, `${type} has no edges until inserted`);
  }
});

test('variable collection and literal helpers feed the pickers', () => {
  const variables = model.collectVariables(TEMPLATES.receptionist);
  assert.ok(variables.includes('name'));
  assert.ok(variables.includes('party_size'));
  assert.ok(variables.includes('detected_need'));
  assert.equal(model.expressionText({ $var: 'nama' }), '$nama');
  assert.deepEqual(model.expressionValue('$nama'), { $var: 'nama' });
  assert.equal(model.expressionValue('5'), 5);
  assert.equal(model.expressionValue('true'), true);
  assert.equal(model.argumentText({ $var: 'flow_fields' }), '$flow_fields');
  assert.deepEqual(model.argumentValue('$flow_fields'), { $var: 'flow_fields' });
});

test('starter templates are independent copies', () => {
  const first = templateGraph('sales');
  first.nodes.greet.message.text = 'changed';
  assert.notEqual(TEMPLATES.sales.nodes.greet.message.text, 'changed');
});
