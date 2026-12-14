'use client';

import Link from 'next/link';
import { AuthBrand } from '@/components/auth/auth-brand';
import { StartWaves } from '@/components/start/start-waves';
import { useT } from '@/lib/i18n/use-t';
import { cn } from '@/lib/utils';

type StartStep = 1 | 2 | 3 | 4;

/** One route per step; backward steps become links, never forward ones. */
const STEP_HREF: Record<StartStep, string> = {
  1: '/start',
  2: '/start/template',
  3: '/start/model',
  4: '/start/whatsapp',
};

/**
 * The full-viewport stage shared by every `/start/*` step.
 *
 * A 56px top bar carries the brand and, on a real step, a compact four-step
 * strip. The step itself is one white sheet on the Crisp Light Zinc canvas,
 * with a low wave strip behind it; content sits at `z-10` so the decoration
 * never covers it. The old split aside is gone — `/login` and `/signup` keep
 * their own panel.
 *
 * `wide` and `illustrateStart` stay in the signature for existing callers.
 * New callers can pick `size`: `wide` is 1024px, `full` is 1152px, and the
 * default is 896px. Step illustrations now live in the page content so the
 * sheet stays a single surface.
 */
export function StartShell({
  stepLabel,
  title,
  lead,
  children,
  footer,
  wide = false,
  size,
  activeStep,
}: {
  /** Position in the flow. Optional: a redirect-only screen has no step. */
  stepLabel?: string;
  title: string;
  lead?: string;
  children: React.ReactNode;
  footer?: React.ReactNode;
  wide?: boolean;
  /** Kept for compatibility; pages render their own illustration. */
  illustrateStart?: boolean;
  size?: 'default' | 'wide' | 'full';
  activeStep?: StartStep;
}) {
  const { t } = useT();
  const copy = t.onboarding.start;
  const stepNames: Record<StartStep, string> = {
    1: copy.step1,
    2: copy.stepTemplate,
    3: copy.stepModel,
    4: t.common.nav.items.whatsapp,
  };
  const labelStep = ([1, 2, 3] as const).find((step) => stepLabel?.trim() === stepNames[step]);
  const currentStep: StartStep | null = activeStep ?? labelStep ?? null;
  const sheetWidth = size === 'wide' ? 'max-w-5xl'
    : size === 'full' ? 'max-w-6xl'
      : size === 'default' ? 'max-w-4xl'
        : wide ? 'max-w-6xl'
          : 'max-w-4xl';

  return (
    <div
      data-step-label={stepLabel ?? ''}
      className="relative flex min-h-dvh flex-col overflow-x-clip bg-[hsl(var(--background))]"
    >
      <StartWaves className="vn-start-waves pointer-events-none absolute inset-x-0 bottom-0 z-0 h-40 opacity-20" />

      <header className="relative z-10 h-14 border-b border-border bg-card">
        <div className="mx-auto flex h-full w-full max-w-6xl items-center justify-between gap-4 px-4 sm:px-6">
          <AuthBrand />
          {currentStep ? (
            <ol data-testid="start-progress" className="flex shrink-0 flex-nowrap items-center gap-1.5">
              {([1, 2, 3, 4] as const).map((step) => {
                const active = step === currentStep;
                const done = step < currentStep;
                const chip = cn(
                  'inline-flex h-8 min-w-8 items-center justify-center rounded-[var(--radius-control)] border px-2 text-xs tabular-nums focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2',
                  active && 'border-primary bg-accent font-medium text-primary',
                  done && 'border-border bg-card text-foreground hover:bg-secondary',
                  !active && !done && 'border-transparent text-muted-foreground',
                );
                return (
                  <li key={step} className="flex">
                    {done ? (
                      <Link href={STEP_HREF[step]} aria-label={stepNames[step]} className={chip}>
                        <span className="tabular-nums">{step}</span>
                        <span className="sr-only">{stepNames[step]}</span>
                      </Link>
                    ) : (
                      <span aria-current={active ? 'step' : undefined} className={chip}>
                        <span className="tabular-nums">{step}</span>
                        <span className="sr-only">{stepNames[step]}</span>
                      </span>
                    )}
                  </li>
                );
              })}
            </ol>
          ) : null}
        </div>
      </header>

      <main className="relative z-10 flex flex-1 flex-col justify-start px-4 py-6 sm:justify-center sm:px-8 sm:py-10">
        <div className={cn(
          'mx-auto w-full rounded-[var(--radius-card)] border border-border bg-card p-5 sm:p-8',
          sheetWidth,
        )}>
          <header className="min-w-0 space-y-2">
            {stepLabel ? (
              <p className="text-xs font-medium text-muted-foreground">{stepLabel}</p>
            ) : null}
            <h1 className="text-2xl font-semibold tracking-[-0.02em] text-foreground sm:text-[28px]">{title}</h1>
            {lead ? <p className="max-w-prose text-sm leading-relaxed text-muted-foreground">{lead}</p> : null}
          </header>

          <div className="mt-6">{children}</div>

          {footer ? (
            <div className="mt-6 flex flex-wrap items-center justify-between gap-3 border-t border-border pt-5">
              {footer}
            </div>
          ) : null}
        </div>
      </main>
    </div>
  );
}
