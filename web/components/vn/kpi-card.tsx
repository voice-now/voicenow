import * as React from 'react';
import { ArrowDownRight, ArrowUpRight } from 'lucide-react';
import { Card } from '@/components/ui/card';
import { Sparkline } from '@/components/Sparkline';
import { cn } from '@/lib/utils';

export type KpiCardProps = {
  icon: React.ComponentType<{ className?: string }>;
  value: React.ReactNode;
  label: string;
  sub?: string;
  delta?: string;
  dir?: 'up' | 'down';
  spark?: number[];
  className?: string;
};

/** Kartu KPI docs/16 §5 — ikon, nilai besar, label, delta berarah + sparkline opsional. */
export function KpiCard({ icon: Icon, value, label, sub, delta, dir, spark, className }: KpiCardProps) {
  const showFoot = Boolean(delta) || (spark !== undefined && spark.length > 1);
  return (
    <Card className={cn('p-5 shadow-none', className)}>
      <div className="flex gap-3.5">
        <div className="flex size-11 shrink-0 items-center justify-center rounded-xl bg-accent text-primary">
          <Icon className="size-5" aria-hidden />
        </div>
        <div className="min-w-0 flex-1">
          <p className="text-[26px] font-extrabold leading-8 tracking-tight tabular-nums">{value}</p>
          <p className="mt-0.5 text-xs text-muted-foreground">{label}</p>
          {sub ? <p className="text-[11px] leading-4 text-muted-foreground/80">{sub}</p> : null}
        </div>
      </div>
      {showFoot ? (
        <div className="mt-3 flex items-end justify-between gap-2">
          {delta ? (
            <span
              className={cn(
                'inline-flex items-center gap-1 text-xs font-semibold tabular-nums',
                dir === 'down' ? 'text-destructive' : 'text-brand'
              )}
            >
              {dir === 'down' ? <ArrowDownRight className="size-3.5" aria-hidden /> : <ArrowUpRight className="size-3.5" aria-hidden />}
              {delta}
            </span>
          ) : <span />}
          {spark && spark.length > 1 ? (
            <span className="ml-auto text-brand" aria-hidden>
              <Sparkline values={spark} width={64} height={32} color="currentColor" />
            </span>
          ) : null}
        </div>
      ) : null}
    </Card>
  );
}
