'use client';

import { type FocusEvent, useEffect, useLayoutEffect, useRef, useState } from 'react';
import Link from 'next/link';
import { Button } from '@/components/ui/button';
import { ArrowRight, ArrowUpRight, CalendarCheck2, Check } from 'lucide-react';
import { cn } from '@/lib/utils';
import { usePrelaunch } from '@/components/prelaunch-state';
import { NotifyMe } from '@/components/marketing/notify-me';
import { creditsToMinutes, creditsToReplies, FOUNDING_D24, PLANS_D24, TRIAL_D24, type PlanCodeD24 } from '@/lib/d24';
import { getApiBase } from '@/lib/env';
import { useT } from '@/lib/i18n/use-t';
import type { Dictionary } from '@/lib/i18n/dictionaries/id';
import { SwipeDots } from './swipe-dots';

export type Cycle = 'monthly' | 'annual';
type PromoQuote = { plan_code: PlanCodeD24; billing_cycle: Cycle; amount_idr: number };
type Promo = {
  code: string;
  plan_codes: PlanCodeD24[] | null;
  billing_cycles: Cycle[] | null;
  discounted_payments: number;
  remaining: number | null;
  prices?: Partial<Record<PlanCodeD24, Record<Cycle, PromoQuote | null>>>;
};
type Tier = Dictionary['pricing']['tiers'][number];

export const fmtRp = (amount: number) => 'Rp ' + amount.toLocaleString('id-ID');
export const perMonthOfYear = (annual: number) => Math.round(annual / 12);

function usePromo() {
  const [promo, setPromo] = useState<Promo | null>(null);
  useEffect(() => {
    const abort = new AbortController();
    fetch(`${getApiBase()}/api/billing/promo`, { signal: abort.signal, cache: 'no-store' })
      .then(response => response.ok ? response.json() : null)
      .then(data => {
        if (!abort.signal.aborted) setPromo(data?.promo ?? null);
      })
      .catch(() => {});
    return () => abort.abort();
  }, []);
  return promo;
}

function launchPrice(promo: Promo | null, code: PlanCodeD24, cycle: Cycle) {
  if (
    promo?.code !== FOUNDING_D24.code || promo.discounted_payments !== 1 ||
    !PLANS_D24[code].founding || promo.remaining === 0 ||
    (promo.plan_codes && !promo.plan_codes.includes(code)) ||
    (promo.billing_cycles && !promo.billing_cycles.includes(cycle))
  ) return undefined;

  const quote = promo.prices?.[code]?.[cycle];
  if (!quote || quote.plan_code !== code || quote.billing_cycle !== cycle) return undefined;
  const amount = quote.amount_idr;
  return typeof amount === 'number' && Number.isSafeInteger(amount) && amount > 0 && amount < PLANS_D24[code][cycle]
    ? amount
    : undefined;
}

function scrollToPlan(track: HTMLElement, plan: Element) {
  const gutter = Number.parseFloat(getComputedStyle(track).scrollPaddingLeft) || 0;
  track.scrollLeft += plan.getBoundingClientRect().left - track.getBoundingClientRect().left - gutter;
}

function planAtScrollPosition(track: HTMLElement) {
  const [first, second] = track.children;
  if (!second || track.scrollLeft <= 1) return 0;
  if (track.scrollLeft >= track.scrollWidth - track.clientWidth - 1) return track.children.length - 1;

  const step = second.getBoundingClientRect().left - first.getBoundingClientRect().left;
  return Math.round(track.scrollLeft / step);
}

function revealFocusedPlan({ currentTarget: track, target }: FocusEvent<HTMLElement>) {
  const card = target.closest('article');
  if (!card || track.scrollWidth <= track.clientWidth || !target.matches(':focus-visible')) return;

  const visible = track.getBoundingClientRect();
  const plan = card.getBoundingClientRect();
  if (plan.left >= visible.left && plan.right <= visible.right) return;

  // A peek can expose a few pixels of a focusable link. Move the whole card into view.
  scrollToPlan(track, card);
}

