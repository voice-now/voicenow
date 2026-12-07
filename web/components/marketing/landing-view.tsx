'use client';

import Link from 'next/link';
import { useEffect, useRef, useState, useSyncExternalStore } from 'react';
import {
  Accordion,
  AccordionContent,
  AccordionItem,
  AccordionTrigger,
} from '@/components/ui/accordion';
import { Button } from '@/components/ui/button';
import { MarketingNavbar } from '@/components/marketing/navbar';
import { MarketingFooter } from '@/components/marketing/footer';
import { HeroDemo } from '@/components/marketing/hero-demo';
import { MarketingDoodle } from '@/components/marketing/doodle';
import AetherRibbonMesh from '@/components/ui/aether-ribbon-mesh';
import { HighlightText } from '@/components/ui/highlight-text';
import { DemoStartButton, useDemoStart } from '@/components/marketing/demo-start-button';
import { NotifyMe, useMarketingSignup } from '@/components/marketing/notify-me';
import { HERO_SAVING_D24 } from '@/lib/d24';
import { PricingPlans, fmtRp } from '@/components/marketing/pricing-promo';
import { AgentShowcase, INDUSTRY_CHIP, INDUSTRY_ICONS, SampleStatus, type AgentSlug } from '@/components/marketing/agent-showcase';
import { SwipeDots } from '@/components/marketing/swipe-dots';
import { selectConversation, useConversationCatalog } from '@/lib/marketing/conversations';
import { siteUrl } from '@/lib/site-url';
import { track, trackSectionViews } from '@/lib/analytics';
import { LANDING_SCREEN_SECTIONS } from '@/lib/demo-context';
import { useT } from '@/lib/i18n/use-t';
import type { Dictionary } from '@/lib/i18n/dictionaries/id';
import {
  ArrowRight,
  Bot,
  CalendarCheck2,
  Check,
  CheckCheck,
  Info,
  MessageSquareOff,
  Mic,
  MicOff,
  Phone,
  PhoneCall,
  PiggyBank,
  PhoneOff,
  ShieldCheck,
  Store,
  TrendingDown,
  UserCheck,
} from 'lucide-react';

// Reveal entrance memakai CSS murni (.vn-reveal / .vn-reveal-load di globals.css):
// konten tetap terbaca saat JS mati dan berhenti seketika di prefers-reduced-motion.

const WAVE_HEIGHTS = [10, 18, 24, 14, 22, 12, 18, 26, 16];

function PhoneFrame({ children }: { children: React.ReactNode }) {
  return (
    <div className="relative mx-auto w-[250px] select-none sm:w-[270px]" aria-hidden="true">
      <div className="rounded-[2.4rem] border border-white/10 bg-black p-2 shadow-2xl shadow-black/50">
        <div className="flex h-[290px] flex-col overflow-hidden rounded-[2rem] bg-[#0B141A] text-white sm:h-[380px]">
          <div className="flex items-center justify-between px-5 pt-3 text-[10px] text-white/50">
            <span>21:47</span>
            <div className="h-4 w-16 rounded-full bg-black" />
            <span>100%</span>
          </div>
          {children}
        </div>
      </div>
    </div>
  );
}

function PhoneMockup({ m }: { m: { agentName: string; callLabel: string } }) {
  return (
    <PhoneFrame>
      <div className="flex flex-1 flex-col items-center justify-center px-6 text-center">
        <div className="grid h-14 w-14 place-items-center rounded-full bg-gradient-to-br from-[#25D366] to-[#0A796E] shadow-lg shadow-[#25D366]/30 sm:h-16 sm:w-16">
          <Bot size={28} />
        </div>
        <p className="mt-3 text-sm font-semibold">{m.agentName}</p>
        <p className="text-xs text-white/50">{m.callLabel}</p>
        <div className="mt-4 flex h-7 items-center gap-[3px] sm:mt-5">
          {WAVE_HEIGHTS.map((h, i) => (
            <span
              key={i}
              className="animate-wave w-[3px] rounded-full bg-[#25D366]"
              style={{ height: `${h}px`, animationDelay: `${i * 0.12}s` }}
            />
          ))}
        </div>
      </div>
      <div className="flex items-center justify-center gap-12 pb-5 pt-1 sm:py-6">
        <div className="grid h-12 w-12 place-items-center rounded-full bg-[#E73C3C]/90">
          <PhoneOff size={18} />
        </div>
        <div className="grid h-12 w-12 place-items-center rounded-full bg-[#25D366]">
          <Phone size={18} />
        </div>
      </div>
    </PhoneFrame>
  );
}

