import * as React from 'react';
import { cn } from '@/lib/utils';

export type StatusBadgeVariant = 'green' | 'gray' | 'amber' | 'red' | 'blue';

const VARIANT_CLASSES: Record<StatusBadgeVariant, string> = {
  green: 'bg-success-soft text-brand-strong',
  gray: 'bg-secondary text-muted-foreground',
  amber: 'bg-warning-soft text-warning',
  red: 'bg-destructive/10 text-destructive',
  blue: 'bg-info-soft text-info',
};

export type StatusBadgeProps = {
  variant?: StatusBadgeVariant;
  children: React.ReactNode;
  /** Sembunyikan titik indikator (label teks tetap wajib — status tidak pernah warna saja). */
  noDot?: boolean;
  className?: string;
} & Omit<React.HTMLAttributes<HTMLSpanElement>, 'children' | 'className'>;

/** Badge status docs/16 §5 — selalu warna + titik + label. */
export function StatusBadge({ variant = 'gray', children, noDot, className, ...rest }: StatusBadgeProps) {
  return (
    <span
      {...rest}
      className={cn(
        'inline-flex items-center gap-1.5 whitespace-nowrap rounded-full px-2.5 py-0.5 text-xs font-semibold leading-[18px]',
        VARIANT_CLASSES[variant],
        className
      )}
    >
      {noDot ? null : <span aria-hidden className="size-1.5 rounded-full bg-current" />}
      {children}
    </span>
  );
}
