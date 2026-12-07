'use client';

import Link from 'next/link';
import { Button } from '@/components/ui/button';
import { MarketingNavbar } from '@/components/marketing/navbar';
import { MarketingFooter } from '@/components/marketing/footer';
import { AgentShowcase, SampleStatus } from '@/components/marketing/agent-showcase';
import { DemoStartButton } from '@/components/marketing/demo-start-button';
import { TicketSummary } from '@/components/marketing/ticket-summary';
import { selectConversation, useConversationCatalog } from '@/lib/marketing/conversations';
import { useMarketingSignup } from '@/components/marketing/notify-me';
import { comparisonsIndex } from '@/lib/marketing/editorial-index';
import { useT } from '@/lib/i18n/use-t';
import type { Dictionary } from '@/lib/i18n/dictionaries/id';
import { ArrowLeft, Check, PhoneCall, X } from 'lucide-react';

// Reveal entrance = CSS murni (.vn-reveal, lihat globals.css) — alasan lengkap di
// app/(marketing)/page.tsx: SSR opacity:0 framer membuat konten blank saat JS off/gagal.

export type UseCaseSlug = keyof Dictionary['useCase']['pages'];

const TRIAL_LINK = 'inline-flex min-h-11 items-center rounded-md font-semibold text-primary underline-offset-4 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring';

/**
 * LANDING-V3-T3 (D-20): halaman tujuan outreach per industri. Demo dimulai di sini
 * (konteks use-case: agen langsung menawarkan main peran), bukti = rekaman + contoh
 * ringkasan industri ini, tanpa panel konfigurasi teknis.
 */
