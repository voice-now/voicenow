'use client';

import { Check, Headset, MessageCircle, PhoneOff, Search, ListChecks, ClipboardCheck } from 'lucide-react';
import { cn } from '@/lib/utils';

const ICONS = [MessageCircle, Search, ListChecks, ClipboardCheck, PhoneOff];

export type DiagramStep = {
  n: number;
  title: string;
  summary: string;
  skipped?: string;
  badge?: string;
};

export function AgentFlowDiagram({
  steps,
  active,
  branch,
  onSelect,
}: {
  steps: DiagramStep[];
  active: number;
  branch?: { conditions: string[]; taken: boolean };
  onSelect: (step: number) => void;
}) {
  return (
    <div>
      <div
        className="relative rounded-[var(--radius-card)] border border-[hsl(var(--border))] bg-[hsl(var(--secondary))]/45 px-4 py-4"
        data-testid="flow-diagram"
      >
        <ol className="relative space-y-3" aria-label="Tahapan contoh alur agen">
          {steps.map((step, index) => {
            const Icon = ICONS[index] ?? MessageCircle;
            const selected = step.n === active;
            const alternate = step.n === 3 ? branch : undefined;
            return (
              <li key={step.n} className="relative">
                <div className="flex items-start gap-3">
                  <div className="relative z-10 flex flex-col items-center">
                    <span
                      className={cn(
                        'grid size-6 place-items-center rounded-full border text-[11px] font-semibold tabular-nums',
                        selected
                          ? 'border-[hsl(var(--primary))] bg-[hsl(var(--primary))] text-[hsl(var(--primary-foreground))]'
                          : 'border-[hsl(var(--border))] bg-[hsl(var(--card))] text-[hsl(var(--muted-foreground))]',
                      )}
                      aria-hidden
                    >
                      {step.badge ? <Check size={12} /> : step.n}
                    </span>
                    {index < steps.length - 1 ? (
                      <span className={cn('absolute top-6 h-[calc(100%+12px)] w-px', step.skipped ? 'bg-border' : 'bg-[hsl(var(--primary))]/30')} aria-hidden />
                    ) : null}
                  </div>

                  <button
                    type="button"
                    data-testid={`flow-step-${step.n}`}
                    aria-pressed={selected}
                    onClick={() => onSelect(step.n)}
                    className={cn(
                      'min-w-0 flex-1 rounded-xl border bg-[hsl(var(--card))] px-4 py-3 text-left transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[hsl(var(--ring))]',
                      selected
                        ? 'border-[hsl(var(--primary))] bg-[hsl(var(--accent))]'
                        : 'border-[hsl(var(--border))] hover:border-[hsl(var(--primary))]/40',
                      step.skipped && 'opacity-60',
                    )}
                  >
                    <span className="flex items-start gap-3">
                      <Icon size={17} className="mt-0.5 shrink-0 text-[hsl(var(--primary))]" aria-hidden />
                      <span className="min-w-0">
                        <span className="block text-sm font-semibold text-[hsl(var(--foreground))]">{step.title}</span>
                        <span className="mt-1 block text-xs leading-relaxed text-[hsl(var(--muted-foreground))]">{step.summary}</span>
                        {step.badge ? <span className="mt-2 inline-flex rounded-full bg-[hsl(var(--accent))] px-2 py-0.5 text-[11px] font-medium text-[hsl(var(--accent-foreground))]">{step.badge}</span> : null}
                      </span>
                    </span>
                  </button>
                </div>

                {alternate ? (
                  <div className="ml-9 mt-2 rounded-xl border border-dashed border-[hsl(var(--warning))]/50 bg-[hsl(var(--warning-soft))] px-3 py-2 text-xs text-[hsl(var(--warning))]">
                    <div className="flex items-start gap-1.5 font-medium">
                      <Headset size={14} className="mt-0.5 shrink-0" aria-hidden />
                      <span>Jika {alternate.conditions.join(' atau ')}</span>
                    </div>
                    <p className="mt-1 pl-[22px]">Teruskan ke staf. Tim yang mengonfirmasi.</p>
                  </div>
                ) : null}
              </li>
            );
          })}
        </ol>
      </div>
      <div className="mt-3 flex flex-wrap gap-x-4 gap-y-1 text-[11px] text-[hsl(var(--muted-foreground))]">
        <span className="inline-flex items-center gap-1.5"><span className="h-px w-4 bg-[hsl(var(--primary))]/50" aria-hidden /> Jalur contoh</span>
        {branch ? <span className="inline-flex items-center gap-1.5"><span className="h-px w-4 border-t border-dashed border-[hsl(var(--warning))]" aria-hidden /> Cabang bersyarat</span> : null}
      </div>
    </div>
  );
}
