'use client';

import { useId, useState, type ReactNode } from 'react';
import { Check, CircleAlert, Copy } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { useT } from '@/lib/i18n/use-t';
import type { WizardProblem } from '@/lib/onboarding';

/**
 * Shared pieces of the wizard: the stepper, the problem panel, a labelled
 * field, the step frame and the copy blocks.
 *
 * Everything visual comes from the existing tokens and panel classes. The
 * stepper shows words for done, current and blocked rather than a decorative
 * bar, so nobody reads progress that is not there.
 */

export function Stepper({
  steps,
  current,
  blocked,
}: {
  steps: string[];
  current: number;
  blocked?: Record<number, string>;
}) {
  const { t } = useT();
  const w = t.onboarding.wizard;
  return (
    <ol className="grid grid-cols-2 gap-1 sm:grid-cols-4 lg:grid-cols-7" aria-label={w.title}>
      {steps.map((label, index) => {
        const done = index < current;
        const isCurrent = index === current;
        const reason = blocked?.[index];
        return (
          <li
            key={label}
            aria-current={isCurrent ? 'step' : undefined}
            className={
              'flex min-h-11 items-center gap-2 rounded-md px-2 py-1 text-sm ' +
              (isCurrent ? 'bg-[hsl(var(--accent))] text-foreground' : 'text-muted-foreground')
            }
          >
            <span aria-hidden className="w-4 shrink-0 tabular-nums">
              {done ? <Check className="size-4 text-[hsl(var(--primary))]" /> : index + 1}
            </span>
            <span className={isCurrent ? 'font-medium' : undefined}>{label}</span>
            <span className={"ml-auto text-xs " + (isCurrent ? "" : "hidden sm:inline")}>
              {reason ? `${w.stateBlocked}: ${reason}` : done ? w.stateDone : isCurrent ? w.stateCurrent : ''}
            </span>
          </li>
        );
      })}
    </ol>
  );
}

export function InlineProblem({ problem }: { problem: WizardProblem | null }) {
  if (!problem) return null;
  return (
    <div
      role="alert"
      className="rounded-lg border border-[hsl(var(--destructive)/0.4)] bg-[hsl(var(--destructive)/0.05)] px-3 py-2 text-sm"
    >
      <p className="flex items-start gap-2">
        <CircleAlert className="mt-0.5 size-4 shrink-0 text-[hsl(var(--destructive))]" aria-hidden />
        <span>{problem.message}</span>
      </p>
      {problem.nextStep ? <p className="mt-1 pl-6 text-muted-foreground">{problem.nextStep}</p> : null}
    </div>
  );
}

export function Field({
  id,
  label,
  labelAction,
  hint,
  error,
  value,
  onChange,
  type = 'text',
  inputMode,
  autoComplete,
  placeholder,
}: {
  id: string;
  label: string;
  labelAction?: ReactNode;
  hint?: string;
  error?: string;
  value: string;
  onChange: (value: string) => void;
  type?: 'text' | 'password';
  inputMode?: 'numeric' | 'text';
  autoComplete?: string;
  placeholder?: string;
}) {
  const hintId = hint ? `${id}-hint` : undefined;
  const errorId = error ? `${id}-error` : undefined;
  const describedBy = [hintId, errorId].filter(Boolean).join(' ') || undefined;
  return (
    <div className="space-y-2">
      {labelAction ? (
        <div className="flex flex-wrap items-center justify-between gap-2">
          <Label htmlFor={id}>{label}</Label>
          {labelAction}
        </div>
      ) : (
        <Label htmlFor={id}>{label}</Label>
      )}
      <Input
        id={id}
        className="h-10 font-mono text-[13px]"
        type={type}
        value={value}
        onChange={(event) => onChange(event.target.value)}
        aria-invalid={error ? true : undefined}
        aria-describedby={describedBy}
        inputMode={inputMode}
        autoComplete={autoComplete}
        placeholder={placeholder}
        spellCheck={false}
      />
      {hint ? (
        <p id={hintId} className="text-xs text-muted-foreground">
          {hint}
        </p>
      ) : null}
      {error ? (
        <p id={errorId} className="text-xs text-[hsl(var(--destructive))]">
          {error}
        </p>
      ) : null}
    </div>
  );
}

export function StepFrame({
  step,
  total,
  title,
  lead,
  children,
  footer,
  illustration,
}: {
  step: number;
  total: number;
  title: string;
  lead?: string;
  children: ReactNode;
  footer?: ReactNode;
  illustration?: ReactNode;
}) {
  const { t } = useT();
  const w = t.onboarding.wizard;
  const stepLabel = w.stepOf.replace('{n}', String(step)).replace('{total}', String(total));
  return (
    <section className="panel panel-pad">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="text-xs font-medium text-muted-foreground tabular-nums">{stepLabel}</p>
          <h2 className="panel-title mt-1 text-lg font-semibold tracking-[-0.015em] text-foreground text-balance">{title}</h2>
          {lead ? <p className="mt-2 max-w-prose text-sm leading-relaxed text-muted-foreground">{lead}</p> : null}
        </div>
        {illustration ? <div className="shrink-0">{illustration}</div> : null}
      </div>
      <div className="mt-5">{children}</div>
      {footer ? <div className="mt-6 flex flex-wrap items-center gap-3">{footer}</div> : null}
    </section>
  );
}

function useCopy() {
  const [copied, setCopied] = useState(false);
  async function copy(value: string) {
    try {
      await navigator.clipboard.writeText(value);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 2000);
    } catch {
      setCopied(false);
    }
  }
  return { copied, copy };
}

export function CopyValue({ label, value }: { label: string; value: string }) {
  const { t } = useT();
  const w = t.onboarding.wizard.webhook;
  const { copied, copy } = useCopy();
  return (
    <div className="space-y-1.5">
      <p className="text-xs text-muted-foreground">{label}</p>
      <div className="flex flex-wrap items-center gap-2">
        <code className="min-w-0 break-all rounded-md border border-border bg-muted/40 px-2.5 py-1.5 font-mono text-xs">
          {value}
        </code>
        <Button
          type="button"
          variant="outline"
          size="sm"
          className="h-9 px-3 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 active:opacity-80 disabled:opacity-50"
          onClick={() => void copy(value)}
        >
          <Copy aria-hidden />
          {copied ? w.copied : w.copy}
        </Button>
      </div>
    </div>
  );
}

export function CommandBlock({ command }: { command: string }) {
  const { t } = useT();
  const w = t.onboarding.wizard.webhook;
  const { copied, copy } = useCopy();
  return (
    <div className="flex flex-wrap items-center gap-2">
      <pre className="min-w-0 flex-1 whitespace-pre-wrap break-words rounded-md border border-border bg-muted/40 px-3 py-2 font-mono text-xs">
        <code>{command}</code>
      </pre>
      <Button
        type="button"
        variant="outline"
        size="sm"
        className="h-9 shrink-0 px-3 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 active:opacity-80 disabled:opacity-50"
        onClick={() => void copy(command)}
      >
        <Copy aria-hidden />
        {copied ? w.copied : w.copy}
      </Button>
    </div>
  );
}

export function useFieldId(prefix: string): string {
  const reactId = useId();
  return `${prefix}-${reactId.replace(/:/g, '')}`;
}
