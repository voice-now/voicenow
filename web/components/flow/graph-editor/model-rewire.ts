/**
 * Chain rewiring: insert, duplicate, delete, move-first and the edge operations.
 * Every function clones the document it is given and returns a new one.
 */
import type { AddableNodeType, Condition, GraphDoc, GraphNode } from '@/lib/flow/graph-types';

import { GRID, ROW_STEP, clampPoint, layoutGraph, snapPoint } from './canvas-layout';
import {
  clone,
  defaultNode,
  outgoing,
  uniqueEdgeId,
  uniqueNodeId,
} from './model-core';
import type { EditResult, EditorReason } from './model-core';

/** Link `newId` into the chain right after `anchorId`; returns the old target. */
function linkAfter(doc: GraphDoc, anchorId: string, newId: string): string {
  const first = outgoing(doc, anchorId)[0];
  const oldTarget = first ? doc.edges[first].target : '';
  if (first) {
    doc.edges[first].target = newId;
  } else {
    const edgeId = uniqueEdgeId(doc, anchorId, newId);
    doc.edges[edgeId] = {
      source: anchorId,
      target: newId,
      forward_condition: { type: 'unconditional' },
    };
    doc.nodes[anchorId].edge_order = [...outgoing(doc, anchorId), edgeId];
  }
  return oldTarget;
}

export function insertNode(
  doc: GraphDoc,
  type: AddableNodeType,
  anchorId: string,
): { doc: GraphDoc; id: string } {
  const next = clone(doc);
  let anchor = next.nodes[anchorId] ? anchorId : next.nodes.start_node ? 'start_node' : Object.keys(next.nodes)[0];
  if (!anchor) return { doc: next, id: '' };
  if (next.nodes[anchor]?.type === 'end') {
    const predecessor = Object.keys(next.nodes).find((id) =>
      outgoing(next, id).some((edgeId) => next.edges[edgeId].target === anchor),
    );
    anchor = predecessor ?? 'start_node';
  }
  const id = uniqueNodeId(next, type === 'prompt_agent' ? 'prompt' : type);
  const layout = layoutGraph(next);
  next.nodes[id] = defaultNode(type);
  // A new card is dropped under its anchor, snapped to the grid and kept in
  // the world, so the graph opens the same way for everyone.
  const anchorPosition = layout.positions[anchor];
  if (anchorPosition) {
    next.nodes[id].position = clampPoint(
      snapPoint({ x: anchorPosition.x, y: anchorPosition.y + ROW_STEP }),
      layout.bounds,
    );
  }
  const oldTarget = linkAfter(next, anchor, id);
  if (oldTarget) {
    const edgeId = uniqueEdgeId(next, id, oldTarget);
    next.edges[edgeId] = {
      source: id,
      target: oldTarget,
      forward_condition: { type: 'unconditional' },
    };
    next.nodes[id].edge_order = [edgeId];
  }
  if (type === 'wait' && oldTarget) {
    next.nodes[id].on_timeout = { after: { amount: 1, unit: 'hour' }, target: oldTarget };
  }
  return { doc: next, id };
}

export function duplicateNode(doc: GraphDoc, nodeId: string): { doc: GraphDoc; id: string } {
  const next = clone(doc);
  const source = next.nodes[nodeId];
  if (!source || source.type === 'start') return { doc: next, id: '' };
  const id = uniqueNodeId(next, `${nodeId}_copy`);
  const copy: GraphNode = { ...clone(source), edge_order: [] };
  copy.edge_order = [];
  if (copy.position) {
    copy.position = { x: copy.position.x + GRID * 3, y: copy.position.y + GRID * 3 };
  }
  next.nodes[id] = copy;
  for (const edgeId of outgoing(next, nodeId)) {
    const edge = next.edges[edgeId];
    if (!edge) continue;
    const copyEdgeId = uniqueEdgeId(next, id, edge.target);
    next.edges[copyEdgeId] = {
      source: id,
      target: edge.target,
      forward_condition: clone(edge.forward_condition),
    };
    copy.edge_order.push(copyEdgeId);
  }
  if (source.type === 'end') {
    const incoming = Object.keys(next.edges).find((edgeId) => next.edges[edgeId].target === nodeId);
    if (incoming) {
      next.edges[incoming].target = id;
      const edgeId = uniqueEdgeId(next, id, nodeId);
      next.edges[edgeId] = {
        source: id,
        target: nodeId,
        forward_condition: { type: 'unconditional' },
      };
      copy.edge_order = [edgeId];
    }
  } else {
    linkAfter(next, nodeId, id);
  }
  return { doc: next, id };
}

/**
 * Delete `nodeId` and reconnect its incoming edges to its single outgoing
 * target. Refused when the node branches, and when a terminal node still has
 * incoming edges (deleting it would orphan them).
 */
export function deleteNode(doc: GraphDoc, nodeId: string): EditResult {
  if (!doc.nodes[nodeId]) return { ok: false, reason: 'missing' };
  if (doc.nodes[nodeId].type === 'start') return { ok: false, reason: 'start_node' };
  const outgoingIds = outgoing(doc, nodeId);
  const incoming = Object.keys(doc.edges).filter((edgeId) => doc.edges[edgeId].target === nodeId);
  if (outgoingIds.length > 1) return { ok: false, reason: 'multiple_outgoing' };
  if (outgoingIds.length === 0 && incoming.length > 0) {
    return { ok: false, reason: 'terminal_with_incoming' };
  }
  const next = clone(doc);
  const target = outgoingIds[0] ? next.edges[outgoingIds[0]].target : '';
  for (const edgeId of incoming) next.edges[edgeId].target = target;
  if (target) {
    for (const node of Object.values(next.nodes)) {
      const timeout = node.on_timeout;
      if (timeout && timeout.target === nodeId) timeout.target = target;
    }
  }
  for (const edgeId of outgoingIds) delete next.edges[edgeId];
  delete next.nodes[nodeId];
  for (const node of Object.values(next.nodes)) {
    if (node.edge_order) node.edge_order = node.edge_order.filter((id) => next.edges[id]);
  }
  return { ok: true, doc: next };
}

