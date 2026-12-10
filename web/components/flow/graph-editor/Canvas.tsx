'use client';

import { Minus, Plus, Redo2, Scan, Undo2 } from 'lucide-react';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';

import type { AddableNodeType, GraphDoc } from '@/lib/flow/graph-types';
import { useT } from '@/lib/i18n/use-t';

import { clamp, layoutGraph, type Point } from './canvas-layout';
import { CanvasEdgeLabels } from './CanvasEdgeLabels';
import { CanvasEdges } from './CanvasEdges';
import { CanvasNodeCard } from './CanvasNodeCard';
import type { ChangeDoc, Refuse } from './editor-props';
import { insertNode, nodeProblemReasons, nodeSummary } from './model';
import type { MappedErrors } from './model';

const MIN_ZOOM = 0.35;
const MAX_ZOOM = 1.8;
const LABEL_MIN_ZOOM = 0.5;

/**
 * The canvas: a dotted surface that pans and zooms, with one card per node and
 * the edges drawn between them. Positions come from the document, not from the
 * browser, so the same graph looks the same every time it is opened.
 */
export function Canvas({
  doc,
  order,
  selected,
  mapped,
  canUndo,
  canRedo,
  onSelect,
  onChangeDoc,
  onMoveNode,
  onSelectEdgeSource,
  onUndo,
  onRedo,
  onRefuse,
}: {
  doc: GraphDoc;
  order: string[];
  selected: string;
  mapped: MappedErrors | null;
  canUndo: boolean;
  canRedo: boolean;
  onSelect: (id: string) => void;
  onChangeDoc: ChangeDoc;
  onMoveNode: (id: string, position: Point) => void;
  onSelectEdgeSource: (id: string) => void;
  onUndo: () => void;
  onRedo: () => void;
  onRefuse: Refuse;
}) {
  const { t } = useT();
  const g = t.graphEditor.canvas;
  const layout = useMemo(() => layoutGraph(doc), [doc]);
  const [view, setView] = useState({ x: 0, y: 0, k: 1 });
  const surface = useRef<HTMLDivElement>(null);
  const panning = useRef<{ startX: number; startY: number; originX: number; originY: number } | null>(null);
  const initialWidth = useRef(layout.width);

  const fit = useCallback(() => {
    const element = surface.current;
    if (!element) return;
    const box = element.getBoundingClientRect();
    if (!box.width || !box.height) return;
    const k = clamp(Math.min(box.width / layout.width, box.height / layout.height), 0.6, 1);
    setView({ k, x: (box.width - layout.width * k) / 2, y: (box.height - layout.height * k) / 2 });
  }, [layout.width, layout.height]);

  useEffect(() => {
    // Open at 100% with the chain centred and its top visible: shrinking a long
    // chain to fit makes every card unreadable, which is the one thing a graph
    // editor cannot afford. This runs on mount only, so dragging a card (which
    // grows the layout) never resets the tenant's pan and zoom.
    const element = surface.current;
    if (!element) return;
    const box = element.getBoundingClientRect();
    setView({ k: 1, x: Math.max(24, (box.width - initialWidth.current) / 2), y: 24 });
  }, []);

  // Wheel zooms around the cursor; the listener is native so it can cancel the
  // page scroll, which React's passive listener cannot do.
  useEffect(() => {
    const element = surface.current;
    if (!element) return;
    const onWheel = (event: WheelEvent) => {
      event.preventDefault();
      const box = element.getBoundingClientRect();
      const px = event.clientX - box.left;
      const py = event.clientY - box.top;
      setView((current) => {
        const next = clamp(current.k * (event.deltaY > 0 ? 0.92 : 1.08), MIN_ZOOM, MAX_ZOOM);
        return { k: next, x: px - ((px - current.x) * next) / current.k, y: py - ((py - current.y) * next) / current.k };
      });
    };
    element.addEventListener('wheel', onWheel, { passive: false });
    return () => element.removeEventListener('wheel', onWheel);
  }, []);

  const zoom = (factor: number) => {
    const element = surface.current;
    if (!element) return;
    const box = element.getBoundingClientRect();
    setView((current) => {
      const next = clamp(current.k * factor, MIN_ZOOM, MAX_ZOOM);
      const cx = box.width / 2;
      const cy = box.height / 2;
      return { k: next, x: cx - ((cx - current.x) * next) / current.k, y: cy - ((cy - current.y) * next) / current.k };
    });
  };

  const add = (anchorId: string, type: AddableNodeType) => {
    const result = insertNode(doc, type, anchorId);
    if (!result.id) return;
    onChangeDoc(result.doc);
    onSelect(result.id);
  };

  const toolButton =
    'grid h-7 w-7 place-items-center rounded-full text-muted-foreground transition-colors hover:bg-[hsl(var(--accent))] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[hsl(var(--ring))] disabled:pointer-events-none disabled:opacity-35';

  return (
    <div
      ref={surface}
      data-testid="graph-canvas"
      aria-label={g.label}
      className="relative h-full min-h-0 flex-1 overflow-hidden rounded-xl border border-[hsl(var(--border))] bg-[hsl(var(--card))] [background-image:radial-gradient(hsl(var(--border))_1px,transparent_1px)] [background-size:20px_20px]"
      onPointerDown={(event) => {
        panning.current = { startX: event.clientX, startY: event.clientY, originX: view.x, originY: view.y };
        event.currentTarget.setPointerCapture(event.pointerId);
      }}
      onPointerMove={(event) => {
        const start = panning.current;
        if (!start) return;
        setView((current) => ({
          ...current,
          x: start.originX + (event.clientX - start.startX),
          y: start.originY + (event.clientY - start.startY),
        }));
      }}
      onPointerUp={() => {
        panning.current = null;
      }}
      onPointerCancel={() => {
        panning.current = null;
      }}
    >
      <div
        className="absolute origin-top-left"
        style={{
          width: layout.width,
          height: layout.height,
          transform: `translate(${view.x}px, ${view.y}px) scale(${view.k})`,
        }}
      >
        <CanvasEdges doc={doc} positions={layout.positions} />
        <CanvasEdgeLabels
          doc={doc}
          positions={layout.positions}
          scale={view.k}
          show={view.k >= LABEL_MIN_ZOOM}
          onSelectSource={onSelectEdgeSource}
        />
        {order.map((id) => {
          const node = doc.nodes[id];
          const position = layout.positions[id];
          if (!node || !position) return null;
          return (
            <CanvasNodeCard
              key={id}
              id={id}
              node={node}
              summary={nodeSummary(node)}
              position={position}
              scale={view.k}
              bounds={layout.bounds}
              selected={id === selected}
              reasons={nodeProblemReasons(mapped, id)}
              onSelect={onSelect}
              onAdd={(type) => add(id, type)}
              onMove={onMoveNode}
            />
          );
        })}
      </div>

      <div className="absolute left-3 top-3 flex items-center gap-1 rounded-full border border-[hsl(var(--border))] bg-[hsl(var(--card))] p-1 shadow-sm">
        <button
          type="button"
          onClick={onUndo}
          disabled={!canUndo}
          aria-label={g.undo}
          title={g.undo}
          data-testid="graph-undo"
          className={toolButton}
        >
          <Undo2 className="h-3.5 w-3.5" aria-hidden />
        </button>
        <button
          type="button"
          onClick={onRedo}
          disabled={!canRedo}
          aria-label={g.redo}
          title={g.redo}
          data-testid="graph-redo"
          className={toolButton}
        >
          <Redo2 className="h-3.5 w-3.5" aria-hidden />
        </button>
        <span aria-hidden className="mx-0.5 h-4 w-px bg-[hsl(var(--border))]" />
        <button
          type="button"
          onClick={() => zoom(0.9)}
          aria-label={g.zoomOut}
          title={g.zoomOut}
          className={toolButton}
        >
          <Minus className="h-3.5 w-3.5" aria-hidden />
        </button>
        <button type="button" onClick={fit} aria-label={g.fit} title={g.fit} className={toolButton}>
          <Scan className="h-3.5 w-3.5" aria-hidden />
        </button>
        <button
          type="button"
          onClick={() => zoom(1.1)}
          aria-label={g.zoomIn}
          title={g.zoomIn}
          className={toolButton}
        >
          <Plus className="h-3.5 w-3.5" aria-hidden />
        </button>
      </div>
    </div>
  );
}
