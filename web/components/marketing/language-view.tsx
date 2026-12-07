'use client';

import { useCallback, useRef, useState } from 'react';
import { Mic } from 'lucide-react';
import { MarketingFooter } from '@/components/marketing/footer';
import { MarketingNavbar } from '@/components/marketing/navbar';
import { DemoStartButton, useDemoStart } from '@/components/marketing/demo-start-button';
import { OMNI_LANGUAGES, type RegionId, type RegionIdWithAll } from '@/lib/omni-languages';
import { useT } from '@/lib/i18n/use-t';

const ORDERED_REGIONS: RegionId[] = [
  'latinAmerica',
  'northAmerica',
  'westernEurope',
  'easternEurope',
  'asiaPacific',
  'india',
  'brazil',
  'korea',
  'japan',
  'china',
  'middleEast',
];

const ALL_TABS: RegionIdWithAll[] = ['all', ...ORDERED_REGIONS];

export function LanguageView() {
  const { t, locale } = useT();
  const [selected, setSelected] = useState<RegionIdWithAll>('all');
  // LANDING-V3-T3: tiap bahasa = mulai demo (konteks language: agen menjawab dalam bahasa penelepon).
  const demo = useDemoStart();
  const pillRefs = useRef<(HTMLButtonElement | null)[]>([]);

  const filtered =
    selected === 'all'
      ? OMNI_LANGUAGES
      : OMNI_LANGUAGES.filter((l) => l.regions.includes(selected as RegionId));

  const handleKeyDown = useCallback(
    (e: React.KeyboardEvent, idx: number) => {
      if (e.key !== 'ArrowRight' && e.key !== 'ArrowLeft') return;
      e.preventDefault();
      const dir = e.key === 'ArrowRight' ? 1 : -1;
      const next = (idx + dir + ALL_TABS.length) % ALL_TABS.length;
      const target = ALL_TABS[next];
      setSelected(target);
      pillRefs.current[next]?.focus();
    },
    []
  );

  const countText = t.languagePage.countLabel.replace('{n}', String(filtered.length));

  return (
    <div className="min-h-screen bg-background">
      <MarketingNavbar />

      {/* hero */}
      <section id="intro" className="max-w-4xl mx-auto px-4 pt-16 pb-12">
        <h1 className="min-w-0 font-display text-[34px] md:text-[52px] tracking-[-0.03em] leading-[1.02] font-bold [overflow-wrap:break-word]">
          {t.languagePage.title}
        </h1>
        <p className="max-w-[62ch] text-lg text-muted-foreground mt-5 leading-relaxed">
          {t.languagePage.subtitle}
        </p>
        <div className="mt-8">
          <DemoStartButton />
        </div>
        {demo.enabled && <p className="mt-3 text-sm text-muted-foreground">{t.languagePage.tryHint}</p>}
      </section>

      {/* sticky filter bar */}
      <div className="sticky top-[56px] z-30 border-y border-border bg-card p-2 sm:p-4">
        <div className="max-w-7xl mx-auto">
          <div
            role="tablist"
            aria-label={t.languagePage.availableTitle}
            className="flex gap-2 overflow-x-auto scrollbar-none"
          >
            {ALL_TABS.map((region, idx) => {
              const isSelected = selected === region;
              const label =
                region === 'all'
                  ? t.languagePage.regionNames.all
                  : t.languagePage.regionNames[region as RegionId];
              return (
                <button
                  key={region}
                  ref={(el) => {
                    pillRefs.current[idx] = el;
                  }}
                  role="tab"
                  aria-selected={isSelected}
                  tabIndex={isSelected ? 0 : -1}
                  onKeyDown={(e) => handleKeyDown(e, idx)}
                  onClick={() => setSelected(region)}
                  className={`shrink-0 rounded-full border px-3.5 py-1.5 text-sm font-medium transition-colors whitespace-nowrap focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring ${
                    isSelected
                      ? 'bg-primary text-primary-foreground border-primary'
                      : 'bg-background text-muted-foreground hover:text-foreground hover:bg-secondary border-border'
                  }`}
                >
                  {label}
                </button>
              );
            })}
          </div>
          <p className="text-xs text-muted-foreground mt-2 sm:mt-3">{countText}</p>
        </div>
      </div>

      {/* available + grid */}
      <div className="max-w-7xl mx-auto px-4">
        <div className="py-6">
          <h2 className="text-lg font-semibold tracking-tight">{t.languagePage.availableTitle}</h2>
          <p className="text-sm text-muted-foreground mt-1">{t.languagePage.availableSubtitle}</p>
        </div>

        <ul className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-px overflow-hidden border-t ring-1 ring-border mb-16">
          {filtered.map((lang) => {
            const displayName = locale === 'en' ? lang.displayNameEn : lang.displayNameId;
            const body = (
              <span className="min-w-0">
                <span className="block truncate font-medium text-sm leading-tight">{displayName}</span>
                <span lang={lang.iso} className="block text-xs text-muted-foreground truncate">{lang.nativeName}</span>
              </span>
            );
            return (
              <li key={lang.slug} id={lang.slug} className="bg-background">
                {demo.enabled ? (
                  <button
                    type="button"
                    disabled={demo.live}
                    onClick={demo.start}
                    aria-label={t.languagePage.tryLabel.replace('{lang}', displayName)}
                    className="flex min-h-16 w-full items-center justify-between gap-3 px-5 py-4 text-left transition-colors hover:bg-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring disabled:cursor-not-allowed disabled:opacity-60 md:px-6"
                  >
                    {body}
                    <span className="inline-flex shrink-0 items-center gap-1.5 text-sm font-medium text-primary">
                      <Mic size={14} aria-hidden="true" /> {t.languagePage.tryShort}
                    </span>
                  </button>
                ) : (
                  <div className="px-5 py-4 md:px-6">{body}</div>
                )}
              </li>
            );
          })}
        </ul>
      </div>

      <MarketingFooter />
    </div>
  );
}

export default LanguageView;
