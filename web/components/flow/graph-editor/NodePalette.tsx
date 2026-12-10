'use client';

import { Plus } from 'lucide-react';
import { useRef, useState, type KeyboardEvent } from 'react';

import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover';
import type { AddableNodeType } from '@/lib/flow/graph-types';
import { useT } from '@/lib/i18n/use-t';
import { cn } from '@/lib/utils';

import { PALETTE_TYPES, paletteIntent } from './model';
import { NODE_ICONS } from './node-icons';

/**
 * The add control under a node card: a compact one-column menu anchored to the
 * node it adds after. Arrow keys, Home/End and Enter work without a mouse;
 * Escape closes and returns focus to the handle.
 */
export function NodePalette({
  anchorId,
  onPick,
}: {
  anchorId: string;
  onPick: (type: AddableNodeType) => void;
}) {
  const { t } = useT();
  const g = t.graphEditor.palette;
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const trigger = useRef<HTMLButtonElement>(null);
  const list = useRef<HTMLDivElement>(null);

  const close = () => {
    setOpen(false);
    trigger.current?.focus();
  };

  const choose = (type: AddableNodeType) => {
    onPick(type);
    close();
  };

  const onKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    const intent = paletteIntent(event.key, active);
    if (intent.type === 'none') return;
    event.preventDefault();
    if (intent.type === 'active') setActive(intent.index);
    if (intent.type === 'choose') choose(PALETTE_TYPES[intent.index]);
    if (intent.type === 'close') close();
  };

  return (
    <Popover
      open={open}
      onOpenChange={(next) => {
        setOpen(next);
        if (next) setActive(0);
      }}
    >
      <PopoverTrigger asChild>
        <button
          ref={trigger}
          type="button"
          aria-label={g.label.replace('{id}', anchorId)}
          title={g.label.replace('{id}', anchorId)}
          className="grid h-6 w-6 place-items-center rounded-full bg-[hsl(var(--foreground))] text-[hsl(var(--background))] shadow-sm transition-colors hover:bg-[hsl(var(--foreground))]/85 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[hsl(var(--ring))] focus-visible:ring-offset-2"
        >
          <Plus className="h-3.5 w-3.5" aria-hidden />
        </button>
      </PopoverTrigger>
      <PopoverContent
        align="start"
        side="bottom"
        sideOffset={6}
        className="w-[200px] p-1"
        onOpenAutoFocus={(event) => {
          event.preventDefault();
          list.current?.focus();
        }}
      >
        <div
          ref={list}
          role="menu"
          aria-label={g.menu}
          aria-activedescendant={open ? `palette-${anchorId}-${active}` : undefined}
          tabIndex={-1}
          onKeyDown={onKeyDown}
          className="outline-none"
        >
          {PALETTE_TYPES.map((type, index) => {
            const Icon = NODE_ICONS[type];
            return (
              <button
                key={type}
                type="button"
                role="menuitem"
                id={`palette-${anchorId}-${index}`}
                tabIndex={-1}
                onMouseEnter={() => setActive(index)}
                onClick={() => choose(type)}
                className={cn(
                  'flex w-full items-center gap-2 rounded-sm px-2 py-1.5 text-left text-sm outline-none',
                  index === active
                    ? 'bg-[hsl(var(--accent))] text-[hsl(var(--accent-foreground))]'
                    : 'text-[hsl(var(--foreground))]',
                )}
              >
                <Icon className="h-4 w-4 shrink-0" aria-hidden />
                <span className="truncate">{t.graphEditor.nodeTypes[type]}</span>
              </button>
            );
          })}
        </div>
      </PopoverContent>
    </Popover>
  );
}
