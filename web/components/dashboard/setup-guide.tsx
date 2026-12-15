'use client';

import Image from 'next/image';
import Link from 'next/link';
import { useState } from 'react';
import { Check, ChevronDown } from 'lucide-react';
import { useT } from '@/lib/i18n/use-t';
import { useFmt } from '@/lib/i18n/use-fmt';
import { useActivation } from '@/lib/dashboard/use-activation';
import { CONSOLE_ILLUSTRATIONS } from '@/components/vn/console-state';

const onboardingArt = CONSOLE_ILLUSTRATIONS.onboarding;

/**
 * Setup home while the install is still being prepared. One step runs at a
 * time; it is the only primary action on the page.
 */
export function SetupGuide({
  hasDraftAutomations = false,
  reminderPrimary = false,
}: {
  hasDraftAutomations?: boolean;
  /** The dashboard Finish setup reminder owns the one primary action. */
  reminderPrimary?: boolean;
}) {
  const { t, locale } = useT();
  const en = locale === 'en';
  const fmt = useFmt();
  const s = t.dashboard.setup;
  const c = t.dashboard.checklist;
  const a = useActivation();
  const [openKey, setOpenKey] = useState<string | null>(null);
  const expanded = openKey ?? a.current?.key ?? null;
  const fill = (text: string) =>
    text
      .replace('{persona}', a.personaName)
      .replace('{business}', a.businessName)
      .replace('{template}', a.templateId ? t.common.agentTemplate[a.templateId] : '—')
      .replace('{date}', a.qrDeadline ? fmt.date(a.qrDeadline) : '—');

  return (
    <div data-testid="setup-guide">
      <section className="rounded-[var(--radius-card)] border border-border bg-card p-5 sm:p-6">
        <div className="flex items-center justify-between gap-4">
          <div className="min-w-0">
            <h2 className="text-xl font-semibold leading-tight tracking-[-0.015em]">
              {en ? 'Finish setup' : 'Selesaikan penyiapan'}
            </h2>
            <p className="mt-1 text-sm text-muted-foreground">
              {en ? 'Bring your WhatsApp receptionist online.' : 'Aktifkan resepsionis WhatsApp Anda.'}
            </p>
          </div>
          <Image
            src={onboardingArt.src}
            width={onboardingArt.width}
            height={onboardingArt.height}
            alt=""
            unoptimized
            sizes="(min-width: 1024px) 88px, 68px"
            style={{ aspectRatio: `${onboardingArt.width} / ${onboardingArt.height}` }}
            className="h-[76px] w-auto shrink-0 sm:h-[88px]"
          />
        </div>

        <div className="mt-5 flex items-center gap-3">
          <div
            className="h-1.5 flex-1 overflow-hidden rounded-full bg-secondary"
            role="progressbar"
            aria-valuemin={0}
            aria-valuemax={a.summary.total}
            aria-valuenow={a.summary.done}
            aria-label={c.activateTitle}
          >
            <div className="h-full rounded-full bg-primary" style={{ width: `${a.summary.pct}%` }} />
          </div>
          <span className="vn-tnum shrink-0 text-xs text-muted-foreground">
            {s.progress.replace('{done}', String(a.summary.done)).replace('{total}', String(a.summary.total))}
          </span>
        </div>

        <ol className="mt-5 divide-y divide-border border-y border-border">
          {a.steps.map((step) => {
            const isCurrent = step.key === a.current?.key;
            const open = step.key === expanded;
            const textKey = step.labelKey === 'connect' ? 'connect' : step.key;
            const label = (c as unknown as Record<string, string>)[step.labelKey] ?? step.labelKey;
            return (
              <li key={step.key}>
                <button
                  type="button"
                  onClick={() => setOpenKey(open ? '' : step.key)}
                  aria-expanded={open}
                  className="flex w-full items-center gap-3 px-1 py-3 text-left hover:bg-secondary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2"
                >
                  <span
                    aria-hidden
                    className={`grid h-5 w-5 shrink-0 place-items-center rounded-full border ${
                      step.done
                        ? 'border-primary bg-primary text-primary-foreground'
                        : 'border-input'
                    }`}
                  >
                    {step.done ? <Check size={12} /> : null}
                  </span>
                  <span className={`min-w-0 flex-1 text-sm ${isCurrent ? 'font-semibold' : ''}`}>{label}</span>
                  <span className="shrink-0 text-xs text-muted-foreground">
                    {step.done ? c.doneLabel : isCurrent ? c.eta[step.key] : null}
                  </span>
                  <ChevronDown
                    size={16}
                    aria-hidden
                    className={`shrink-0 text-muted-foreground transition-transform motion-reduce:transition-none ${open ? 'rotate-180' : ''}`}
                  />
                </button>
                {open ? (
                  <div className="space-y-3 px-1 pb-4 pl-9">
                    <p className="text-sm text-muted-foreground">{fill(s.sentences[textKey])}</p>
                    <Link
                      href={step.href}
                      className={`inline-flex min-h-10 items-center rounded-lg px-4 text-sm font-medium focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 ${
                        isCurrent && !reminderPrimary
                          ? 'bg-primary text-primary-foreground hover:bg-primary/90'
                          : 'border border-border text-foreground hover:bg-secondary'
                      }`}
                    >
                      {s.ctas[textKey]}
                    </Link>
                  </div>
                ) : null}
              </li>
            );
          })}
        </ol>
        {hasDraftAutomations && (
          <div className="mt-4 flex flex-wrap items-center justify-between gap-2">
            <p className="text-sm font-medium">{t.dashboard.automationReview.title}</p>
            <Link href="/automations" className="text-sm font-medium text-primary hover:underline">
              {t.dashboard.automationReview.cta}
            </Link>
          </div>
        )}
      </section>
    </div>
  );
}
