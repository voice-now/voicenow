import type { ReactNode } from 'react';

type PageHeadProps = {
  title: string;
  sub?: string;
  as?: 'h1' | 'h2';
  /** Slot aksi di kanan (mis. tombol export, toggle) — opsional. */
  actions?: ReactNode;
  className?: string;
};

/**
 * Header sub-permukaan dashboard: h2 semiproposional + sub text-sm muted + slot aksi kanan.
 */
export function PageHead({ title, sub, as = 'h2', actions, className = '' }: PageHeadProps) {
  const Tag = as;
  return (
    <div className={`flex flex-wrap items-start justify-between gap-3 ${className}`}>
      <div className="min-w-0">
        <Tag className={as === 'h1' ? 'vn-page-title' : 'text-[15px] font-semibold tracking-tight'}>{title}</Tag>
        {sub ? <p className="mt-1 text-sm text-muted-foreground">{sub}</p> : null}
      </div>
      {actions ? <div className="flex shrink-0 items-center gap-2">{actions}</div> : null}
    </div>
  );
}
