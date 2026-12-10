/**
 * Maps the server's `nodes[i].field` pointers onto the node, capture row or
 * edge that owns them.
 */
import type { GraphDoc, ServerError } from '@/lib/flow/graph-types';
import { outgoing } from './model-core';

export type MappedError = {
  kind: 'node' | 'edge';
  /** Path inside the node, e.g. `capture[0].key`; empty means the node itself. */
  field: string;
  /** First path segment, so a form field can look its messages up by key. */
  fieldKey: string;
  edgeId?: string;
  message: string;
};

export type MappedErrors = {
  byNode: Record<string, MappedError[]>;
  graph: ServerError[];
  total: number;
};

/** Map every `nodes[i].field` / `nodes[i].edges[j].field` path onto its owner. */
export function mapServerErrors(doc: GraphDoc, errors: ServerError[]): MappedErrors {
  const ids = Object.keys(doc.nodes);
  const mapped: MappedErrors = { byNode: {}, graph: [], total: errors.length };
  for (const error of errors) {
    const match = /^nodes\[(\d+)\](?:\.edges\[(\d+)\])?(?:\.(.+))?$/.exec(error.path);
    if (!match) {
      mapped.graph.push(error);
      continue;
    }
    const nodeId = ids[Number(match[1])];
    if (!nodeId) {
      mapped.graph.push(error);
      continue;
    }
    const field = match[3] ?? '';
    const fieldKey = field.split(/[.[]/)[0];
    const list = mapped.byNode[nodeId] ?? (mapped.byNode[nodeId] = []);
    if (match[2] === undefined) {
      list.push({ kind: 'node', field, fieldKey, message: error.message });
    } else {
      const edgeId = outgoing(doc, nodeId)[Number(match[2])];
      list.push({ kind: 'edge', field, fieldKey, edgeId, message: error.message });
    }
  }
  return mapped;
}

/** Messages for one field path; a group path (`capture`) also matches its rows. */
export function messagesAt(
  mapped: MappedErrors | null,
  nodeId: string,
  path: string,
  kind: 'node' | 'edge' = 'node',
): string[] {
  return (mapped?.byNode[nodeId] ?? [])
    .filter(
      (item) =>
        item.kind === kind &&
        (item.field === path ||
          item.field.startsWith(`${path}.`) ||
          item.field.startsWith(`${path}[`)),
    )
    .map((item) => item.message);
}

/** The reason a node row shows: the message text without its field prefix. */
export function nodeProblemReasons(mapped: MappedErrors | null, nodeId: string): string[] {
  return (mapped?.byNode[nodeId] ?? []).map((item) => item.message);
}

export function nodeProblemCount(mapped: MappedErrors | null, nodeId: string): number {
  return mapped?.byNode[nodeId]?.length ?? 0;
}

/**
 * Messages the node itself owns (path `nodes[i]`, no field), which no field
 * can show inline. Field messages stay under their field.
 */
export function nodeLevelMessages(mapped: MappedErrors | null, nodeId: string): string[] {
  return (mapped?.byNode[nodeId] ?? [])
    .filter((item) => item.kind === 'node' && !item.field)
    .map((item) => item.message);
}

export type ProblemGroup = { nodeId: string; messages: string[] };

/**
 * Problems grouped by node in flow order, plus any node the order does not
 * know (an unreachable node still has to appear). Graph-wide messages are not
 * in here; `mapped.graph` holds them.
 */
export function problemGroups(mapped: MappedErrors | null, order: string[]): ProblemGroup[] {
  if (!mapped) return [];
  const known = order.filter((id) => mapped.byNode[id]?.length);
  const rest = Object.keys(mapped.byNode).filter(
    (id) => mapped.byNode[id].length && !known.includes(id),
  );
  return [...known, ...rest].map((nodeId) => ({
    nodeId,
    messages: (mapped.byNode[nodeId] ?? []).map((item) => item.message),
  }));
}
