import * as React from 'react';
import { cn } from '@/lib/utils';

export type SectionHeadProps = {
  icon: React.ComponentType<{ className?: string }>;
  title: string;
  sub?: string;
  actions?: React.ReactNode;
  className?: string;
};

/** Kepala section docs/16 — ikon 36px hijau-soft, judul 16px, sub 12px, aksi di kanan. */
export function SectionHead({ icon: Icon, title, sub, actions, className }: SectionHeadProps) {
  return (
    <div className={cn('flex flex-wrap items-start gap-3', className)}>
      <span aria-hidden className="flex size-9 shrink-0 items-center justify-center rounded-[10px] bg-accent text-primary">
        <Icon className="size-[18px]" />
      </span>
      <div className="min-w-0">
        <h2 className="text-base font-semibold leading-[22px]">{title}</h2>
        {sub ? <p className="mt-0.5 text-xs leading-4 text-muted-foreground">{sub}</p> : null}
      </div>
      {actions ? <div className="ml-auto flex items-center gap-2">{actions}</div> : null}
    </div>
  );
}
