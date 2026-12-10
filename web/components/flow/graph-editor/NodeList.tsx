'use client';

import { ArrowUpToLine, CircleAlert, Copy, Square, Trash2 } from 'lucide-react';

import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Pane, PaneBody, PaneHeader } from '@/components/layout/prototype-workspace';
import type { AddableNodeType, GraphDoc } from '@/lib/flow/graph-types';
import { useT } from '@/lib/i18n/use-t';
import { cn } from '@/lib/utils';

import {
  deleteNode,
  duplicateNode,
  insertNode,
  moveNodeFirst,
  nodeProblemReasons,
  nodeSummary,
} from './model';
import type { MappedErrors } from './model';
import type { ChangeDoc, Refuse } from './editor-props';
import { NodePalette } from './NodePalette';
import { NODE_ICONS } from './node-icons';

/**
 * The left pane: one card-shaped row per node in flow order. Nothing here
 * mutates the document; every action goes through the pure model and the pane
 * is re-rendered from the new document. The add handle at the bottom of a card
 * opens the palette anchored to that node.
 */
export function NodeList({
  doc,
  order,
  selected,
  mapped,
  onSelect,
  onChangeDoc,
  onRefuse,
}: {
  doc: GraphDoc;
  order: string[];
  selected: string;
  mapped: MappedErrors | null;
  onSelect: (id: string) => void;
  onChangeDoc: ChangeDoc;
  onRefuse: Refuse;
}) {
  const { t } = useT();
  const g = t.graphEditor.nodeList;

  const add = (type: AddableNodeType, anchorId: string) => {
    const result = insertNode(doc, type, anchorId);
    if (!result.id) return;
    onChangeDoc(result.doc);
    onSelect(result.id);
  };

  return (
    <Pane label={g.title} testId="graph-node-list" className="min-h-0 flex-1">
      <PaneHeader title={g.title} meta={g.meta.replace('{n}', String(order.length))} />
      <PaneBody className="p-3 pb-16">
        {order.length === 0 ? <p className="p-2 text-sm text-muted-foreground">{g.empty}</p> : null}
        <ol className="space-y-2">
          {order.map((id) => {
            const node = doc.nodes[id];
            if (!node) return null;
            const Icon = NODE_ICONS[node.type] ?? Square;
            const problems = nodeProblemReasons(mapped, id);
            const summary = nodeSummary(node) || t.graphEditor.nodeHints[node.type];
            const active = id === selected;
            return (
              <li key={id}>
                <div
                  className={cn(
                    'rounded-xl border bg-[hsl(var(--card))] transition-colors',
                    problems.length
                      ? 'border-[hsl(var(--destructive))]'
                      : active
                        ? 'border-[hsl(var(--primary))]'
                        : 'border-[hsl(var(--border))]',
                  )}
                  data-testid={`graph-node-row-${id}`}
                  data-invalid={problems.length ? 'true' : undefined}
                >
                  <div className="flex items-start gap-2 p-3">
                    <button
                      type="button"
                      onClick={() => onSelect(id)}
                      aria-current={active ? 'true' : undefined}
                      className="flex min-w-0 flex-1 items-start gap-2 rounded-lg text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[hsl(var(--ring))]"
                    >
                      <span className="mt-0.5 grid h-6 w-6 shrink-0 place-items-center rounded-md bg-[hsl(var(--muted))] text-[hsl(var(--muted-foreground))]">
                        <Icon className="h-3.5 w-3.5" aria-hidden />
                      </span>
                      <span className="min-w-0 flex-1">
                        <span className="flex items-center gap-1.5">
                          <span className="truncate text-sm font-medium">{id}</span>
                          <span className="truncate text-xs text-muted-foreground">
                            {t.graphEditor.nodeTypes[node.type]}
                          </span>
                        </span>
                        <span className="mt-0.5 block truncate text-xs text-muted-foreground">
                          {summary}
                        </span>
                        {problems.length ? (
                          <span className="mt-1 flex items-center gap-1 text-xs text-[hsl(var(--destructive))]">
                            <CircleAlert className="h-3.5 w-3.5 shrink-0" aria-hidden />
                            <span className="truncate">{problems[0]}</span>
                            {problems.length > 1 ? (
                              <Badge variant="destructive" className="px-1.5 py-0 text-[10px]">
                                {problems.length}
                              </Badge>
                            ) : null}
                          </span>
                        ) : null}
                      </span>
                    </button>
                  </div>
                  <div className="flex items-center justify-between gap-2 border-t border-[hsl(var(--border))] px-3 py-1.5">
                    <NodePalette anchorId={id} onPick={(type) => add(type, id)} />
                    <div className="flex items-center gap-0.5">
                      <Button
                        type="button"
                        variant="ghost"
                        size="icon"
                        className="h-7 w-7"
                        aria-label={g.moveFirst}
                        title={g.moveFirst}
                        onClick={() => {
                          const result = moveNodeFirst(doc, id);
                          if (result.ok) onChangeDoc(result.doc);
                          else onRefuse(result.reason);
                        }}
                      >
                        <ArrowUpToLine className="h-3.5 w-3.5" aria-hidden />
                      </Button>
                      <Button
                        type="button"
                        variant="ghost"
                        size="icon"
                        className="h-7 w-7"
                        aria-label={g.duplicate}
                        title={g.duplicate}
                        onClick={() => {
                          const result = duplicateNode(doc, id);
                          if (!result.id) return;
                          onChangeDoc(result.doc);
                          onSelect(result.id);
                        }}
                      >
                        <Copy className="h-3.5 w-3.5" aria-hidden />
                      </Button>
                      <Button
                        type="button"
                        variant="ghost"
                        size="icon"
                        className="h-7 w-7 text-destructive"
                        aria-label={g.remove}
                        title={g.remove}
                        onClick={() => {
                          const result = deleteNode(doc, id);
                          if (!result.ok) {
                            onRefuse(result.reason);
                            return;
                          }
                          onChangeDoc(result.doc);
                          if (id === selected) onSelect('');
                        }}
                      >
                        <Trash2 className="h-3.5 w-3.5" aria-hidden />
                      </Button>
                    </div>
                  </div>
                </div>
              </li>
            );
          })}
        </ol>
      </PaneBody>
    </Pane>
  );
}
