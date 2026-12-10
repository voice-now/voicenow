'use client';

import { CircleAlert, CircleCheck } from 'lucide-react';
import { useState } from 'react';

import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover';
import { useT } from '@/lib/i18n/use-t';

import { problemGroups } from './model';
import type { MappedErrors } from './model';

/**
 * The pill pinned to the bottom of the editor. When the server refused the
 * last save it opens the full list and jumps to the node that owns a problem;
 * when there is nothing wrong it is a plain, non-interactive label.
 */
export function ProblemsPill({
  mapped,
  order,
  onSelect,
}: {
  mapped: MappedErrors | null;
  order: string[];
  onSelect: (id: string) => void;
}) {
  const { t } = useT();
  const g = t.graphEditor.problems;
  const total = mapped?.total ?? 0;
  const groups = problemGroups(mapped, order);
  const graph = mapped?.graph ?? [];
  const [open, setOpen] = useState(false);

  if (!total) {
    return (
      <span
        className="pointer-events-auto inline-flex items-center gap-1.5 rounded-full border border-[hsl(var(--border))] bg-[hsl(var(--background))] px-3 py-1.5 text-xs text-muted-foreground shadow-sm"
        data-testid="graph-problems-pill"
      >
        <CircleCheck className="h-3.5 w-3.5" aria-hidden />
        {g.none}
      </span>
    );
  }

  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild>
        <button
          type="button"
          data-testid="graph-problems-pill"
          className="pointer-events-auto inline-flex items-center gap-1.5 rounded-full border border-[hsl(var(--destructive))] bg-[hsl(var(--background))] px-3 py-1.5 text-xs font-medium text-[hsl(var(--destructive))] shadow-sm hover:bg-[hsl(var(--destructive))]/5 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[hsl(var(--ring))] focus-visible:ring-offset-2"
        >
          <CircleAlert className="h-3.5 w-3.5" aria-hidden />
          {g.count.replace('{n}', String(total))}
        </button>
      </PopoverTrigger>
      <PopoverContent side="top" align="start" sideOffset={6} className="w-80 p-3">
        <div className="max-h-72 overflow-y-auto" data-testid="graph-problems-panel">
          <p className="text-sm font-medium">{g.title}</p>
          <p className="mt-1 text-xs leading-snug text-muted-foreground">{g.hint}</p>
          <div className="mt-2 space-y-2">
            {groups.map((group) => (
              <div key={group.nodeId}>
                <button
                  type="button"
                  onClick={() => {
                    onSelect(group.nodeId);
                    setOpen(false);
                  }}
                  className="rounded-sm text-left text-xs font-medium underline underline-offset-2 hover:no-underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[hsl(var(--ring))]"
                >
                  {g.node.replace('{id}', group.nodeId).replace('{n}', String(group.messages.length))}
                </button>
                <ul className="mt-0.5 space-y-0.5">
                  {group.messages.map((message, index) => (
                    <li key={index} className="text-xs leading-snug text-[hsl(var(--destructive))]">
                      {message}
                    </li>
                  ))}
                </ul>
              </div>
            ))}
            {graph.length ? (
              <div>
                <p className="text-xs font-medium">{g.graph}</p>
                <ul className="mt-0.5 space-y-0.5">
                  {graph.map((error, index) => (
                    <li key={index} className="text-xs leading-snug text-[hsl(var(--destructive))]">
                      {error.path ? `${error.path}: ` : ''}
                      {error.message}
                    </li>
                  ))}
                </ul>
              </div>
            ) : null}
          </div>
        </div>
      </PopoverContent>
    </Popover>
  );
}
