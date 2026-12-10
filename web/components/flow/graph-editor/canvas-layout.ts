import type { GraphDoc } from '@/lib/flow/graph-types';

/** Card geometry, shared by the canvas, the drag maths and the edge paths. */
export const NODE_W = 240;
export const NODE_H = 104;
export const GAP_X = 56;
export const GAP_Y = 104;
const PAD = 56;

/** One row below another card. */
export const ROW_STEP = NODE_H + GAP_Y;

/** The editor snaps a dropped card to this grid, in graph pixels. */
export const GRID = 8;

/** A pointer has to move more than this many screen pixels to become a drag. */
export const DRAG_THRESHOLD = 3;

/**
 * The smallest world a card can be dragged across. Small graphs would
 * otherwise pin every card against the layout edge; the world is only a
 * boundary, not the drawn extent.
 */
export const MIN_WORLD_W = 1200;
export const MIN_WORLD_H = 800;

export type Point = { x: number; y: number };
export type Bounds = { width: number; height: number };
export type Layout = {
  positions: Record<string, Point>;
  width: number;
  height: number;
  /** The rectangle a dragged card must stay inside. */
  bounds: Bounds;
};

/**
 * Lay the graph out in rows: a node sits one row below its deepest parent, and
 * each row is centred. Deterministic, so the canvas never re-shuffles while the
 * tenant types, and a cycle cannot spin because the relaxation is bounded.
 *
 * A node that carries a stored `position` keeps it: the auto layout still
 * produces a fallback, but the document wins, so the same graph opens the same
 * way for everyone.
 */
export function layoutGraph(doc: GraphDoc): Layout {
  const ids = Object.keys(doc.nodes);
  if (!ids.length) {
    return {
      positions: {},
      width: 560,
      height: 360,
      bounds: { width: MIN_WORLD_W, height: MIN_WORLD_H },
    };
  }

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
  let width = Math.max(560, PAD * 2 + widest * NODE_W + Math.max(0, widest - 1) * GAP_X);
  const positions: Record<string, Point> = {};

  for (const [rowIndex, row] of [...rows.entries()].sort((a, b) => a[0] - b[0])) {
    const rowWidth = row.length * NODE_W + (row.length - 1) * GAP_X;
    const left = (width - rowWidth) / 2;
    row.forEach((id, index) => {
      positions[id] = { x: left + index * (NODE_W + GAP_X), y: PAD + rowIndex * ROW_STEP };
    });
  }

  const deepest = Math.max(...rows.keys());
  let height = PAD * 2 + (deepest + 1) * ROW_STEP;

  for (const id of ids) {
    const stored = doc.nodes[id]?.position;
    if (!stored || !Number.isFinite(stored.x) || !Number.isFinite(stored.y)) continue;
    positions[id] = { x: stored.x, y: stored.y };
    width = Math.max(width, stored.x + NODE_W + PAD);
    height = Math.max(height, stored.y + NODE_H + PAD);
  }

  return {
    positions,
    width,
    height,
    bounds: { width: Math.max(width, MIN_WORLD_W), height: Math.max(height, MIN_WORLD_H) },
  };
}

export function clamp(value: number, min: number, max: number): number {
  return Math.min(max, Math.max(min, value));
}

/** Round to the editor's grid. */
export function snap(value: number): number {
  return Math.round(value / GRID) * GRID;
}

export function snapPoint(point: Point): Point {
  return { x: snap(point.x), y: snap(point.y) };
}

/** Keep a card's top-left corner inside the world, leaving its full card visible. */
export function clampPoint(point: Point, bounds: Bounds): Point {
  return {
    x: clamp(point.x, 0, Math.max(0, bounds.width - NODE_W)),
    y: clamp(point.y, 0, Math.max(0, bounds.height - NODE_H)),
  };
}

/**
 * Where a card lands after a drag. `delta` is in screen pixels and is divided
 * by the current viewport scale, so a drag at 60% zoom still moves the card
 * under the pointer; the result is snapped to the grid and kept in bounds.
 */
export function dropPosition(start: Point, delta: Point, scale: number, bounds: Bounds): Point {
  const k = Number.isFinite(scale) && scale > 0 ? scale : 1;
  return clampPoint(snapPoint({ x: start.x + delta.x / k, y: start.y + delta.y / k }), bounds);
}

/** A card moved by the arrow keys: one grid step, or three with Shift. */
export function nudgePosition(start: Point, dx: number, dy: number, bounds: Bounds): Point {
  return clampPoint(snapPoint({ x: start.x + dx, y: start.y + dy }), bounds);
}
