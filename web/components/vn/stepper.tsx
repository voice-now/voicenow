'use client';

import * as React from 'react';
import { Check } from 'lucide-react';
import { cn } from '@/lib/utils';
import { useT } from '@/lib/i18n/use-t';

export type StepperStep = {
  label: string;
  state?: 'done' | 'current' | 'todo';
};

export type StepperProps = {
  steps: StepperStep[];
  /** steps bisa diklik (mis. navigasi wizard) */
  onStepClick?: (index: number) => void;
  className?: string;
};

/** Stepper onboarding docs/16 §5 — lingkaran 32px + garis penghubung, done/current/todo. */
export function Stepper({ steps, onStepClick, className }: StepperProps) {
  const { t } = useT();
  const clickable = typeof onStepClick === 'function';
  return (
    <ol className={cn('flex flex-wrap items-start gap-y-3 sm:flex-nowrap', className)}>
      {steps.map((step, i) => {
        const state = step.state ?? 'todo';
        const isDone = state === 'done';
        const isCurrent = state === 'current';
        return (
          <li key={i} className="flex min-w-16 flex-1 flex-col items-center gap-2 sm:min-w-[72px]">
            <div className="flex w-full items-center">
              <span
                aria-hidden
                className={cn(
                  'hidden h-0.5 flex-1 sm:block',
                  i === 0 ? 'bg-transparent' : isDone || steps[i - 1]?.state === 'done' ? 'bg-primary' : 'bg-border'
                )}
              />
              <button
                type="button"
                disabled={!clickable || (!isDone && !isCurrent)}
                onClick={clickable ? () => onStepClick?.(i) : undefined}
                aria-current={isCurrent ? 'step' : undefined}
                aria-label={(isDone ? t.dashboard.vn.stepAriaDone : isCurrent ? t.dashboard.vn.stepAriaCurrent : t.dashboard.vn.stepAria)
                  .replace('{n}', String(i + 1))
                  .replace('{label}', step.label)}
                className={cn(
                  'flex size-8 shrink-0 items-center justify-center rounded-full border-2 text-[13px] font-semibold transition-colors',
                  isDone && 'border-primary bg-primary text-primary-foreground',
                  isCurrent && 'border-primary bg-card text-primary shadow-[0_0_0_4px] shadow-primary/15',
                  !isDone && !isCurrent && 'border-border bg-card text-muted-foreground',
                  clickable && isDone && 'cursor-pointer hover:bg-primary/90'
                )}
              >
                {isDone ? <Check className="size-4" strokeWidth={3} aria-hidden /> : i + 1}
              </button>
              <span aria-hidden className={cn('hidden h-0.5 flex-1 sm:block', i === steps.length - 1 ? 'bg-transparent' : isDone ? 'bg-primary' : 'bg-border')} />
            </div>
            <span
              className={cn(
                'max-w-24 text-center text-xs leading-4',
                isDone || isCurrent ? 'font-semibold text-foreground' : 'text-muted-foreground'
              )}
            >
              {step.label}
            </span>
          </li>
        );
      })}
    </ol>
  );
}
