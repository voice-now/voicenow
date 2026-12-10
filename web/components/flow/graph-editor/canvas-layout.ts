import type { GraphDoc } from '@/lib/flow/graph-types';

/** Card geometry, shared by the canvas and the edge paths. */
export const NODE_W = 240;
export const NODE_H = 104;
const GAP_X = 56;
const GAP_Y = 104;
const PAD = 56;

export type Point = { x: number; y: number };
export type Layout = { positions: Record<string, Point>; width: number; height: number };

/**
 * Lay the graph out in rows: a node sits one row below its deepest parent, and
 * each row is centred. Deterministic, so the canvas never re-shuffles while the
 * tenant types, and a cycle cannot spin because the relaxation is bounded.
 */
export function layoutGraph(doc: GraphDoc): Layout {
  const ids = Object.keys(doc.nodes);
  if (!ids.length) return { positions: {}, width: 560, height: 360 };

  const parents = new Map<string, string[]>(ids.map((id) => [id, []]));
  for (const edge of Object.values(doc.edges ?? {})) {
    if (doc.nodes[edge.source] && doc.nodes[edge.target]) parents.get(edge.target)?.push(edge.source);
  }

  const rowsOf: Record<string, number> = {};
  for (const id of ids) rowsOf[id] = 0;
  const passes = Math.min(ids.length, 24);
  for (let pass = 0; pass < passes; pass += 1) {
    let changed = false;
    for (const id of ids) {
      const below = (parents.get(id) ?? []).reduce((max, parent) => Math.max(max, rowsOf[parent] + 1), 0);
      if (below > rowsOf[id]) {
        rowsOf[id] = below;
        changed = true;
      }
    }
    if (!changed) break;
  }

  const rows = new Map<number, string[]>();
  for (const id of ids) {
    const row = rows.get(rowsOf[id]) ?? [];
    row.push(id);
    rows.set(rowsOf[id], row);
  }

  const widest = Math.max(...[...rows.values()].map((row) => row.length));
  const width = Math.max(560, PAD * 2 + widest * NODE_W + Math.max(0, widest - 1) * GAP_X);
  const positions: Record<string, Point> = {};

  for (const [rowIndex, row] of [...rows.entries()].sort((a, b) => a[0] - b[0])) {
    const rowWidth = row.length * NODE_W + (row.length - 1) * GAP_X;
    const left = (width - rowWidth) / 2;
    row.forEach((id, index) => {
      positions[id] = { x: left + index * (NODE_W + GAP_X), y: PAD + rowIndex * (NODE_H + GAP_Y) };
    });
  }

  const deepest = Math.max(...rows.keys());
  return { positions, width, height: PAD * 2 + (deepest + 1) * (NODE_H + GAP_Y) };
}

export function clamp(value: number, min: number, max: number): number {
  return Math.min(max, Math.max(min, value));
}
