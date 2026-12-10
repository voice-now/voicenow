'use client';

import { CircleAlert } from 'lucide-react';

import type { AddableNodeType, GraphNode } from '@/lib/flow/graph-types';
import { useT } from '@/lib/i18n/use-t';
import { cn } from '@/lib/utils';

import { NODE_H, NODE_W, type Point } from './canvas-layout';
import { NODE_ICONS } from './node-icons';
import { NodePalette } from './NodePalette';

/**
 * One card on the canvas: the type and its id on top, one line of what the
 * node does, and the add handle underneath. A node the server refused keeps a
 * red outline and its first reason, so the problem is visible without opening
 * the inspector.
 */
export function CanvasNodeCard({
  id,
  node,
  summary,
  position,
  selected,
  reasons,
  onSelect,
  onAdd,
}: {
  id: string;
  node: GraphNode;
  summary: string;
  position: Point;
  selected: boolean;
  reasons: string[];
  onSelect: (id: string) => void;
  onAdd: (type: AddableNodeType) => void;
}) {
  const { t } = useT();
  const g = t.graphEditor;
  const Icon = NODE_ICONS[node.type];
  const hasProblem = reasons.length > 0;

  return (
    <div
      className="absolute flex flex-col items-center"
      style={{ left: position.x, top: position.y, width: NODE_W, height: NODE_H }}
      onPointerDown={(event) => event.stopPropagation()}
    >
      <button
        type="button"
        onClick={() => onSelect(id)}
        aria-pressed={selected}
        data-testid={`graph-node-${id}`}
        className={cn(
          'flex w-full flex-col items-start rounded-xl border bg-[hsl(var(--card))] px-3 py-2.5 text-left shadow-sm transition-[border-color,box-shadow]',
          'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[hsl(var(--ring))] focus-visible:ring-offset-2',
          selected
            ? 'border-[hsl(var(--ring))] ring-2 ring-[hsl(var(--ring))] shadow-md'
            : 'border-[hsl(var(--border))] hover:border-[hsl(var(--foreground))]/25',
          hasProblem && 'border-[hsl(var(--destructive))]',
        )}
      >
        <span className="flex w-full items-center gap-2">
          <Icon className="h-4 w-4 shrink-0 text-muted-foreground" aria-hidden />
          <span className="truncate text-[13px] font-medium">{g.nodeTypes[node.type]}</span>
          {hasProblem ? (
            <CircleAlert className="ml-auto h-3.5 w-3.5 shrink-0 text-destructive" aria-label={reasons[0]} />
          ) : null}
        </span>
        <span className="mt-1 w-full truncate text-[11px] text-muted-foreground">{summary}</span>
        <span className="mt-0.5 w-full truncate font-mono text-[10px] text-muted-foreground/70">{id}</span>
      </button>
      <div className="mt-1.5">
        <NodePalette anchorId={id} onPick={onAdd} />
      </div>
    </div>
  );
}
