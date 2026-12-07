'use client';

import * as React from 'react';
import {
  ArrowRight,
  Bot,
  CalendarCheck,
  Flag,
  HelpCircle,
  Phone,
  UserRound,
} from 'lucide-react';
import { cn } from '@/lib/utils';
import { useT } from '@/lib/i18n/use-t';

export type WfNodeTone = 'green' | 'blue' | 'purple' | 'amber';

const TONE_CLASSES: Record<WfNodeTone, string> = {
  green: 'bg-success-soft border-brand/30',
  blue: 'bg-blue-50 border-blue-200',
  purple: 'bg-purple-50 border-purple-200',
  amber: 'bg-amber-50 border-amber-200',
};

const TONE_ICON: Record<WfNodeTone, string> = {
  green: 'bg-success-soft text-brand-strong',
  blue: 'bg-blue-100 text-blue-700',
  purple: 'bg-purple-100 text-purple-700',
  amber: 'bg-amber-100 text-amber-700',
};

export type WfNodeProps = {
  icon?: React.ComponentType<{ className?: string }>;
  name: string;
  sub?: string;
  tone?: WfNodeTone;
  /** redup bila intent dimatikan di workflow config */
  disabled?: boolean;
};

export function WfNode({ icon: Icon, name, sub, tone = 'green', disabled }: WfNodeProps) {
  return (
    <div
      className={cn(
        'flex min-h-[52px] shrink-0 items-center gap-2 rounded-xl border px-3 py-2.5 shadow-sm',
        TONE_CLASSES[tone],
        disabled && 'opacity-45'
      )}
    >
      {Icon ? (
        <span aria-hidden className={cn('flex size-[34px] shrink-0 items-center justify-center rounded-[10px]', TONE_ICON[tone])}>
          <Icon className="size-4" />
        </span>
      ) : null}
      <div className="min-w-0">
        <p className="whitespace-nowrap text-[13px] font-semibold leading-4">{name}</p>
        {sub ? <p className="whitespace-nowrap text-[11px] leading-3.5 text-muted-foreground">{sub}</p> : null}
      </div>
    </div>
  );
}

export type WfBranch = {
  key: string;
  icon: React.ComponentType<{ className?: string }>;
  name: string;
  sub?: string;
  tone?: WfNodeTone;
  disabled?: boolean;
};

export type WfFlowProps = {
  greetingLabel?: string;
  classifyLabel?: string;
  branches: WfBranch[];
  closingLabel?: string;
  className?: string;
};

/** Alur panggilan docs/16 §5 — Salam → Klasifikasi → cabang intent → Penutup (read-only). */
export function WfFlow({ greetingLabel, classifyLabel, branches, closingLabel, className }: WfFlowProps) {
  const { t } = useT();
  return (
    <div className={cn('flex items-center gap-1.5 overflow-x-auto py-2', className)}>
      <WfNode icon={Phone} name={greetingLabel ?? t.dashboard.vn.flowGreeting} tone="green" />
      <ArrowRight aria-hidden className="size-4 shrink-0 text-muted-foreground" />
      <WfNode icon={Bot} name={classifyLabel ?? t.dashboard.vn.flowClassify} tone="blue" />
      <ArrowRight aria-hidden className="size-4 shrink-0 text-muted-foreground" />
      <div className="flex shrink-0 flex-col gap-2">
        {branches.map((b) => (
          <WfNode key={b.key} icon={b.icon} name={b.name} sub={b.sub} tone={b.tone} disabled={b.disabled} />
        ))}
      </div>
      <ArrowRight aria-hidden className="size-4 shrink-0 text-muted-foreground" />
      <WfNode icon={Flag} name={closingLabel ?? t.dashboard.vn.flowClosing} tone="purple" />
    </div>
  );
}

export const WF_BRANCH_ICONS = { HelpCircle, CalendarCheck, UserRound };