/**
 * Move a node to the front of its linear chain by rotating three edges:
 * predecessor skips it, it points at the chain head, and the head's
 * predecessor points at it.
 */
export function moveNodeFirst(doc: GraphDoc, nodeId: string): EditResult {
  if (!doc.nodes[nodeId]) return { ok: false, reason: 'missing' };
  const next = clone(doc);
  const incoming = Object.keys(next.edges).filter((edgeId) => next.edges[edgeId].target === nodeId);
  if (incoming.length !== 1) return { ok: false, reason: 'not_in_chain' };
  const edgesTo = (id: string) =>
    Object.keys(next.edges).filter((edgeId) => next.edges[edgeId].target === id);
  const walkBack = (cursor: string, guard: number): string => {
    const edges = edgesTo(cursor);
    if (edges.length !== 1 || guard <= 0) return cursor;
    const source = next.edges[edges[0]].source;
    if (source === cursor || next.nodes[source]?.type === 'start') return cursor;
    if (outgoing(next, source).length !== 1) return cursor;
    return walkBack(source, guard - 1);
  };
  const head = walkBack(nodeId, Object.keys(next.nodes).length);
  if (head === nodeId) return { ok: true, doc: next };
  const headIncoming = edgesTo(head);
  const out = outgoing(next, nodeId)[0];
  if (headIncoming.length !== 1 || !out) return { ok: false, reason: 'not_in_chain' };
  const oldTarget = next.edges[out].target;
  next.edges[incoming[0]].target = oldTarget;
  next.edges[out].target = head;
  next.edges[headIncoming[0]].target = nodeId;
  return { ok: true, doc: next };
}

function defaultEdgeLast(doc: GraphDoc, nodeId: string): void {
  const order = outgoing(doc, nodeId);
  const isDefault = (id: string) => doc.edges[id]?.forward_condition.type === 'unconditional';
  doc.nodes[nodeId].edge_order = [
    ...order.filter((id) => !isDefault(id)),
    ...order.filter(isDefault),
  ];
}

export function addEdge(
  doc: GraphDoc,
  source: string,
): { ok: true; doc: GraphDoc; id: string } | { ok: false; reason: EditorReason } {
  if (!doc.nodes[source]) return { ok: false, reason: 'missing' };
  const next = clone(doc);
  // Prefer a target this node does not already point at: two edges to the same
  // node would be a duplicate pair the validator refuses.
  const taken = new Set(outgoing(next, source).map((id) => next.edges[id].target));
  const candidates = [
    ...(next.nodes.end_node ? ['end_node'] : []),
    ...Object.keys(next.nodes),
  ];
  const target =
    candidates.find((id) => id !== source && id !== 'start_node' && !taken.has(id)) ?? '';
  const id = uniqueEdgeId(next, source, target);
  next.edges[id] = {
    source,
    target,
    forward_condition: { type: 'expression', expr: { eq: [{ $var: '' }, ''] } },
  };
  next.nodes[source].edge_order = [...outgoing(next, source)];
  defaultEdgeLast(next, source);
  return { ok: true, doc: next, id };
}

export function removeEdge(doc: GraphDoc, edgeId: string): GraphDoc {
  const next = clone(doc);
  delete next.edges[edgeId];
  for (const node of Object.values(next.nodes)) {
    if (node.edge_order) node.edge_order = node.edge_order.filter((id) => id !== edgeId);
  }
  return next;
}

export function setEdgeTarget(doc: GraphDoc, edgeId: string, target: string): GraphDoc {
  const next = clone(doc);
  if (next.edges[edgeId]) next.edges[edgeId].target = target;
  return next;
}

export function setEdgeCondition(
  doc: GraphDoc,
  edgeId: string,
  condition: Condition,
): EditResult {
  const edge = doc.edges[edgeId];
  if (!edge) return { ok: false, reason: 'missing' };
  if (condition.type === 'unconditional') {
    const other = outgoing(doc, edge.source).find(
      (id) => id !== edgeId && doc.edges[id]?.forward_condition.type === 'unconditional',
    );
    if (other) return { ok: false, reason: 'default_edge_once' };
  }
  const next = clone(doc);
  next.edges[edgeId].forward_condition = condition;
  defaultEdgeLast(next, edge.source);
  return { ok: true, doc: next };
}

export function moveEdge(doc: GraphDoc, edgeId: string, delta: number): EditResult {
  const edge = doc.edges[edgeId];
  if (!edge) return { ok: false, reason: 'missing' };
  const order = outgoing(doc, edge.source);
  const index = order.indexOf(edgeId);
  const to = index + delta;
  if (index < 0 || to < 0 || to >= order.length) return { ok: true, doc };
  const next = clone(doc);
  const list = [...order];
  [list[index], list[to]] = [list[to], list[index]];
  const last = list.length - 1;
  const defaultIndex = list.findIndex(
    (id) => next.edges[id]?.forward_condition.type === 'unconditional',
  );
  if (defaultIndex >= 0 && defaultIndex !== last) return { ok: false, reason: 'default_edge_last' };
  next.nodes[edge.source].edge_order = list;
  return { ok: true, doc: next };
}
