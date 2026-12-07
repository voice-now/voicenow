'use client';

import { useState } from 'react';
import Link from 'next/link';
import { MarketingNavbar } from '@/components/marketing/navbar';
import { MarketingFooter } from '@/components/marketing/footer';
import { DemoStartButton } from '@/components/marketing/demo-start-button';
import { PricingPlans, fmtRp } from '@/components/marketing/pricing-promo';
import { useT } from '@/lib/i18n/use-t';
import { MAX_MINUTES, planFit } from '@/lib/marketing/plan-fit';

export function PricingView() {
  const { t } = useT();
  const copy = t.pricingPage;
  const [minutes, setMinutes] = useState(300);
  const tiers = t.pricing.tiers;
  const priced = tiers.flatMap(plan =>
    plan.price === null || plan.minutes === null ? [] : [{ tier: plan.tier, price: plan.price, quotaMinutes: plan.minutes }],
  );
  const fit = planFit(minutes, priced, t.pricing.topups);

  return (
    <div className="min-h-screen overflow-x-clip text-foreground">
      <MarketingNavbar />
      <main className="mx-auto max-w-6xl px-4 pb-20">
        <section id="intro" className="pb-4 pt-8 md:pt-12">
          <h1 className="font-display text-4xl font-semibold leading-[1.05] tracking-tight md:text-5xl">{copy.title}</h1>
        </section>
        <section id="paket" data-demo-dock-clear aria-label={copy.title} className="scroll-mt-20">
          <PricingPlans />
          <div className="mt-4">
            <DemoStartButton variant="outline" label={copy.demoLabel} />
          </div>
        </section>

        <section id="kalkulator-menit" aria-labelledby="pricing-estimate-heading" className="mt-10 scroll-mt-24 rounded-2xl border border-border bg-card p-4 sm:p-6">
          <h2 id="pricing-estimate-heading" className="font-display text-2xl font-semibold tracking-tight">{copy.calcTitle}</h2>
          <p className="mt-1 text-sm text-muted-foreground">{copy.calcDesc}</p>
          <div className="mt-4 grid gap-5 border-t border-border pt-4 sm:grid-cols-[minmax(10rem,1fr)_2fr] sm:items-start">
            <div>
              <label htmlFor="minutes" className="block text-sm font-medium">{copy.calcLabel}</label>
              <input id="minutes" type="number" min={0} max={MAX_MINUTES} step={10}
                value={Number.isFinite(minutes) ? minutes : ''} onChange={event => setMinutes(event.target.valueAsNumber)}
                className="mt-1 min-h-11 w-32 rounded-lg border border-border bg-background px-3 tabular-nums" />
            </div>
            <dl className="grid grid-cols-2 gap-3 text-sm sm:grid-cols-3" aria-live="polite">
              <div><dt className="text-muted-foreground">{copy.calcPlanLabel}</dt><dd className="mt-1 font-semibold">{fit.plan.tier}</dd></div>
              <div>
                <dt className="text-muted-foreground">{copy.calcTopupLabel}</dt>
                <dd className="mt-1">
                  {fit.topups.length === 0 ? copy.calcTopupNone : fit.topups.map(topup =>
                    <span key={topup.minutes} className="block">{topup.count} × {topup.minutes} {copy.calcUnit} · {fmtRp(topup.price * topup.count)}</span>,
                  )}
                </dd>
              </div>
              <div><dt className="text-muted-foreground">{copy.calcMonthlyLabel}</dt><dd className="mt-1 font-semibold">{fmtRp(fit.total)}</dd></div>
            </dl>
          </div>
        </section>

        <section id="faq" className="mt-10 scroll-mt-24">
          <h2 className="font-display text-2xl font-semibold tracking-tight">{copy.faqTitle}</h2>
          <dl className="mt-3 grid gap-x-10 sm:grid-cols-2">
            {copy.faq.map(({ q, a }) => (
              <div key={q} className="border-t border-border py-3">
                <dt className="font-semibold">{q}</dt>
                <dd className="mt-1 text-sm leading-relaxed text-muted-foreground">{a}</dd>
              </div>
            ))}
          </dl>
          <p className="mt-4 text-sm text-muted-foreground">
            <Link href="/terms" className="underline hover:text-foreground">{t.pricing.agreeNoteTerms}</Link>
            {' · '}
            <Link href="/refund" className="underline hover:text-foreground">{t.pricing.agreeNoteRefund}</Link>
            {' · '}
            <Link href="/privacy" className="underline hover:text-foreground">{t.pricing.display.privacy}</Link>
          </p>
        </section>
      </main>
      <MarketingFooter />
    </div>
  );
}