function CycleToggle({ cycle, onChange }: { cycle: Cycle; onChange: (value: Cycle) => void }) {
  const { t } = useT();
  const copy = t.pricing.cycle;
  return (
    <div className="inline-flex rounded-lg border border-border bg-secondary p-1" role="group" aria-label={copy.label}>
      {(['monthly', 'annual'] as const).map(value => (
        <button
          key={value}
          type="button"
          aria-pressed={value === cycle}
          data-testid={`pricing-cycle-${value}`}
          onClick={() => onChange(value)}
          className={`min-h-11 rounded-md px-4 text-sm font-medium transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary ${value === cycle
            ? 'bg-card text-foreground shadow-sm border border-border'
            : 'text-muted-foreground hover:text-foreground'}`}
        >
          {copy[value]}
        </button>
      ))}
    </div>
  );
}

function PricingCard({ tier, cycle, firstCharge, closed }: {
  tier: Tier;
  cycle: Cycle;
  firstCharge?: number;
  closed: boolean;
}) {
  const { t, locale } = useT();
  const copy = t.pricing.display;
  const plan = tier.code === 'enterprise' ? null : PLANS_D24[tier.code];
  const featured = tier.code === 'pro';

  return (
    <article
      id={`tier-${tier.code}`}
      data-testid={`tier-${tier.code}`}
      className={cn(
        'row-span-4 grid min-w-0 grid-rows-subgrid gap-y-4 rounded-xl border border-border bg-card px-4 py-5 max-lg:snap-start sm:px-5',
        featured && 'border-primary bg-accent/40',
      )}
    >
      <h3 className="font-display text-xl font-semibold tracking-tight">{tier.tier}</h3>

      {plan ? (
        <dl className="space-y-2" data-testid={`tier-${tier.code}-price`}>
          <div>
            <dt className="text-sm font-medium text-muted-foreground">
              {firstCharge === undefined ? copy.periodPrice[cycle] : copy.first[cycle]}
            </dt>
            <dd className="mt-1 whitespace-nowrap font-display text-[clamp(1.375rem,2.5vw,1.75rem)] font-semibold leading-tight tracking-tight tabular-nums">
              {fmtRp(firstCharge ?? plan[cycle])}
            </dd>
          </div>
          {firstCharge !== undefined && (
            <div className="text-sm leading-snug">
              <dt className="text-muted-foreground">{copy.renewal[cycle]}</dt>
              <dd className="font-medium tabular-nums">{fmtRp(plan[cycle])}</dd>
            </div>
          )}
        </dl>
      ) : (
        <p className="font-display text-[clamp(1.375rem,2.5vw,1.75rem)] font-semibold leading-tight tracking-tight sm:pt-6" data-testid="tier-enterprise-price">
          {t.pricing.customPrice}
        </p>
      )}

      <div className="space-y-2 border-t border-border/80 pt-3 text-sm leading-snug">
        {plan && (
          <p data-testid={`tier-${tier.code}-usage`}>
            <span className="font-medium">{copy.minutes.replace('{minutes}', creditsToMinutes(plan.credits).toLocaleString(locale))}</span>{' '}
            <span className="text-muted-foreground">{copy.orReplies.replace('{replies}', creditsToReplies(plan.credits).toLocaleString(locale))}</span>
          </p>
        )}
        <ul className="space-y-1 text-muted-foreground">
          {copy.highlights[tier.code].map(feature => <li key={feature} className="flex gap-2">
            <Check size={15} aria-hidden="true" className="mt-0.5 shrink-0 text-primary" />
            <span>{feature}</span>
          </li>)}
        </ul>
      </div>

      <div className="self-end">
        {!plan ? (
          <Button asChild variant="outline" className="min-h-11 w-full rounded-lg">
            <a href={t.pricing.salesUrl} target="_blank" rel="noopener noreferrer">{tier.cta}<ArrowUpRight size={15} aria-hidden="true" /></a>
          </Button>
        ) : !closed && (
          <Button asChild variant={featured ? 'default' : 'outline'} className="min-h-11 w-full rounded-lg">
            <Link href={`/signup?plan=${tier.code}&cycle=${cycle}`}>{copy.choose.replace('{plan}', tier.tier)}</Link>
          </Button>
        )}
      </div>
    </article>
  );
}

