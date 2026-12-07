'use client';

import { useMarketingSignup } from '@/components/marketing/notify-me';
import Image from 'next/image';
import Link from 'next/link';
import {
  Accordion,
  AccordionContent,
  AccordionItem,
  AccordionTrigger,
} from '@/components/ui/accordion';
import { Button } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';
import { MarketingNavbar } from '@/components/marketing/navbar';
import { MarketingFooter } from '@/components/marketing/footer';
import { DemoStartButton } from '@/components/marketing/demo-start-button';
import { getBookingPwaUrl } from '@/lib/booking-pwa-url';
import { useT } from '@/lib/i18n/use-t';
import {
  BellRing,
  Bot,
  CalendarCheck2,
  Check,
  ExternalLink,
  MessageSquare,
  PhoneCall,
  UserCheck,
} from 'lucide-react';

export default function BookingView() {
  const { t, locale } = useT();
  const signup = useMarketingSignup();
  const bookingPwaUrl = getBookingPwaUrl();
  const bp = t.bookingPage;
  const isEn = locale === 'en';

  const heroSrc = isEn ? '/images/booking/board-en.png' : '/images/booking/board.png';
  const heroAlt = isEn
    ? 'Voice Now Booking daily reservation board'
    : 'Tampilan papan reservasi harian Voice Now Booking';

  return (
    <div id="top" className="min-h-screen overflow-x-clip text-foreground">
      <MarketingNavbar />

      {/* Hero: clean Operational 24 headline + real product dashboard screenshot */}
      <section className="relative" data-cta-section="booking-hero">
        <div className="mx-auto max-w-7xl px-4 pb-10 pt-8">
          <div className="vn-reveal-load rounded-xl border border-border bg-card px-5 py-12 sm:px-8 sm:py-14 md:py-16">
            <div className="mx-auto max-w-5xl">
              <div className="mx-auto flex max-w-2xl flex-col items-center text-center">
                <h1 className="min-w-0 max-w-[16ch] [overflow-wrap:break-word] font-display text-[clamp(2.2rem,6vw,3.4rem)] font-semibold leading-[1.04] tracking-[-0.035em]">
                  {bp.heroTitle}
                </h1>
                <p className="mt-4 max-w-[38ch] text-lg leading-relaxed text-muted-foreground">
                  {bp.heroDesc}
                </p>
                <div className="mt-7 flex w-full flex-col items-center justify-center gap-3 sm:w-auto sm:flex-row">
                  <Button asChild size="lg" className="h-11 w-full rounded-lg px-6 font-semibold sm:w-auto">
                    <Link href={signup.href}>
                      <PhoneCall size={16} className="mr-2" aria-hidden="true" />
                      {signup.closed ? signup.label : bp.ctaTrial}
                    </Link>
                  </Button>
                  <DemoStartButton variant="outline" label={bp.ctaDemo} />
                </div>
                <a
                  href={bookingPwaUrl}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="mt-4 inline-flex items-center gap-1.5 text-sm font-medium text-primary underline underline-offset-4 hover:text-primary/80 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                >
                  {bp.ctaOpenApp}
                  <ExternalLink size={14} aria-hidden="true" />
                </a>
              </div>

              {/* Real Voice Now Booking dashboard screenshot */}
              <div className="mt-10 overflow-hidden rounded-xl border border-border bg-background shadow-sm">
                <Image
                  src={heroSrc}
                  alt={heroAlt}
                  width={1280}
                  height={800}
                  priority
                  className="block h-auto w-full"
                />
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* Visual Booking Flow Diagram: how the AI agent receives & routes bookings */}
      <section className="mx-auto max-w-6xl px-4 py-16 md:py-24">
        <div className="mx-auto max-w-2xl text-center">
          <h2 className="font-display text-3xl font-semibold tracking-tight md:text-4xl">
            {isEn ? 'How the AI agent takes a booking' : 'Alur agen AI menerima booking'}
          </h2>
        </div>

        <div className="mt-12 rounded-3xl border border-border/70 bg-card p-6 md:p-10">
          <div className="grid items-center gap-6 lg:grid-cols-[minmax(0,1fr)_auto_minmax(0,1.05fr)_auto_minmax(0,1.25fr)]">
            {/* Step 1: Incoming Call / Chat */}
            <div className="flex flex-col items-center rounded-2xl border border-border/70 bg-secondary/40 p-5 text-center">
              <div className="flex items-center gap-2">
                <span className="grid h-10 w-10 place-items-center rounded-full bg-primary/15 text-primary">
                  <PhoneCall size={18} aria-hidden="true" />
                </span>
                <span className="grid h-10 w-10 place-items-center rounded-full bg-primary/15 text-primary">
                  <MessageSquare size={18} aria-hidden="true" />
                </span>
              </div>
              <p className="mt-3 font-display text-base font-semibold">
                {isEn ? 'WhatsApp call or chat' : 'Telepon atau chat WA'}
              </p>
              <p className="mt-1 text-xs text-muted-foreground">
                {isEn ? '"Table for 4 at 7 pm?"' : '"Meja 4 orang jam 19.00?"'}
              </p>
            </div>

            {/* Connector 1 */}
            <div className="flex justify-center" aria-hidden="true">
              <svg className="h-7 w-7 rotate-90 text-primary/60 lg:rotate-0" viewBox="0 0 28 28" fill="none">
                <path d="M4 14h18m0 0-5-5m5 5-5 5" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
              </svg>
            </div>

            {/* Step 2: AI Agent checks rules & capacity */}
            <div className="flex flex-col items-center rounded-2xl border border-primary/35 bg-primary/5 p-5 text-center">
              <span className="grid h-11 w-11 place-items-center rounded-full bg-primary text-primary-foreground">
                <Bot size={20} aria-hidden="true" />
              </span>
              <p className="mt-3 font-display text-base font-semibold">
                {isEn ? 'Voice Now AI checks' : 'AI Voice Now mengecek'}
              </p>
              <div className="mt-3 flex flex-wrap justify-center gap-1.5 text-xs">
                <span className="rounded-full bg-background px-2.5 py-1 font-medium text-foreground">
                  {isEn ? 'Open hours' : 'Jam buka'}
                </span>
                <span className="rounded-full bg-background px-2.5 py-1 font-medium text-foreground">
                  {isEn ? 'Live slots' : 'Slot tersedia'}
                </span>
                <span className="rounded-full bg-background px-2.5 py-1 font-medium text-foreground">
                  {isEn ? 'Party limit' : 'Batas tamu'}
                </span>
              </div>
            </div>

            {/* Branching connector 2 */}
            <div className="flex justify-center" aria-hidden="true">
              <svg className="hidden h-28 w-10 text-primary/60 lg:block" viewBox="0 0 40 112" fill="none">
                <path d="M0 56h16c6 0 8-4 8-12V32c0-6 4-8 10-8h4m0 0-5-5m5 5-5 5" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
                <path d="M0 56h16c6 0 8 4 8 12v12c0 6 4 8 10 8h4m0 0-5-5m5 5-5 5" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
              </svg>
              <svg className="h-7 w-7 rotate-90 text-primary/60 lg:hidden" viewBox="0 0 28 28" fill="none">
                <path d="M4 14h18m0 0-5-5m5 5-5 5" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
              </svg>
            </div>

            {/* Step 3: Two clear outcomes */}
            <div className="flex flex-col gap-3">
              {/* Path A: Auto-confirmed */}
              <div className="rounded-2xl border border-primary/30 bg-primary/5 p-4">
                <div className="flex items-center justify-between gap-2">
                  <span className="inline-flex items-center gap-1.5 text-sm font-semibold text-primary">
                    <Check size={15} aria-hidden="true" />
                    {isEn ? 'Confirmed automatically' : 'Konfirmasi otomatis AI'}
                  </span>
                  <span className="rounded-full bg-primary/15 px-2.5 py-0.5 text-xs font-medium text-primary">
                    {isEn ? '1 to 4 guests' : '1 s.d. 4 orang'}
                  </span>
                </div>
                <div className="mt-2.5 flex flex-wrap items-center gap-3 text-xs text-muted-foreground">
                  <span className="inline-flex items-center gap-1">
                    <CalendarCheck2 size={13} className="text-primary" aria-hidden="true" />
                    {isEn ? 'Added to board' : 'Masuk papan jadwal'}
                  </span>
                  <span className="inline-flex items-center gap-1">
                    <BellRing size={13} className="text-primary" aria-hidden="true" />
                    {isEn ? 'WA reminder sent' : 'Pengingat WA otomatis'}
                  </span>
                </div>
              </div>

              {/* Path B: Staff approval */}
              <div className="rounded-2xl border border-border/70 bg-secondary/40 p-4">
                <div className="flex items-center justify-between gap-2">
                  <span className="inline-flex items-center gap-1.5 text-sm font-semibold text-foreground">
                    <UserCheck size={15} aria-hidden="true" />
                    {isEn ? 'Held for staff approval' : 'Masuk antrean staf'}
                  </span>
                  <span className="rounded-full bg-amber-500/15 px-2.5 py-0.5 text-xs font-medium text-amber-800 dark:text-amber-300">
                    {isEn ? '5+ guests' : '5+ orang'}
                  </span>
                </div>
                <p className="mt-2 text-xs text-muted-foreground">
                  {isEn
                    ? 'Staff approves in 1 click on the board.'
                    : 'Staf menyetujui dalam 1 klik di papan.'}
                </p>
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* Compact FAQ */}
      <section className="mx-auto max-w-3xl px-4 pb-16 md:pb-20">
        <h2 className="mb-6 text-center font-display text-3xl font-semibold tracking-tight md:text-4xl">
          {bp.faqTitle}
        </h2>
        <Accordion type="single" collapsible className="space-y-3">
          {bp.faq.map((item, idx) => (
            <AccordionItem key={item.q} value={`booking-faq-${idx}`} className="rounded-xl border border-border/60 bg-card px-5">
              <AccordionTrigger className="py-4 text-left font-medium">{item.q}</AccordionTrigger>
              <AccordionContent className="pb-4 text-[15px] leading-relaxed text-muted-foreground">{item.a}</AccordionContent>
            </AccordionItem>
          ))}
        </Accordion>
      </section>

      {/* Closing CTA */}
      <section className="mx-auto max-w-5xl px-4 pb-20" data-cta-section="booking-closing">
        <Card className="overflow-hidden border-border bg-card">
          <CardContent className="p-8 text-center md:p-10">
            <h2 className="font-display text-3xl font-semibold tracking-tight md:text-4xl">
              {bp.closingTitle}
            </h2>
            <div className="mt-6 flex flex-col justify-center gap-3 sm:flex-row">
              <Button asChild size="lg" className="h-11 rounded-lg px-7 font-semibold">
                <Link href={signup.href}>
                  <PhoneCall size={16} className="mr-2" aria-hidden="true" />
                  {signup.closed ? signup.label : bp.ctaTrial}
                </Link>
              </Button>
              <Button asChild size="lg" variant="outline" className="h-11 rounded-lg px-7">
                <a href={bookingPwaUrl} target="_blank" rel="noopener noreferrer">
                  {bp.ctaOpenApp}
                </a>
              </Button>
            </div>
          </CardContent>
        </Card>
      </section>

      <MarketingFooter />
    </div>
  );
}
