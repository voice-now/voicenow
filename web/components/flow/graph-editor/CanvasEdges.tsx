'use client';

import type { GraphDoc } from '@/lib/flow/graph-types';

import { NODE_H, NODE_W, type Point } from './canvas-layout';

/**
 * The edges, drawn under the cards. A straight cubic from the bottom of one
 * card to the top of the next reads as a vertical flow; the arrow marks the
 * direction, so a graph never has to be read by colour.
 */
export function CanvasEdges({ doc, positions }: { doc: GraphDoc; positions: Record<string, Point> }) {
  return (
    <svg className="pointer-events-none absolute inset-0" width="100%" height="100%" aria-hidden>
      <defs>
        <marker
          id="graph-arrow"
          viewBox="0 0 10 10"
          refX="9"
          refY="5"
          markerWidth="5"
          markerHeight="5"
          orient="auto-start-reverse"
        >
          <path d="M 0 0 L 10 5 L 0 10 z" fill="hsl(var(--border))" />
        </marker>
      </defs>
      {Object.entries(doc.edges ?? {}).map(([id, edge]) => {
        const from = positions[edge.source];
        const to = positions[edge.target];
        if (!from || !to) return null;
        const x1 = from.x + NODE_W / 2;
        const y1 = from.y + NODE_H;
        const x2 = to.x + NODE_W / 2;
        const y2 = to.y;
        const bend = Math.max(24, Math.abs(y2 - y1) / 2);
        return (
          <path
            key={id}
            d={`M ${x1} ${y1} C ${x1} ${y1 + bend}, ${x2} ${y2 - bend}, ${x2} ${y2}`}
            fill="none"
            stroke="hsl(var(--border))"
            strokeWidth={1.5}
            markerEnd="url(#graph-arrow)"
          />
        );
      })}
    </svg>
  );
}