export function PricingPlans() {
  const { t } = useT();
  const closed = usePrelaunch();
  const copy = t.pricing.display;
  const [cycle, setCycle] = useState<Cycle>('annual');
  const [activePlan, setActivePlan] = useState(1);
  const promo = usePromo();
  const trackRef = useRef<HTMLElement>(null);

  useLayoutEffect(() => {
    const track = trackRef.current;
    if (!track || !window.matchMedia('(width < 48rem)').matches) return;

    const linkedPlan = document.getElementById(window.location.hash.slice(1));
    const featured = track.querySelector('#tier-pro');
    if (featured && track.scrollLeft === 0 && !track.contains(linkedPlan)) scrollToPlan(track, featured);

    const frame = requestAnimationFrame(() => setActivePlan(planAtScrollPosition(track)));
    return () => cancelAnimationFrame(frame);
  }, []);

  function pickPlan(index: number) {
    const track = trackRef.current;
    const plan = track?.children.item(index);
    if (track && plan) scrollToPlan(track, plan);
  }

  const plans = t.pricing.tiers.map(tier => ({
    tier,
    firstCharge: tier.code === 'enterprise' ? undefined : launchPrice(promo, tier.code, cycle),
  }));
  const trial = (closed ? copy.trialAtLaunch : copy.trial)
    .replace('{days}', String(TRIAL_D24.days))
    .replace('{credits}', String(TRIAL_D24.credits));

  return (
    <div data-testid="pricing-plans">
      <div className="mb-4">
        <CycleToggle cycle={cycle} onChange={setCycle} />
      </div>
      <section id="perbandingan" ref={trackRef} aria-label={t.pricingPage.compareTitle} tabIndex={0} onFocus={revealFocusedPlan}
        onScroll={event => setActivePlan(planAtScrollPosition(event.currentTarget))}
        className="grid grid-flow-col grid-rows-[repeat(4,auto)] auto-cols-[85%] gap-4 scroll-mt-24
          focus-visible:-outline-offset-2 focus-visible:outline-2 focus-visible:outline-primary
          max-lg:-mx-4 max-lg:snap-x max-lg:snap-mandatory max-lg:overflow-x-auto max-lg:overscroll-x-contain
          max-lg:scroll-px-4 max-lg:px-4 max-lg:pb-1 max-lg:[scrollbar-width:none] max-lg:[&::-webkit-scrollbar]:hidden
          md:auto-cols-[42%] lg:grid-cols-4">
        {plans.map(({ tier, firstCharge }) => <PricingCard key={tier.code} tier={tier}
          cycle={cycle} firstCharge={firstCharge} closed={closed} />)}
      </section>
      <SwipeDots labels={t.pricing.tiers.map(tier => tier.tier)} active={activePlan} onPick={pickPlan} controls="perbandingan" />
      <div className="my-4 grid items-start gap-3 rounded-xl border border-border bg-accent/60 px-4 py-3 sm:grid-cols-[minmax(0,1fr)_auto] sm:items-center sm:gap-6 sm:px-5">
        <p data-testid="trial-terms" className="max-w-[72ch] text-sm leading-relaxed">{trial}</p>
        {closed ? <div className="max-w-sm"><NotifyMe /></div> : (
          <Button asChild className="min-h-11 w-fit rounded-lg px-5">
            <Link href="/signup?plan=trial">{t.hero.ctaTrial}</Link>
          </Button>
        )}
      </div>
      <section id="booking-addon" className="flex scroll-mt-24 flex-wrap items-center justify-between gap-3 rounded-xl border border-border bg-card px-4 py-4 sm:px-5">
        <div className="flex min-w-0 items-start gap-3">
          <span className="grid size-10 shrink-0 place-items-center rounded-lg bg-accent text-primary">
            <CalendarCheck2 size={20} aria-hidden="true" />
          </span>
          <div>
            <h3 className="font-display text-lg font-semibold leading-tight">{t.bookingAddon.title}</h3>
            <p className="mt-1 text-sm text-muted-foreground">{t.bookingAddon.stripBenefit}</p>
            <p className="text-xs text-muted-foreground">{t.bookingAddon.badge}</p>
          </div>
        </div>
        <Button asChild variant="outline" className="min-h-11 rounded-lg">
          <Link href="/booking">{t.bookingAddon.ctaDetail}<ArrowRight size={15} aria-hidden="true" /></Link>
        </Button>
      </section>
    </div>
  );
}
