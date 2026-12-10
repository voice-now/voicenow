'use client';

import { CircleAlert } from 'lucide-react';
import { useRef, useState, type KeyboardEvent, type PointerEvent } from 'react';

import type { AddableNodeType, GraphNode } from '@/lib/flow/graph-types';
import { useT } from '@/lib/i18n/use-t';
import { cn } from '@/lib/utils';

import {
  DRAG_THRESHOLD,
  NODE_H,
  NODE_W,
  type Bounds,
  type Point,
  dropPosition,
  nudgePosition,
} from './canvas-layout';
import { NODE_ICONS } from './node-icons';
import { NodePalette } from './NodePalette';

type DragState = {
  pointerId: number;
  startX: number;
  startY: number;
  base: Point;
  moved: boolean;
};

/**
 * One card on the canvas: the type and its id on top, one line of what the
 * node does, and the add handle underneath. The body is the drag handle: a
 * pointer that moves more than 3 px becomes a drag, one that does not stays a
 * click, and the palette handle is outside the body so it always works.
 */
export function CanvasNodeCard({
  id,
  node,
  summary,
  position,
  scale,
  bounds,
  selected,
  reasons,
  onSelect,
  onAdd,
  onMove,
}: {
  id: string;
  node: GraphNode;
  summary: string;
  position: Point;
  scale: number;
  bounds: Bounds;
  selected: boolean;
  reasons: string[];
  onSelect: (id: string) => void;
  onAdd: (type: AddableNodeType) => void;
  onMove: (id: string, position: Point) => void;
}) {
  const { t } = useT();
  const g = t.graphEditor;
  const Icon = NODE_ICONS[node.type];
  const hasProblem = reasons.length > 0;
  const drag = useRef<DragState | null>(null);
  const suppressClick = useRef(false);
  const [offset, setOffset] = useState<Point>({ x: 0, y: 0 });

  const onPointerDown = (event: PointerEvent<HTMLButtonElement>) => {
    if (event.button !== 0) return;
    event.stopPropagation();
    drag.current = {
      pointerId: event.pointerId,
      startX: event.clientX,
      startY: event.clientY,
      base: position,
      moved: false,
    };
    suppressClick.current = false;
    setOffset({ x: 0, y: 0 });
    event.currentTarget.setPointerCapture(event.pointerId);
  };

  const onPointerMove = (event: PointerEvent<HTMLButtonElement>) => {
    const state = drag.current;
    if (!state || state.pointerId !== event.pointerId) return;
    const dx = event.clientX - state.startX;
    const dy = event.clientY - state.startY;
    if (!state.moved && Math.hypot(dx, dy) <= DRAG_THRESHOLD) return;
    state.moved = true;
    const k = scale > 0 ? scale : 1;
    setOffset({ x: dx / k, y: dy / k });
  };

  const onPointerUp = (event: PointerEvent<HTMLButtonElement>) => {
    const state = drag.current;
    if (!state || state.pointerId !== event.pointerId) return;
    drag.current = null;
    if (event.currentTarget.hasPointerCapture(event.pointerId)) {
      event.currentTarget.releasePointerCapture(event.pointerId);
    }
    if (state.moved) {
      suppressClick.current = true;
      const delta = { x: event.clientX - state.startX, y: event.clientY - state.startY };
      onMove(id, dropPosition(state.base, delta, scale, bounds));
    }
    setOffset({ x: 0, y: 0 });
  };

  const onKeyDown = (event: KeyboardEvent<HTMLButtonElement>) => {
    const step = event.shiftKey ? 24 : 8;
    const delta =
      event.key === 'ArrowLeft'
        ? { x: -step, y: 0 }
        : event.key === 'ArrowRight'
          ? { x: step, y: 0 }
          : event.key === 'ArrowUp'
            ? { x: 0, y: -step }
            : event.key === 'ArrowDown'
              ? { x: 0, y: step }
              : null;
    if (!delta) return;
    event.preventDefault();
    event.stopPropagation();
    onMove(id, nudgePosition(position, delta.x, delta.y, bounds));
  };

  return (
    <div
      className="absolute flex flex-col items-center"
      style={{
        left: position.x + offset.x,
        top: position.y + offset.y,
        width: NODE_W,
        height: NODE_H,
      }}
      onPointerDown={(event) => event.stopPropagation()}
    >
      <button
        type="button"
        onClick={(event) => {
          if (suppressClick.current) {
            suppressClick.current = false;
            event.preventDefault();
            return;
          }
          onSelect(id);
        }}
        onPointerDown={onPointerDown}
        onPointerMove={onPointerMove}
        onPointerUp={onPointerUp}
        onPointerCancel={() => {
          drag.current = null;
          setOffset({ x: 0, y: 0 });
        }}
        onKeyDown={onKeyDown}
        aria-pressed={selected}
        data-testid={`graph-node-${id}`}
        className={cn(
          'flex w-full touch-none select-none flex-col items-start rounded-xl border bg-[hsl(var(--card))] px-3 py-2.5 text-left shadow-sm transition-[border-color,box-shadow]',
          'cursor-grab active:cursor-grabbing',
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