/** Contoh chat capture-only: AI mencatat dan bertanya detail; konfirmasi tetap milik tim. */
function ChatMockup({ name, c }: { name: string; c: Dictionary['pillars']['chat'] }) {
  return (
    <PhoneFrame>
      <div className="mt-2 flex items-center gap-2.5 border-b border-white/10 px-4 pb-2.5">
        <div className="grid h-8 w-8 place-items-center rounded-full bg-gradient-to-br from-[#25D366] to-[#0A796E]">
          <Bot size={15} />
        </div>
        <p className="text-xs font-semibold">{name}</p>
      </div>
      <div className="flex flex-1 flex-col gap-2.5 px-3 pt-4 text-[12px] leading-snug">
        <p className="max-w-[85%] self-start rounded-xl rounded-tl-sm bg-[#202C33] px-3 py-2">{c.customer}</p>
        <p className="max-w-[85%] self-end rounded-xl rounded-tr-sm bg-[#005C4B] px-3 py-2">
          {c.reply}
          <CheckCheck size={13} className="ml-1 inline text-[#53BDEB]" />
        </p>
        <p className="mt-1 flex items-center gap-1.5 self-center rounded-full bg-white/10 px-3 py-1 text-[10px] text-white/80">
          <UserCheck size={11} /> {c.handoff}
        </p>
        <div className="mb-4 mt-auto flex w-14 items-center justify-center gap-1 self-start rounded-xl rounded-tl-sm bg-[#202C33] py-2.5">
          {[0, 1, 2].map((i) => (
            <span key={i} className="animate-checkpop h-1.5 w-1.5 rounded-full bg-white/70" style={{ animationDelay: `${i * 0.25}s` }} />
          ))}
        </div>
      </div>
    </PhoneFrame>
  );
}

function BookingMockup({ b, locale }: { b: Dictionary['pillars']['booking']; locale: 'id' | 'en' }) {
  return (
    <PhoneFrame>
      <div className="mt-2 flex items-center justify-between border-b border-white/10 px-4 pb-2.5">
        <div className="flex items-center gap-2">
          <div className="grid h-7 w-7 place-items-center rounded-full bg-[#25D366]/20 text-[#25D366]">
            <CalendarCheck2 size={14} />
          </div>
          <p className="text-xs font-semibold">Voice Now Booking</p>
        </div>
        <span className="rounded-full bg-[#25D366]/15 px-2 py-0.5 text-[10px] font-medium text-[#25D366]">Beta</span>
      </div>
      <div className="flex flex-1 flex-col gap-2.5 px-3 pt-4 text-[12px] leading-snug">
        <div className="rounded-xl bg-[#202C33] p-3">
          <p className="text-[11px] font-semibold text-white/90">{b.sampleTitle}</p>
          <p className="mt-1 text-[11px] text-white/70">{b.sampleDetail}</p>
        </div>
        <div className="grid grid-cols-2 gap-2 text-[11px]">
          <div className="rounded-xl bg-[#005C4B] p-2.5">
            <p className="font-semibold text-[#25D366]">{b.autoLabel}</p>
            <p className="mt-0.5 text-white/80">{locale === 'en' ? '1 to 4' : '1 s.d. 4'}</p>
          </div>
          <div className="rounded-xl bg-[#202C33] p-2.5">
            <p className="font-semibold text-amber-300">{b.staffLabel}</p>
            <p className="mt-0.5 text-white/80">5+</p>
          </div>
        </div>
        <p className="mb-4 mt-auto flex items-center justify-center gap-1.5 rounded-full bg-white/10 px-3 py-1.5 text-[10px] text-white/85">
          <Check size={11} className="text-[#25D366]" /> {b.sampleStatus}
        </p>
      </div>
    </PhoneFrame>
  );
}

