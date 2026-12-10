/**
 * The editor's document core: form state, flow order, node summaries and the
 * two id generators. Pure functions only - no DOM, no clock, no network.
 */
import type {
  AddableNodeType,
  GraphDoc,
  GraphEdge,
  GraphNode,
} from '@/lib/flow/graph-types';

import { expressionText } from './model-expressions';
import type { Point } from './canvas-layout';

export type EditorState = { doc: GraphDoc; order: string[]; selected: string };

export type EditorReason =
  | 'missing'
  | 'multiple_outgoing'
  | 'terminal_with_incoming'
  | 'not_in_chain'
  | 'start_node'
  | 'default_edge_once'
  | 'default_edge_last';

export type EditResult =
  | { ok: true; doc: GraphDoc }
  | { ok: false; reason: EditorReason };

export function clone<T>(value: T): T {
  return JSON.parse(JSON.stringify(value)) as T;
}

export function emptyGraph(): GraphDoc {
  return {
    version: 2,
    nodes: {
      start_node: { type: 'start' },
      end_node: { type: 'end', outcome: 'success' },
    },
    edges: {},
  };
}

export function isEmptyGraph(doc: GraphDoc): boolean {
  return Object.values(doc.nodes).every((node) => node.type === 'start' || node.type === 'end');
}

/** Edge ids leaving `nodeId`: the declared order first, then any stragglers. */
export function outgoing(doc: GraphDoc, nodeId: string): string[] {
  const declared = (doc.nodes[nodeId]?.edge_order ?? []).filter((id) => {
    const edge = doc.edges[id];
    return edge && edge.source === nodeId;
  });
  const rest = Object.keys(doc.edges).filter(
    (id) => doc.edges[id].source === nodeId && !declared.includes(id),
  );
  return [...declared, ...rest];
}

export function outgoingEdges(doc: GraphDoc, nodeId: string): { id: string; edge: GraphEdge }[] {
  return outgoing(doc, nodeId).map((id) => ({ id, edge: doc.edges[id] }));
}

/** The node list order: depth-first from `start`, then anything unreachable. */
export function flowOrder(doc: GraphDoc): string[] {
  const seen = new Set<string>();
  const order: string[] = [];
  const walk = (nodeId: string | undefined) => {
    if (!nodeId || !doc.nodes[nodeId] || seen.has(nodeId)) return;
    seen.add(nodeId);
    order.push(nodeId);
    for (const edgeId of outgoing(doc, nodeId)) walk(doc.edges[edgeId]?.target);
    walk(doc.nodes[nodeId]?.on_timeout?.target);
  };
  walk(doc.nodes.start_node ? 'start_node' : Object.keys(doc.nodes)[0]);
  for (const nodeId of Object.keys(doc.nodes)) walk(nodeId);
  return order;
}

export function fromGraph(doc: GraphDoc, selected = ''): EditorState {
  const copy = clone(doc);
  return { doc: copy, order: flowOrder(copy), selected: selected && copy.nodes[selected] ? selected : '' };
}

export function toGraph(state: EditorState): GraphDoc {
  return { version: state.doc.version, nodes: state.doc.nodes, edges: state.doc.edges };
}

export function patchNode(
  doc: GraphDoc,
  nodeId: string,
  update: (node: GraphNode) => void,
): GraphDoc {
  const next = clone(doc);
  const node = next.nodes[nodeId];
  if (node) update(node);
  return next;
}

/** Write the node's canvas position; the document, not the browser, keeps it. */
export function setNodePosition(doc: GraphDoc, nodeId: string, position: Point): GraphDoc {
  return patchNode(doc, nodeId, (node) => {
    node.position = { x: position.x, y: position.y };
  });
}

export function nodeSummary(node: GraphNode): string {
  switch (node.type) {
    case 'say':
      return node.message?.text ?? '';
    case 'prompt_agent':
      return node.additional_prompt ?? '';
    case 'tool':
      return node.tool ?? '';
    case 'handoff':
      return node.reason ?? '';
    case 'end':
      return node.outcome ?? '';
    case 'update_state':
      return (node.updates ?? []).map((item) => `${item.key}=${expressionText(item.expr)}`).join(', ');
    case 'wait': {
      const after = node.on_timeout?.after;
      return after ? `${after.amount} ${after.unit}` : '';
    }
    default:
      return '';
  }
}

function slug(base: string): string {
  return base.replace(/[^A-Za-z0-9_]+/g, '_').replace(/^[^A-Za-z]+/, '') || 'node';
}

export function uniqueNodeId(doc: GraphDoc, base: string): string {
  let candidate = slug(base);
  let suffix = 2;
  while (doc.nodes[candidate]) candidate = `${slug(base)}_${suffix++}`;
  return candidate;
}

export function uniqueEdgeId(doc: GraphDoc, source: string, target: string): string {
  const base = slug(`e_${source}_${target || 'next'}`);
  let candidate = base;
  let suffix = 2;
  while (doc.edges[candidate]) candidate = `${base}_${suffix++}`;
  return candidate;
}

export function defaultNode(type: AddableNodeType): GraphNode {
  switch (type) {
    case 'say':
      return { type, message: { mode: 'literal', text: '' }, channel: 'customer' };
    case 'prompt_agent':
      return { type, additional_prompt: '', capture: [] };
    case 'wait':
      return { type, on_timeout: { after: { amount: 1, unit: 'hour' }, target: '' } };
    case 'tool':
      return { type, tool: '', arguments: {}, result_key: 'tool_result', on_error: 'continue' };
    case 'update_state':
      return { type, updates: [{ key: '', expr: '' }] };
    case 'handoff':
      return { type, reason: '' };
    case 'end':
      return { type, outcome: 'success' };
  }
}