export function UseCaseDetail({ slug }: { slug: UseCaseSlug }) {
  const { t, locale } = useT();
  const index = comparisonsIndex[locale];
  const page = t.useCase.pages[slug];

  const catalog = useConversationCatalog();
  const recording = selectConversation(catalog.rows, slug, locale);
  const signup = useMarketingSignup();

  return (
    <div className="min-h-screen overflow-x-clip text-foreground">
      <MarketingNavbar />

      {/* 1 — Industri, satu kalimat, dan aksinya (demo dulu, trial kedua). */}
      <section id="intro" className="mx-auto max-w-4xl px-4 pb-16 pt-12 md:pb-24 md:pt-16">
        <Link
          href="/use-case"
          className="inline-flex min-h-11 items-center gap-1.5 rounded-md text-sm text-muted-foreground transition-colors hover:text-primary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
        >
          <ArrowLeft size={14} aria-hidden="true" /> {t.useCase.backToAll}
        </Link>
        <h1 className="mt-6 min-w-0 font-display text-[34px] font-semibold leading-[1.02] tracking-[-0.03em] [overflow-wrap:break-word] md:text-[56px]">
          {page.title}
        </h1>
        <p className="mt-5 max-w-[52ch] text-lg leading-relaxed text-muted-foreground md:text-xl">{page.tagline}</p>
        <div className="mt-8 flex flex-col items-start gap-3 sm:flex-row sm:items-center sm:gap-5">
          <DemoStartButton />
          <p className="flex flex-wrap items-center gap-x-2 text-sm">
            <Link href={signup.href} className={TRIAL_LINK}>{signup.label}</Link>
            {!signup.closed && <span className="text-muted-foreground">{t.hero.ctaTrialNote}</span>}
          </p>
        </div>
        <p className="mt-3 max-w-[52ch] text-sm text-muted-foreground">{t.useCase.demoNote}</p>
      </section>

      {/* 2 — Bukti: rekaman (bila ada) + contoh ringkasan yang masuk ke dashboard tim. */}
      <section id="contoh" data-demo-dock-clear className="scroll-mt-20 border-y border-border/60 bg-card/20">
        <div className="mx-auto max-w-6xl px-4 py-24 md:py-32">
          <h2 className="vn-reveal max-w-[24ch] font-display text-3xl font-semibold tracking-tight md:text-5xl">{t.useCase.proofTitle}</h2>
          <div className={`vn-reveal mt-6 grid items-start gap-5 ${recording ? 'md:grid-cols-[minmax(0,1.1fr)_minmax(0,0.9fr)] md:gap-12' : 'max-w-xl'}`}>
            {recording
              ? <AgentShowcase key={recording.slug} call={recording} />
              : <SampleStatus status={catalog.status} retry={catalog.retry} />}
            <TicketSummary sample slots={page.ticket} />
          </div>
        </div>
      </section>

      {/* 3 — Masalahnya, satu kalimat. */}
      <section className="mx-auto max-w-4xl px-4 py-24 md:py-32">
        <div className="vn-reveal">
          <h2 className="max-w-[24ch] font-display text-3xl font-semibold tracking-tight md:text-5xl">{page.problemTitle}</h2>
          <p className="mt-5 max-w-[52ch] text-lg leading-relaxed text-muted-foreground">{page.problemDesc}</p>
        </div>
      </section>

      {/* 4 — Yang ditangani dan, sama jelasnya, yang tidak. */}
      <section className="border-y border-border/60 bg-card/20">
        <div className="mx-auto grid max-w-4xl gap-12 px-4 py-24 md:grid-cols-2 md:py-28">
          <div className="vn-reveal">
            <h2 className="font-display text-2xl font-semibold tracking-tight">{t.useCase.handlesLabel}</h2>
            <ul className="mt-5 space-y-3">
              {page.handles.map((h) => (
                <li key={h} className="flex gap-2.5 text-[15px] leading-relaxed">
                  <Check size={16} className="mt-1 shrink-0 text-primary" aria-hidden="true" />
                  {h}
                </li>
              ))}
            </ul>
          </div>
          <div className="vn-reveal">
            <h2 className="font-display text-2xl font-semibold tracking-tight">{t.useCase.notHandlesLabel}</h2>
            <ul className="mt-5 space-y-3">
              {page.notHandles.map((n) => (
                <li key={n} className="flex gap-2.5 text-[15px] leading-relaxed text-muted-foreground">
                  <X size={16} className="mt-1 shrink-0 text-destructive" aria-hidden="true" />
                  {n}
                </li>
              ))}
            </ul>
          </div>
        </div>
      </section>

      {/* 5 — Penutup: trial dengan informasi bisnisnya sendiri, atau demo di halaman ini. */}
      <section id="cta" data-demo-dock-clear className="mx-auto max-w-4xl px-4 py-24 md:py-32">
        <div className="vn-reveal">
          <h2 className="max-w-[24ch] font-display text-3xl font-semibold tracking-tight md:text-5xl">{page.nextTitle}</h2>
          <p className="mt-4 max-w-[60ch] text-base leading-relaxed text-muted-foreground">{page.nextDesc}</p>
          <div className="mt-8 flex flex-col gap-3 sm:flex-row">
            <Button asChild size="lg" className="h-11 rounded-lg px-7 font-semibold">
              <Link href={signup.href}>
                <PhoneCall size={16} className="mr-2" aria-hidden="true" /> {signup.label}
              </Link>
            </Button>
            <DemoStartButton variant="outline" />
          </div>
          {!signup.closed && <p className="mt-3 text-sm text-muted-foreground">{t.hero.ctaTrialNote}</p>}
        </div>
      </section>

      <nav aria-label={index.relatedHeading} className="mx-auto max-w-4xl px-4 pb-16">
        <h2 className="text-sm font-semibold">{index.relatedHeading}</h2>
        <ul className="mt-3 flex flex-col gap-2 text-sm sm:flex-row sm:flex-wrap sm:gap-x-6">
          <li>
            <Link href="/pricing" className="inline-flex min-h-11 items-center text-primary underline underline-offset-4 hover:no-underline">
              {index.relatedPricing}
            </Link>
          </li>
          <li>
            <Link href="/compare" className="inline-flex min-h-11 items-center text-primary underline underline-offset-4 hover:no-underline">
              {index.breadcrumb}
            </Link>
          </li>
          <li>
            <Link href="/guide/evaluasi-agen-suara-whatsapp" className="inline-flex min-h-11 items-center text-primary underline underline-offset-4 hover:no-underline">
              {index.relatedGuide}
            </Link>
          </li>
        </ul>
      </nav>

      <MarketingFooter />
    </div>
  );
}