function PillarCard({
  title,
  label,
  points,
  className,
  compact = false,
  children,
}: {
  title: string;
  label: string;
  points: string[];
  className: string;
  compact?: boolean;
  children: React.ReactNode;
}) {
  return (
    <div className={`vn-reveal flex flex-col rounded-3xl bg-white/[0.04] p-5 ring-1 ring-white/10 md:p-8 ${className}`}>
      {children}
      <div className="mt-6 flex flex-wrap items-center gap-2 md:mt-8">
        <h3 className="font-display text-2xl font-semibold tracking-tight">{title}</h3>
        <span className="rounded-full bg-[#25D366]/15 px-2.5 py-0.5 text-xs font-medium text-[#25D366]">{label}</span>
      </div>
      {!compact && <ul className="mt-4 space-y-2.5">
        {points.map((p) => (
          <li key={p} className="flex gap-2.5 text-[15px] text-background/85">
            <Check size={18} className="mt-0.5 shrink-0 text-[#25D366]" aria-hidden="true" /> {p}
          </li>
        ))}
      </ul>}
    </div>
  );
}

/** Kartu pilar menyisakan potongan kartu berikutnya pada layar ponsel. */
const SNAP_ITEM = 'w-[85%] shrink-0 snap-start md:w-auto';
/** "Dua pekerjaan" di mobile: section menempel dan scroll vertikal menggeser kartu (telepon → chat).
 *  PIN_HOLD = bagian awal/akhir jarak scroll di mana kartu diam, supaya tiap kartu sempat dilihat. */
const PIN_QUERY = '(max-width: 767px) and (min-height: 600px) and (prefers-reduced-motion: no-preference)';
/** Ruang yang ditutup navbar (72px) dan widget panggilan melayang di bawah (±80px) saat menempel. */
const PIN_TOP = 72;
const PIN_BOTTOM = 80;
const PIN_HOLD = 0.15;
const subscribePin = (cb: () => void) => {
  const mq = window.matchMedia(PIN_QUERY);
  mq.addEventListener('change', cb);
  return () => mq.removeEventListener('change', cb);
};

