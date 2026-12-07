'use client';

import Link from 'next/link';
import { Card, CardContent } from '@/components/ui/card';
import { MarketingNavbar } from '@/components/marketing/navbar';
import { MarketingFooter } from '@/components/marketing/footer';
import { DemoStartButton } from '@/components/marketing/demo-start-button';
import { selectConversation, useConversationCatalog } from '@/lib/marketing/conversations';
import { SampleStatus } from '@/components/marketing/agent-showcase';
import { useT } from '@/lib/i18n/use-t';
import { ArrowRight, Briefcase, Building2, Play, Store, Stethoscope, Truck, UtensilsCrossed } from 'lucide-react';

const ICONS: Record<string, typeof Store> = {
  hospitality: Building2,
  restoran: UtensilsCrossed,
  klinik: Stethoscope,
  retail: Store,
  properti: Briefcase,
  logistik: Truck,
};

// Reveal entrance = CSS murni (.vn-reveal, lihat globals.css) — alasan lengkap di
// app/(marketing)/page.tsx: SSR opacity:0 framer membuat konten blank saat JS off/gagal.

export function UseCaseIndex() {
  const { t, locale } = useT();

  const catalog = useConversationCatalog();
  const samples = t.industries.items.map(industry => selectConversation(catalog.rows, industry.slug, locale));

  return (
    <div className="min-h-screen overflow-x-clip text-foreground">
      <MarketingNavbar />

      <header className="mx-auto max-w-6xl px-4 pb-12 pt-16 md:pt-20">
        <h1 className="max-w-[20ch] min-w-0 [overflow-wrap:break-word] font-display text-[34px] font-semibold leading-[1.02] tracking-[-0.03em] md:text-[52px]">
          {t.useCase.indexTitle}
        </h1>
        <p className="mt-5 max-w-[60ch] text-base leading-relaxed text-muted-foreground">{t.useCase.indexSubtitle}</p>
        {/* LANDING-V3-T3: demo di halaman ini (konteks use-case: agen menanyakan bisnis lalu main peran). */}
        <div className="mt-8">
          <DemoStartButton />
        </div>
      </header>

      <section className="mx-auto max-w-6xl px-4 pb-16">
        {!samples.some(Boolean) && <div className="mb-3"><SampleStatus status={catalog.status} retry={catalog.retry} /></div>}
        <div className="grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
          {t.industries.items.map((ind, index) => {
            const Icon = ICONS[ind.slug] ?? Store;
            const page = t.useCase.pages[ind.slug as keyof typeof t.useCase.pages];
            return (
              <div key={ind.slug} className="vn-reveal flex">
                <Link
                  href={`/use-case/${ind.slug}${samples[index] ? '#contoh' : ''}`}
                  className="group w-full rounded-2xl focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2"
                >
                  <Card className="h-full rounded-2xl border-border/60 bg-card transition-colors group-hover:border-primary/40">
                    <CardContent className="flex h-full flex-col p-6">
                      <h2 className="flex items-center gap-2.5 font-display text-lg font-semibold tracking-tight">
                        <Icon size={18} className="shrink-0 text-primary" aria-hidden="true" /> {page.title}
                      </h2>
                      <p className="mt-2 flex-1 text-sm leading-relaxed text-muted-foreground">{page.tagline}</p>
                      {samples[index] && (
                        <span className="mt-4 inline-flex items-center gap-1.5 text-xs text-muted-foreground">
                          <Play size={12} aria-hidden="true" /> {t.useCase.voiceSampleBadge}
                        </span>
                      )}
                      <span className="mt-4 inline-flex items-center gap-1.5 text-sm font-medium text-primary">
                        {t.useCase.readMore} <ArrowRight size={14} aria-hidden="true" />
                      </span>
                    </CardContent>
                  </Card>
                </Link>
              </div>
            );
          })}
        </div>
      </section>

      <MarketingFooter />
    </div>
  );
}
