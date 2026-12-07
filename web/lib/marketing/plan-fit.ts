/** Plan recommendation for the pricing calculator. Prices come from the i18n
 *  dictionary — nothing about money is hardcoded here. */

export type Plan = { tier: string; price: number; quotaMinutes: number };
export type Topup = { minutes: number; price: number };
export type TopupPick = Topup & { count: number };

export type Fit = {
  plan: Plan;
  topups: TopupPick[];
  topupTotal: number;
  total: number;
};

/** Upper bound on the minutes the calculator will reason about. Keeps the
 *  table below small and stops a pasted-in number from freezing the tab. */
export const MAX_MINUTES = 20000;

/**
 * Cheapest set of top-up packs covering at least `short` minutes.
 *
 * Greedy largest-first is wrong here: with 100/400/1000 packs, covering 950
 * minutes greedily costs 2×400 + 2×100 = Rp1.3m, while a single 1000 pack is
 * Rp1m for more minutes. So this does an exact smallest-cost search instead —
 * overshooting by at most one pack is allowed, because buying more minutes for
 * less money is still the better answer.
 */
export function cheapestTopup(short: number, topups: Topup[]): TopupPick[] {
  const packs = topups.filter((t) => t.minutes > 0 && t.price >= 0);
  // An empty or non-numeric input field arrives here as NaN; treat it as zero
  // rather than letting it reach `new Array(NaN)`.
  if (!Number.isFinite(short) || short <= 0 || packs.length === 0) return [];

  const need = Math.min(Math.ceil(short), MAX_MINUTES);
  const cap = need + Math.max(...packs.map((p) => p.minutes));
  const cost = new Array<number>(cap + 1).fill(Infinity);
  const pick = new Array<number>(cap + 1).fill(-1);
  cost[0] = 0;

  for (let m = 1; m <= cap; m++) {
    for (let i = 0; i < packs.length; i++) {
      const prev = Math.max(0, m - packs[i].minutes);
      const c = cost[prev] + packs[i].price;
      if (c < cost[m]) {
        cost[m] = c;
        pick[m] = i;
      }
    }
  }

  let best = need;
  for (let m = need; m <= cap; m++) if (cost[m] < cost[best]) best = m;

  const counts = new Map<number, number>();
  let m = best;
  while (m > 0 && pick[m] >= 0) {
    const i = pick[m];
    counts.set(i, (counts.get(i) ?? 0) + 1);
    m = Math.max(0, m - packs[i].minutes);
  }

  return [...counts.entries()]
    .map(([i, count]) => ({ ...packs[i], count }))
    .sort((a, b) => b.minutes - a.minutes);
}

/** Cheapest plan (plus top-ups if needed) covering `minutes` per month. */
export function planFit(minutes: number, plans: Plan[], topups: Topup[]): Fit {
  const wanted = Number.isFinite(minutes) ? Math.min(Math.max(0, Math.round(minutes)), MAX_MINUTES) : 0;
  const byQuota = [...plans].sort((a, b) => a.quotaMinutes - b.quotaMinutes);
  const plan = byQuota.find((p) => p.quotaMinutes >= wanted) ?? byQuota[byQuota.length - 1];
  const picks = cheapestTopup(wanted - plan.quotaMinutes, topups);
  const topupTotal = picks.reduce((sum, p) => sum + p.price * p.count, 0);
  return { plan, topups: picks, topupTotal, total: plan.price + topupTotal };
}
