import Link from 'next/link';
import { ArrowLeft } from 'lucide-react';
import type { ReactNode } from 'react';
import { cn } from '@/lib/utils';

export type PageHeaderProps = {
  /** Omit when the workspace header already carries the page title. */
  title?: string;
  description?: ReactNode;
  actions?: ReactNode;
  back?: { href: string; label: string };
  compact?: boolean;
  className?: string;
  testId?: string;
};

/** Kepala sub-permukaan Studio & Pengetahuan: H2 ringkas, deskripsi pendek, aksi di kanan. */
export function PageHeader({ title, description, actions, back, compact = true, className, testId }: PageHeaderProps) {
  return (
    <header className={cn('flex flex-col', compact ? 'gap-2' : 'gap-4', className)} data-testid={testId}>
      {back ? (
        <Link href={back.href} className="inline-flex w-fit items-center gap-2 rounded-sm text-sm font-medium text-muted-foreground hover:text-foreground">
          <ArrowLeft size={16} aria-hidden /> {back.label}
        </Link>
      ) : null}
      <div className={cn('flex flex-wrap justify-between', compact ? 'items-center gap-x-4 gap-y-2' : 'items-start gap-4')}>
        <div className={cn('flex min-w-0 flex-col', compact ? 'gap-1' : 'gap-2')}>
          {title ? <h2 className="text-[15px] font-semibold tracking-tight text-foreground">{title}</h2> : null}
          {description ? <p className="max-w-prose text-sm text-muted-foreground">{description}</p> : null}
        </div>
        {actions ? <div className="flex max-w-full shrink-0 flex-wrap items-center gap-2">{actions}</div> : null}
      </div>
    </header>
  );
}
