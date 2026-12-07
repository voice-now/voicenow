import * as React from 'react';
import { Check, AlertTriangle } from 'lucide-react';
import { cn } from '@/lib/utils';

export type CheckListItem = {
  /** key React yang stabil; jatuh ke index bila tidak ada — label sudah diterjemahkan, jangan dipakai sebagai key */
  id?: string;
  label: string;
  state?: 'done' | 'todo' | 'warn';
};

export type CheckListProps = {
  items: CheckListItem[];
  className?: string;
};

/** Checklist siap-terbit docs/16 §5 — tick bulat 18px, done/todo/warn (warna + ikon). */
export function CheckList({ items, className }: CheckListProps) {
  return (
    <ul className={cn('flex flex-col gap-2.5', className)}>
      {items.map((item, i) => {
        const state = item.state ?? 'todo';
        return (
          <li key={item.id ?? i} className="flex items-start gap-2.5 text-[13px] leading-[18px]">
            <span
              aria-hidden
              className={cn(
                'mt-px flex size-[18px] shrink-0 items-center justify-center rounded-full',
                state === 'done' && 'bg-brand text-white',
                state === 'warn' && 'bg-warning-solid text-white',
                state === 'todo' && 'border-2 border-border bg-card text-transparent'
              )}
            >
              {state === 'done' ? (
                <Check className="size-3" strokeWidth={3} />
              ) : state === 'warn' ? (
                <AlertTriangle className="size-3" strokeWidth={2.5} />
              ) : null}
            </span>
            <span className={state === 'todo' ? 'text-muted-foreground' : 'text-foreground'}>{item.label}</span>
          </li>
        );
      })}
    </ul>
  );
}
