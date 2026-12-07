import type { ReactNode } from 'react';
import { cn } from '@/lib/utils';

/**
 * Kerangka workspace prototype 280 | fleksibel | 320.
 * Bukan Card generik: tiap pane punya scroll sendiri dan tidak membuat
 * halaman ikut memanjang di desktop. Di bawah xl pane menumpuk dan halaman
 * kembali boleh scroll.
 */
export function Workspace({ children, className }: { children: ReactNode; className?: string }) {
  return (
    <div className={cn('grid min-h-0 gap-4 xl:grid-cols-[280px_minmax(0,1fr)_320px]', className)}>
      {children}
    </div>
  );
}

export function Pane({
  children,
  label,
  className,
  testId,
}: {
  children: ReactNode;
  label: string;
  className?: string;
  testId?: string;
}) {
  return (
    <section
      aria-label={label}
      data-testid={testId}
      className={cn('flex min-h-0 flex-col overflow-hidden rounded-[var(--radius-card)] border border-[hsl(var(--border))] bg-[hsl(var(--card))]', className)}
    >
      {children}
    </section>
  );
}

export function PaneHeader({
  title,
  meta,
  actions,
}: {
  title: ReactNode;
  meta?: ReactNode;
  actions?: ReactNode;
}) {
  return (
    <header className="flex min-h-12 shrink-0 items-center gap-2 border-b border-[hsl(var(--border))] px-4 py-2">
      <div className="min-w-0 flex-1">
        <h2 className="truncate text-sm font-semibold text-[hsl(var(--foreground))]">{title}</h2>
        {meta ? <p className="truncate text-xs text-[hsl(var(--muted-foreground))]">{meta}</p> : null}
      </div>
      {actions ? <div className="ml-auto flex shrink-0 items-center gap-1">{actions}</div> : null}
    </header>
  );
}

export function PaneBody({ children, className }: { children: ReactNode; className?: string }) {
  return <div className={cn('min-h-0 flex-1 overflow-y-auto', className)}>{children}</div>;
}
