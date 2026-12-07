'use client';

import { useQuota, type Quota } from '@/lib/queries';
import { useT } from '@/lib/i18n/use-t';
import { useFmt } from '@/lib/i18n/use-fmt';
import { TRIAL_D24 } from '@/lib/d24';

export type PlanPhase = 'not_started' | 'trial' | 'paid' | 'ended' | 'no_plan';
export type PlanView = { phase: PlanPhase; title: string; line: string; pct: number | null };

const beforeConnection = new Set(['draft', 'provisioning', 'awaiting_qr']);

/** Only an explicit draft lifecycle can explain a trial before it starts. */
export function planPhase(
  q: Pick<Quota, 'plan_code' | 'tenant_status' | 'trial_ends_at'> | undefined,
  observedAt: number,
): PlanPhase | null {
  if (!q) return null;
  const { plan_code: code, tenant_status: status, trial_ends_at: trialEnd } = q;
  if (code && code !== 'trial') return 'paid';
  if (trialEnd && (status === 'expired' || (status === 'suspended' && code === null)
    || Date.parse(trialEnd) <= observedAt)) return 'ended';
  if (code === 'trial') return 'trial';
  if (code !== null || trialEnd === undefined || !status) return null;
  return trialEnd === null && beforeConnection.has(status) ? 'not_started' : 'no_plan';
}

export function trialOfferLine(template: string, formatNumber: (n: number) => string): string {
  return template.replace('{credits}', formatNumber(TRIAL_D24.credits))
    .replace('{days}', formatNumber(TRIAL_D24.days));
}

/**
 * Status paket untuk Tagihan. Saldo sidebar tetap dibaca dari ledger kredit.
 */
export function usePlanView(): PlanView | null {
  const { t } = useT();
  const fmt = useFmt();
  const { data: q, dataUpdatedAt } = useQuota();
  const phase = planPhase(q, dataUpdatedAt);
  if (!q || !phase || phase === 'no_plan') return null;
  const p = t.common.plan;
  const code = q.plan_code || '';
  const usedPct = (left: number, total: number) =>
    total > 0 ? Math.min(100, Math.max(0, Math.round(((total - left) / total) * 100))) : 0;

  if (phase === 'paid') {
    const name = t.pricing.tiers.find((x) => x.code === code)?.tier ?? code.charAt(0).toUpperCase() + code.slice(1);
    return {
      phase: 'paid',
      title: p.paidTitle.replace('{plan}', name),
      line: p.paidLeft.replace('{remaining}', fmt.num(q.remaining)).replace('{total}', fmt.num(q.allocated)),
      pct: usedPct(q.remaining, q.allocated),
    };
  }
  if (phase === 'ended') {
    return { phase: 'ended', title: p.endedTitle, line: p.endedLine, pct: null };
  }
  if (phase === 'trial') {
    return {
      phase: 'trial',
      title: p.trialTitle,
      line: p.trialLeft.replace('{minutes}', fmt.num(q.remaining)).replace('{date}', fmt.date(q.trial_ends_at)),
      pct: usedPct(q.remaining, q.allocated),
    };
  }
  return {
    phase: 'not_started',
    title: p.trialTitle,
    line: trialOfferLine(p.notStarted, fmt.num),
    pct: null,
  };
}
