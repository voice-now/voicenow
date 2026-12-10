'use client';

import type { GraphDoc } from '@/lib/flow/graph-types';
import { useT } from '@/lib/i18n/use-t';

import { NODE_H, NODE_W, type Point } from './canvas-layout';
import { edgeLabelText } from './model';

/**
 * The condition pill at each curve's midpoint. Drawn in the graph layer but
 * counter-scaled, so it stays legible at 60% zoom instead of shrinking with the
 * cards; below 50% the canvas hides it rather than draw unreadable text. The
 * layer sits under the cards, so a pill can never block a card drag, and only
 * the pill itself takes pointer events.
 */
export function CanvasEdgeLabels({
  doc,
  positions,
  scale,
  show,
  onSelectSource,
}: {
  doc: GraphDoc;
  positions: Record<string, Point>;
  scale: number;
  show: boolean;
  onSelectSource: (id: string) => void;
}) {
  const { t } = useT();
  const words = t.graphEditor.canvas.edgeLabels;
  if (!show) return null;
  const inverse = scale > 0 ? 1 / scale : 1;

  return (
    <div className="pointer-events-none absolute inset-0" data-testid="graph-edge-labels">
      {Object.entries(doc.edges ?? {}).map(([id, edge]) => {
        const from = positions[edge.source];
        const to = positions[edge.target];
        if (!from || !to) return null;
        const x = (from.x + to.x) / 2 + NODE_W / 2;
        const y = (from.y + to.y + NODE_H) / 2;
        const text = edgeLabelText(edge.forward_condition, words);
        return (
          <button
            key={id}
            type="button"
            data-testid={`graph-edge-label-${id}`}
            title={text}
            onPointerDown={(event) => event.stopPropagation()}
            onClick={(event) => {
              event.stopPropagation();
              onSelectSource(edge.source);
            }}
            className="pointer-events-auto absolute max-w-[180px] truncate rounded-full border border-[hsl(var(--border))] bg-[hsl(var(--card))] px-2 py-0.5 text-[11px] leading-4 text-muted-foreground shadow-sm transition-colors hover:border-[hsl(var(--foreground))]/30 hover:text-[hsl(var(--foreground))] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[hsl(var(--ring))]"
            style={{
              left: x,
              top: y,
              transform: `translate(-50%, -50%) scale(${inverse})`,
            }}
          >
            {text}
          </button>
        );
      })}
    </div>
  );
}
