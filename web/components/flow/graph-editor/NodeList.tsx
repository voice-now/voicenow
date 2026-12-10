'use client';

import {
  ArrowUpToLine,
  Clock,
  Copy,
  MessageSquare,
  PenLine,
  Play,
  Plus,
  Sparkles,
  Square,
  Trash2,
  UserRound,
  Wrench,
} from 'lucide-react';
import type { LucideIcon } from 'lucide-react';

import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu';
import { Pane, PaneBody, PaneHeader } from '@/components/layout/prototype-workspace';
import { ADDABLE_NODE_TYPES } from '@/lib/flow/graph-types';
import type { AddableNodeType, GraphDoc, NodeType } from '@/lib/flow/graph-types';
import { useT } from '@/lib/i18n/use-t';
import { cn } from '@/lib/utils';

import { deleteNode, duplicateNode, insertNode, moveNodeFirst, nodeSummary } from './model';
import type { MappedErrors } from './model';
import type { ChangeDoc, Refuse } from './editor-props';

export const NODE_ICONS: Record<NodeType, LucideIcon> = {
  start: Play,
  say: MessageSquare,
  wait: Clock,
  prompt_agent: Sparkles,
  tool: Wrench,
  update_state: PenLine,
  handoff: UserRound,
  end: Square,
};

/**
 * The left pane: nodes in flow order from `start`, with the three rewiring
 * actions. Nothing here mutates the document; every action goes through the
 * pure model and the pane is re-rendered from the new document.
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
  const add = (type: AddableNodeType) => {
    const result = insertNode(doc, type, selected || 'start_node');
    if (!result.id) return;
    onChangeDoc(result.doc);
    onSelect(result.id);
  };

  return (
    <Pane label={g.title} testId="graph-node-list" className="min-h-0">
      <PaneHeader
        title={g.title}
        meta={g.meta.replace('{n}', String(order.length))}
        actions={
          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <Button type="button" variant="outline" size="sm">
                <Plus className="h-4 w-4" aria-hidden />
                {g.add}
              </Button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end" className="w-56">
              <DropdownMenuLabel>{g.addType}</DropdownMenuLabel>
              {ADDABLE_NODE_TYPES.map((type) => {
                const Icon = NODE_ICONS[type];
                return (
                  <DropdownMenuItem key={type} onSelect={() => add(type)}>
                    <Icon className="h-4 w-4" aria-hidden />
                    <span className="ml-2">{t.graphEditor.nodeTypes[type]}</span>
                  </DropdownMenuItem>
                );
              })}
            </DropdownMenuContent>
          </DropdownMenu>
        }
      />
      <PaneBody className="p-2">
        {order.length === 0 ? (
          <p className="p-3 text-sm text-muted-foreground">{g.empty}</p>
        ) : null}
        <ol className="space-y-1">
          {order.map((id, index) => {
            const node = doc.nodes[id];
            if (!node) return null;
            const Icon = NODE_ICONS[node.type] ?? Square;
            const issues = mapped?.byNode[id]?.length ?? 0;
            const summary = nodeSummary(node);
            const active = id === selected;
            return (
              <li key={id}>
                <div
                  className={cn(
                    'group flex items-start gap-2 rounded-[10px] border px-2 py-2',
                    active
                      ? 'border-[hsl(var(--primary))] bg-[hsl(var(--accent))]'
                      : 'border-transparent hover:bg-[hsl(var(--secondary))]',
                  )}
                >
                  <button
                    type="button"
                    onClick={() => onSelect(id)}
                    aria-current={active ? 'true' : undefined}
                    className="flex min-w-0 flex-1 items-start gap-2 rounded-[8px] text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[hsl(var(--ring))]"
                  >
                    <span className="mt-0.5 text-muted-foreground">
                      <Icon className="h-4 w-4" aria-hidden />
                    </span>
                    <span className="min-w-0 flex-1">
                      <span className="flex items-center gap-1.5">
                        <span className="truncate text-sm font-medium">{id}</span>
                        {issues ? (
                          <Badge variant="destructive" className="px-1.5 py-0 text-[10px]">
                            {issues}
                          </Badge>
                        ) : null}
                      </span>
                      <span className="mt-0.5 block truncate text-xs text-muted-foreground">
                        {summary || t.graphEditor.nodeHints[node.type]}
                      </span>
                    </span>
                  </button>
                  <div className="flex shrink-0 items-center opacity-60 transition-opacity group-hover:opacity-100 focus-within:opacity-100">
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
                {index < order.length - 1 ? <div className="ml-4 h-2 border-l border-[hsl(var(--border))]" /> : null}
              </li>
            );
          })}
        </ol>
      </PaneBody>
    </Pane>
  );
}