/** Angka milik pengunjung: pesanan lepas per minggu × nilai pesanan × 4 minggu. */
function LossCalculator({ c, proPrice }: { c: Dictionary['calc']; proPrice: number }) {
  const [missed, setMissed] = useState(5);
  const [value, setValue] = useState(500_000);
  const used = useRef(false);
  const touch = () => {
    if (used.current) return;
    used.current = true;
    track('calculator_used');
  };

  useEffect(() => {
    const onCalc = (e: Event) => {
      const d = (e as CustomEvent<{ missed?: number; value?: number }>).detail;
      if (typeof d?.missed === 'number') setMissed(Math.min(30, Math.max(1, Math.round(d.missed))));
      if (typeof d?.value === 'number') setValue(Math.min(5_000_000, Math.max(100_000, Math.round(d.value / 50_000) * 50_000)));
    };
    window.addEventListener('voice-now:calc', onCalc);
    return () => window.removeEventListener('voice-now:calc', onCalc);
  }, []);

  const lost = missed * value * 4;
  const saved = lost - proPrice;
  return (
    <div className="grid items-stretch gap-5 md:grid-cols-2">
      <div className="space-y-6 rounded-xl border border-border bg-card p-6 md:p-8">
        <label className="block">
          <span className="flex items-baseline justify-between gap-3 text-sm font-medium text-foreground">
            {c.missed} <span className="font-display text-lg font-semibold tabular-nums">{missed}</span>
          </span>
          <input
            type="range"
            min={1}
            max={30}
            value={missed}
            onChange={(e) => { setMissed(Number(e.target.value)); touch(); }}
            className="mt-3 h-11 w-full cursor-pointer accent-primary"
          />
        </label>
        <label className="block">
          <span className="flex items-baseline justify-between gap-3 text-sm font-medium text-foreground">
            {c.value} <span className="font-display text-lg font-semibold tabular-nums">{fmtRp(value)}</span>
          </span>
          <input
            type="range"
            min={100_000}
            max={5_000_000}
            step={50_000}
            value={value}
            onChange={(e) => { setValue(Number(e.target.value)); touch(); }}
            className="mt-3 h-11 w-full cursor-pointer accent-primary"
          />
        </label>
      </div>
      <div className="rounded-xl bg-[hsl(var(--vn-bubble-out))] p-6 text-card md:p-8">
        <div aria-live="polite" aria-atomic="true">
          <p className="flex items-center gap-2 text-sm text-card/75">
            <TrendingDown size={16} className="text-[hsl(var(--loss))]" aria-hidden="true" /> {c.lost}
          </p>
          <p className="mt-1 flex flex-wrap items-baseline gap-x-2 gap-y-1 font-display text-3xl font-semibold leading-tight tracking-tight tabular-nums text-[hsl(var(--loss))] md:text-4xl">
            {fmtRp(lost)} <span className="text-sm font-normal text-card/65">{c.perMonth}</span>
          </p>
          <div className="mt-5 border-t border-card/15 pt-5">
            {saved > 0 ? (
              <>
                <p className="flex items-center gap-2 text-sm text-card/75">
                  <PiggyBank size={16} className="text-[hsl(var(--vn-accent-line))]" aria-hidden="true" /> {c.save}
                </p>
                <p className="mt-1 flex flex-wrap items-baseline gap-x-2 gap-y-1 font-display text-3xl font-semibold leading-tight tracking-tight tabular-nums text-[hsl(var(--vn-accent-line))] md:text-4xl">
                  {fmtRp(saved)} <span className="text-sm font-normal text-card/65">{c.perMonth}</span>
                </p>
                <p className="mt-2 text-xs text-card/65">{c.saveNote.replace('{price}', fmtRp(proPrice))}</p>
              </>
            ) : (
              <p className="text-sm text-card/85">{c.notWorth.replace('{price}', fmtRp(proPrice))}</p>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}

export default function LandingPage() {
  return <FullLandingPage />;
}

const STEP_DOODLES = ['connect', 'knowledge', 'active'] as const;

function FullLandingPage() {
  const { t, locale } = useT();
  const demo = useDemoStart('hero');
  const signup = useMarketingSignup();
  const jobsSecRef = useRef<HTMLElement>(null);
  const jobsTrackRef = useRef<HTMLDivElement>(null);
  const jobsInnerRef = useRef<HTMLDivElement>(null);
  const [jobActive, setJobActive] = useState(0);
  // SSR/tanpa JS/desktop/reduced-motion = false → baris kartu geser biasa (fallback).
  const pinned = useSyncExternalStore(subscribePin, () => window.matchMedia(PIN_QUERY).matches, () => false);
  const jobsRange = () => {
    const sec = jobsSecRef.current;
    return sec ? sec.getBoundingClientRect().height - window.innerHeight : 0;
  };

  useEffect(() => trackSectionViews(LANDING_SCREEN_SECTIONS.map(([id]) => id).filter((id) => id !== 'top')), []);

  const catalog = useConversationCatalog();

  // Pinned: progres scroll melewati section (0→1) menggeser track kartu; halaman baru lanjut turun
  // setelah kartu chat terlihat penuh. Transform ditulis langsung ke DOM (tanpa render per frame).
  useEffect(() => {
    const sec = jobsSecRef.current;
    const track = jobsTrackRef.current;
    const inner = jobsInnerRef.current;
    if (!pinned || !sec || !track || !inner) return;
    let raf = 0;
    const update = () => {
      raf = 0;
      const avail = (inner.parentElement?.clientHeight ?? window.innerHeight) - PIN_TOP - PIN_BOTTOM;
      const k = Math.min(1, avail / inner.offsetHeight);
      inner.style.transform = k < 1 ? `scale(${k})` : '';
      const range = jobsRange();
      const raw = range > 0 ? -sec.getBoundingClientRect().top / range : 0;
      const p = Math.min(1, Math.max(0, (raw - PIN_HOLD) / (1 - 2 * PIN_HOLD)));
      track.style.transform = `translate3d(${-p * (track.scrollWidth - track.clientWidth)}px,0,0)`;
      setJobActive(p > 0.66 ? 2 : p > 0.33 ? 1 : 0);
    };
    const onScroll = () => { if (!raf) raf = requestAnimationFrame(update); };
    onScroll();
    window.addEventListener('scroll', onScroll, { passive: true });
    window.addEventListener('resize', onScroll);
    return () => {
      cancelAnimationFrame(raf);
      window.removeEventListener('scroll', onScroll);
      window.removeEventListener('resize', onScroll);
      track.style.transform = '';
      inner.style.transform = '';
    };
  }, [pinned]);

  const pickJob = (i: number) => {
    const sec = jobsSecRef.current;
    if (sec) window.scrollTo({ top: window.scrollY + sec.getBoundingClientRect().top + i * (jobsRange() / 2), behavior: 'smooth' });
  };

  const steps = t.how.steps;
  const industries = t.industries.items;
  const faqs = t.faq.items;
  const samples = industries.map(item => selectConversation(catalog.rows, item.slug, locale));
  const featuredSample = samples.find(Boolean);
  const proPrice = HERO_SAVING_D24.proMonthly;
  const [heroBefore, heroAfter] = t.hero.title.split(t.hero.highlight);
  const staffingEstimate = t.hero.note
    .replace('{minimum}', fmtRp(HERO_SAVING_D24.umkBadung2026))
    .replace('{plan}', fmtRp(proPrice))
    .replace('{saving}', fmtRp(HERO_SAVING_D24.exact));
  const pricingTiers = t.pricing.tiers;

  const origin = siteUrl();
  const jsonLd = {
    '@context': 'https://schema.org',
    '@graph': [
      {
        '@type': 'Organization',
        name: 'Voice Now',
        url: origin,
        logo: `${origin}/brand/logo-horizontal-navy.png`,
      },
      {
        '@type': 'SoftwareApplication',
        name: 'Voice Now',
        applicationCategory: 'BusinessApplication',
        operatingSystem: 'Web',
        description: t.hero.desc,
        offers: pricingTiers.flatMap((p) => (p.price === null ? [] : [{
          '@type': 'Offer',
          name: p.tier,
          price: String(p.price),
          priceCurrency: 'IDR',
        }])),
      },
      {
        '@type': 'FAQPage',
        mainEntity: faqs.map((f) => ({
          '@type': 'Question',
          name: f.q,
          acceptedAnswer: { '@type': 'Answer', text: f.a },
        })),
      },
    ],
  };

  return (
    <div id="top" className="min-h-screen overflow-x-clip bg-background text-foreground">
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify(jsonLd) }} />
      <MarketingNavbar />

      {/* 1 — Hero: Operational 24 canvas + interactive VoiceOrb demo */}
      <section className="relative" data-cta-section="hero">
        {/* HERO-FIT-20261205: padding vertikal mengikuti tinggi viewport (svh) supaya kartu hero
            tidak kelebihan ruang kosong di layar pendek maupun tinggi. */}
        {/* HERO-SCREEN-20261205: hero mengisi tepat satu layar penuh (100svh dikurangi header
            sticky 56px + border 1px) sehingga section berikutnya mulai di bawah fold, baik di
            desktop maupun mobile. min-h, bukan h, supaya layar sangat pendek tetap bisa scroll
            tanpa memotong konten. */}
        <div className="mx-auto flex min-h-[calc(100svh-57px)] max-w-7xl flex-col px-4 pb-[clamp(1rem,2.5svh,2.25rem)] pt-[clamp(0.75rem,2svh,1.5rem)]">
          {/* HERO-WAVE-20261205: canvas ribbon mesh kembali di latar hero — hilang saat
              redesign marketing a826ad37. Padding kartu pindah ke canvas container. */}
          <div className="vn-reveal-load flex flex-1 flex-col overflow-hidden rounded-xl border border-border bg-card">
            <AetherRibbonMesh className="flex flex-1 flex-col justify-center bg-card px-5 py-[clamp(1.25rem,4svh,3rem)] sm:px-8 lg:px-12">
              <div className="mx-auto grid w-full max-w-6xl items-center gap-8 md:grid-cols-[1.15fr_0.85fr] md:gap-10">
              <div className="flex flex-col items-center text-center md:items-start md:text-left">
                <h1 className="min-w-0 max-w-[16ch] [overflow-wrap:break-word] font-display text-[clamp(2rem,8.5vw,2.75rem)] font-semibold leading-[1.06] tracking-[-0.025em] md:text-[48px] lg:text-[54px]">
                  {heroBefore}<HighlightText text={t.hero.highlight} delay={600} className="whitespace-nowrap" />{heroAfter}
                  <sup aria-hidden="true" className="ml-0.5 align-super text-[0.4em] text-muted-foreground">*</sup>
                </h1>
                <p className="mt-4 max-w-[38ch] text-base leading-relaxed text-muted-foreground md:text-lg">
                  {t.hero.desc}
                </p>

                <div className="mt-6 flex w-full flex-col items-center gap-3 sm:w-auto sm:flex-row md:items-start">
                  {demo.enabled ? (
                    <Button
                      type="button"
                      size="lg"
                      data-testid="hero-cta-demo"
                      data-hero-cta
                      disabled={demo.live}
                      onClick={demo.start}
                      className="h-11 w-full rounded-lg px-6 font-semibold sm:w-auto"
                    >
                      <Mic size={16} className="mr-2" aria-hidden="true" /> {t.hero.ctaDemo}
                    </Button>
                  ) : (
                    <div className="w-full sm:w-auto">
                      {signup.closed ? <NotifyMe /> : (
                        <Button asChild size="lg" className="h-11 w-full rounded-lg px-6 font-semibold sm:w-auto">
                          <Link href={signup.href}>{t.hero.ctaTrial}</Link>
                        </Button>
                      )}
                    </div>
                  )}
                  {demo.enabled && !signup.closed && (
                    <Button asChild size="lg" variant="outline" className="h-11 w-full rounded-lg px-5 font-medium sm:w-auto">
                      <Link href={signup.href}>{t.hero.ctaTrial}</Link>
                    </Button>
                  )}
                </div>

                <details className="mt-2 text-sm text-muted-foreground">
                  <summary className="inline-flex min-h-11 cursor-pointer items-center gap-1 underline underline-offset-4 hover:text-foreground">
                    <span aria-hidden="true">*</span> {t.hero.calculationLabel}
                  </summary>
                  <p className="max-w-[56ch] text-xs leading-relaxed">{staffingEstimate}</p>
                </details>
              </div>

              {/* Orb demo langsung di latar kartu hero (cardless); di ponsel tombol hero memicu widget. */}
              <div id="demo" className="hidden scroll-mt-24 sm:block">
                <HeroDemo />
              </div>
              </div>
            </AetherRibbonMesh>
          </div>
        </div>
      </section>

      {/* 2 — Tiga pekerjaan: telepon, chat, dan booking (restored dark showcase band) */}
      <section id="fitur" ref={jobsSecRef} className={`scroll-mt-20 bg-foreground text-background sm:mt-12 ${pinned ? 'h-[170svh]' : ''}`}>
        <div className={pinned ? 'sticky top-0 flex h-[100svh] flex-col justify-center' : ''} style={pinned ? { paddingTop: PIN_TOP, paddingBottom: PIN_BOTTOM } : undefined}>
          <div ref={jobsInnerRef} className={`mx-auto w-full max-w-6xl px-4 md:py-28 ${pinned ? 'py-3' : 'py-10'}`}>
            <h2 className="vn-reveal text-center font-display text-3xl font-semibold tracking-tight md:text-4xl">{t.pillars.title}</h2>
            <div className={`-mx-4 mt-5 px-4 md:mx-0 md:mt-12 md:overflow-visible md:px-0 ${pinned ? 'overflow-hidden' : 'snap-x snap-mandatory overflow-x-auto scroll-px-4 [scrollbar-width:none] [&::-webkit-scrollbar]:hidden'}`}>
              <div ref={jobsTrackRef} className="flex gap-4 will-change-transform md:grid md:grid-cols-3 md:gap-6">
                <PillarCard {...t.pillars.call} className={SNAP_ITEM} compact={pinned}>
                  <PhoneMockup m={t.mockup} />
                </PillarCard>
                <PillarCard {...t.pillars.chat} className={SNAP_ITEM} compact={pinned}>
                  <ChatMockup name={t.mockup.agentName} c={t.pillars.chat} />
                </PillarCard>
                <PillarCard {...t.pillars.booking} className={SNAP_ITEM} compact={pinned}>
                  <BookingMockup b={t.pillars.booking} locale={locale} />
                </PillarCard>
              </div>
            </div>
            {pinned && <SwipeDots dark labels={[t.pillars.call.title, t.pillars.chat.title, t.pillars.booking.title]} active={jobActive} onPick={pickJob} />}
          </div>
        </div>
      </section>

      {/* 3 — What a missed call costs */}
      <section id="kalkulator" className="mx-auto max-w-6xl scroll-mt-20 px-4 py-12 md:py-20">
        <h2 className="vn-reveal mb-8 max-w-[24ch] font-display text-2xl font-semibold tracking-tight md:text-4xl">{t.calc.title}</h2>
        <div className="vn-reveal">
          <LossCalculator c={t.calc} proPrice={proPrice} />
          <details className="mt-3 max-w-2xl text-sm text-muted-foreground">
            <summary className="min-h-11 cursor-pointer content-center font-medium text-primary hover:underline">{t.hero.noteLabel}</summary>
            <p>{staffingEstimate}</p>
          </details>
        </div>
      </section>

      {/* 4 — How it works: ilustrasi Blush langsung di dalam tiap kartu tanpa nested card */}
      <section id="cara-kerja" className="mx-auto max-w-6xl scroll-mt-20 px-4 py-12 md:py-20">
        <h2 className="vn-reveal mb-8 font-display text-2xl font-semibold tracking-tight md:mb-10 md:text-4xl">{t.how.title}</h2>
        <div className="grid gap-5 md:grid-cols-3">
          {steps.map((s, i) => (
            <div key={s.n} className="vn-reveal flex flex-col rounded-xl border border-border bg-card p-6">
              <span className="inline-flex h-7 w-fit items-center rounded-md bg-accent px-2.5 text-xs font-semibold tabular-nums text-accent-foreground">
                {s.n}
              </span>
              <MarketingDoodle
                kind={STEP_DOODLES[i] ?? 'connect'}
                sizes="160px"
                className="mx-auto my-5 h-44 w-auto"
              />
              <h3 className="font-display text-lg font-semibold text-foreground">{s.title}</h3>
              <p className="mt-1.5 text-sm leading-relaxed text-muted-foreground">{s.desc}</p>
            </div>
          ))}
        </div>
      </section>

      {/* 5 — Business examples */}
      <section id="industri" data-demo-dock-clear className="mx-auto max-w-4xl scroll-mt-24 px-4 py-12 md:py-20">
        <h2 className="vn-reveal text-center font-display text-2xl font-semibold tracking-tight md:text-4xl">{t.industries.title}</h2>
        <div className="vn-reveal mt-6 flex flex-wrap justify-center gap-2">
          {industries.map((industry, index) => {
            const Icon = INDUSTRY_ICONS[industry.slug as AgentSlug] ?? Store;
            const sample = samples[index];
            return (
              <Link
                key={industry.slug}
                href={`/use-case/${industry.slug}${sample ? '#contoh' : ''}`}
                className={`${INDUSTRY_CHIP} border-border bg-card hover:border-primary/50 hover:text-primary`}
              >
                <Icon size={16} className="text-primary" aria-hidden="true" />
                <span>{industry.title}</span>
                {sample && <span className="text-xs text-muted-foreground">{t.useCase.voiceSampleBadge}</span>}
              </Link>
            );
          })}
        </div>
        <div className="mx-auto mt-6 max-w-xl">
          {featuredSample ? <AgentShowcase key={featuredSample.slug} call={featuredSample} /> : <SampleStatus status={catalog.status} retry={catalog.retry} />}
        </div>
        <div className="vn-reveal mt-3 text-center">
          <Link href="/use-case" className="inline-flex min-h-11 items-center text-sm font-semibold text-primary hover:underline">
            {t.industries.ctaAll} <ArrowRight size={14} className="ml-1.5" aria-hidden="true" />
          </Link>
        </div>
      </section>

      {/* 6 — Pricing */}
      <section id="harga" data-demo-dock-clear className="scroll-mt-20 border-t border-border bg-card/60">
        <div className="mx-auto max-w-6xl px-4 py-12 md:py-20">
          <h2 className="mb-5 font-display text-2xl font-semibold tracking-tight md:text-4xl">{t.pricing.title}</h2>
          <PricingPlans />
          <Link href="/pricing#faq" className="mt-2 inline-flex min-h-11 items-center text-sm font-semibold text-primary hover:underline">{t.pricingPage.faqTitle}</Link>
        </div>
      </section>

      {/* 7 — Trust */}
      <section id="keamanan" className="mx-auto max-w-6xl px-4 py-12 md:py-20">
        <h2 className="vn-reveal mb-8 text-center font-display text-2xl font-semibold tracking-tight md:mb-10 md:text-4xl">{t.security.title}</h2>
        <div className="mx-auto grid max-w-sm gap-4 sm:max-w-none sm:grid-cols-3">
          {t.security.items.map((k, i) => {
            const Icon = [MicOff, ShieldCheck, MessageSquareOff][i] ?? ShieldCheck;
            return (
              <div key={k} className="vn-reveal flex items-center gap-4 sm:flex-col sm:rounded-xl sm:border sm:border-border sm:bg-card sm:p-6 sm:text-center">
                <div className="grid h-11 w-11 shrink-0 place-items-center rounded-lg bg-accent text-primary sm:h-12 sm:w-12">
                  <Icon size={22} aria-hidden="true" />
                </div>
                <p className="font-medium leading-snug text-foreground">{k}</p>
              </div>
            );
          })}
        </div>
        <p className="vn-reveal mx-auto mt-6 max-w-md text-center text-sm text-muted-foreground">
          <Info size={15} className="mr-1.5 inline-block align-[-2px]" aria-hidden="true" />
          {t.security.cardDesc}
        </p>
      </section>

      {/* 8 — FAQ */}
      <section id="faq" className="mx-auto max-w-3xl px-4 pb-16 md:pb-24">
        <h2 className="vn-reveal mb-8 text-center font-display text-2xl font-semibold tracking-tight md:text-4xl">{t.faq.title}</h2>
        <Accordion type="single" collapsible className="space-y-3">
          {faqs.map((f, i) => (
            <AccordionItem key={f.q} value={`faq-${i}`} className="rounded-xl border border-border bg-card px-5">
              <AccordionTrigger className="py-4 text-left font-medium">{f.q}</AccordionTrigger>
              <AccordionContent className="pb-4 text-sm leading-relaxed text-muted-foreground">{f.a}</AccordionContent>
            </AccordionItem>
          ))}
        </Accordion>
      </section>

      {/* 9 — Closing CTA: ilustrasi Blush langsung di dalam panel tanpa kotak ganda */}
      <section className="mx-auto max-w-6xl px-4 pb-20" data-cta-section="penutup" data-demo-dock-clear>
        <div className="vn-reveal overflow-hidden rounded-xl border border-border bg-card p-6 sm:p-8 md:p-10">
          <div className="grid items-center gap-8 md:grid-cols-[1.2fr_0.8fr]">
            <div className="text-center md:text-left">
              <h2 className="font-display text-2xl font-semibold tracking-tight md:text-4xl">{t.cta.landingTitle}</h2>
              {!signup.closed && <p className="mx-auto mt-3 max-w-[52ch] text-sm leading-relaxed text-muted-foreground md:mx-0 md:text-base">{t.cta.desc}</p>}
              <div className="mt-6 flex flex-col justify-center gap-3 sm:flex-row sm:items-start md:justify-start">
                {signup.closed ? <NotifyMe /> : (
                  <Button asChild size="lg" className="h-11 rounded-lg px-7 font-semibold">
                    <Link href={signup.href}><PhoneCall size={16} className="mr-2" aria-hidden="true" /> {t.cta.primary}</Link>
                  </Button>
                )}
                <DemoStartButton variant="outline" label={t.cta.secondary} />
              </div>
            </div>
            <MarketingDoodle kind="cta" sizes="192px" className="mx-auto w-44 md:w-48" />
          </div>
        </div>
      </section>

      <MarketingFooter />
    </div>
  );
}
