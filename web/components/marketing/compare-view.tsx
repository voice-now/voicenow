'use client';

import Link from 'next/link';
import { useMarketingSignup } from '@/components/marketing/notify-me';
import { Button } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';
import { MarketingNavbar } from '@/components/marketing/navbar';
import { MarketingFooter } from '@/components/marketing/footer';
import { DemoStartButton } from '@/components/marketing/demo-start-button';
import { useT } from '@/lib/i18n/use-t';
import { AlertTriangle, PhoneCall } from 'lucide-react';
import { comparisonsIndex } from '@/lib/marketing/editorial-index';

export function CompareView() {
  const { t, locale } = useT();
  const signup = useMarketingSignup();
  const p = t.comparePage;
  const index = comparisonsIndex[locale];

  return (
    <div className="min-h-screen overflow-x-clip text-foreground">
      <MarketingNavbar />

      <header className="mx-auto max-w-4xl px-4 pb-12 pt-16 md:pt-20">
        <h1 className="min-w-0 max-w-[20ch] [overflow-wrap:break-word] font-display text-[34px] font-semibold leading-[1.02] tracking-[-0.03em] md:text-[52px]">
          {p.title}
        </h1>
        <p className="mt-5 max-w-[62ch] text-base leading-relaxed text-muted-foreground">{p.subtitle}</p>
      </header>

      <section className="mx-auto max-w-6xl px-4 py-8 md:py-12">
        <div className="overflow-x-auto rounded-2xl border border-border/60">
          <table className="w-full min-w-[820px] border-collapse text-sm">
            <thead>
              <tr className="border-b border-border/60 bg-secondary/50 text-left">
                <th scope="col" className="px-4 py-3 font-semibold">
                  <span className="sr-only">{t.pricingPage.featureLabel}</span>
                </th>
                <th scope="col" className="px-4 py-3 font-semibold text-primary">{p.colUs}</th>
                <th scope="col" className="px-4 py-3 font-semibold">{p.colManual}</th>
                <th scope="col" className="px-4 py-3 font-semibold">{p.colCallCenter}</th>
                <th scope="col" className="px-4 py-3 font-semibold">{p.colChatbot}</th>
              </tr>
            </thead>
            <tbody>
              {p.rows.map((r) => (
                <tr key={r.label} className="border-b border-border/40 last:border-0">
                  <th scope="row" className="px-4 py-3 text-left font-normal text-muted-foreground">{r.label}</th>
                  <td className="bg-primary/5 px-4 py-3 font-medium">{r.us}</td>
                  <td className="px-4 py-3">{r.manual}</td>
                  <td className="px-4 py-3">{r.callCenter}</td>
                  <td className="px-4 py-3">{r.chatbot}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      {/* The part that actually builds trust */}
      <section className="border-y border-border/60 bg-card/20">
        <div className="mx-auto max-w-4xl px-4 py-16 md:py-20">
          <div className="grid h-10 w-10 place-items-center rounded-full bg-amber-500/10 text-amber-600 ring-1 ring-amber-500/25">
            <AlertTriangle size={18} aria-hidden="true" />
          </div>
          <h2 className="mt-4 font-display text-2xl font-semibold tracking-tight md:text-3xl">{p.honestTitle}</h2>
          <p className="mt-2 text-sm text-muted-foreground">{p.honestDesc}</p>
          <ul className="mt-8 space-y-4">
            {p.honest.map((h) => (
              <li key={h} className="flex gap-3 border-l-2 border-amber-500/40 pl-4">
                <span className="max-w-[68ch] text-sm leading-relaxed">{h}</span>
              </li>
            ))}
          </ul>
        </div>
      </section>

      <section className="mx-auto max-w-4xl px-4 py-12 md:py-16">
        <h2 className="font-display text-2xl font-semibold tracking-tight md:text-3xl">{index.title}</h2>
        <div className="mt-6 grid gap-3 sm:grid-cols-2">
          {index.links.map((item) => (
            <Link
              key={item.slug}
              href={`/compare/${item.slug}`}
              className="rounded-2xl border border-border/60 p-5 transition-colors hover:border-primary/40 hover:bg-primary/[0.03]"
            >
              <h3 className="text-sm font-semibold text-primary">{item.label}</h3>
              <p className="mt-1.5 text-sm leading-relaxed text-muted-foreground">{item.desc}</p>
            </Link>
          ))}
        </div>
        <Link
          href="/guide/evaluasi-agen-suara-whatsapp"
          className="mt-3 block rounded-2xl border border-border/60 p-5 transition-colors hover:border-primary/40 hover:bg-primary/[0.03]"
        >
          <h3 className="text-sm font-semibold text-primary">{index.guideLabel}</h3>
          <p className="mt-1.5 text-sm leading-relaxed text-muted-foreground">{index.guideDesc}</p>
        </Link>
      </section>

      <section id="cta" className="mx-auto max-w-4xl px-4 py-16 md:py-20">
        <Card className="overflow-hidden border-primary/30 bg-primary/5">
          <CardContent className="p-8 text-center md:p-12">
            <h2 className="font-display text-2xl font-semibold tracking-tight md:text-3xl">{t.cta.title}</h2>
            {!signup.closed && <p className="mx-auto mt-3 max-w-[52ch] text-sm text-muted-foreground">{t.cta.desc}</p>}
            <div className="mt-7 flex flex-col justify-center gap-3 sm:flex-row">
              <Button asChild size="lg" className="h-11 rounded-lg px-7 font-semibold">
                <Link href={signup.href}>
                  <PhoneCall size={16} className="mr-2" aria-hidden="true" /> {signup.label}
                </Link>
              </Button>
              <DemoStartButton variant="outline" />
            </div>
          </CardContent>
        </Card>
      </section>

      <MarketingFooter />
    </div>
  );
}
