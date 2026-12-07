'use client';

import Image from 'next/image';
import Link from 'next/link';
import { useState } from 'react';
import { Check, ChevronDown, LifeBuoy, Mail, MessageCircle, MessagesSquare } from 'lucide-react';
import { useT } from '@/lib/i18n/use-t';
import { useFmt } from '@/lib/i18n/use-fmt';
import { useActivation } from '@/lib/dashboard/use-activation';
import { SUPPORT_OPEN_EVENT } from '@/lib/support/events';
import { CONSOLE_ILLUSTRATIONS } from '@/components/vn/console-state';

const SUPPORT_WA = 'https://wa.me/6289676949700';
const HELP_ROW =
  'flex min-h-[44px] items-center gap-2 rounded-md px-2 hover:bg-[hsl(var(--secondary))] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[hsl(var(--ring))]';
const onboardingArt = CONSOLE_ILLUSTRATIONS.onboarding;

/**
 * Halaman Mulai — Dashboard selama tenant belum aktif (keputusan pemilik 17 Nov 2026).
 *
 * Satu langkah berjalan = satu tombol hijau; itu satu-satunya aksi utama halaman.
 * Langkah lain bisa dibuka untuk dibaca, tombolnya sekunder. Papan permintaan baru
 * tampil setelah WhatsApp terhubung, jadi pemilik tidak disambut layar penuh nol.
 */
export function SetupGuide({ hasDraftAutomations = false }: { hasDraftAutomations?: boolean }) {
  const { t } = useT();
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
    <div className="grid items-start gap-4 xl:grid-cols-[minmax(0,1fr)_280px]" data-testid="setup-guide">
      <section className="rounded-[var(--radius-card)] border border-[hsl(var(--border))] bg-[hsl(var(--card))] p-5">
        <div className="flex items-center justify-between gap-3 sm:gap-6">
          <div className="min-w-0 break-words">
            <h2 className="vn-page-title">{fill(s.greeting)}</h2>
            <p className="mt-1 text-sm text-[hsl(var(--muted-foreground))]">{fill(s.subtitle)}</p>
          </div>
          <Image
            src={onboardingArt.src}
            width={onboardingArt.width}
            height={onboardingArt.height}
            alt=""
            unoptimized
            sizes="(min-width: 1024px) 80px, 68px"
            style={{ aspectRatio: `${onboardingArt.width} / ${onboardingArt.height}` }}
            className="h-[84px] w-auto shrink-0 sm:h-24 lg:h-[112px]"
          />
        </div>
        <div className="mt-4 flex items-center gap-3">
          <div
            className="h-1.5 flex-1 overflow-hidden rounded-full bg-[hsl(var(--secondary))]"
            role="progressbar"
            aria-valuemin={0}
            aria-valuemax={a.summary.total}
            aria-valuenow={a.summary.done}
            aria-label={c.activateTitle}
          >
            <div className="h-full rounded-full bg-[hsl(var(--primary))]" style={{ width: `${a.summary.pct}%` }} />
          </div>
          <span className="vn-tnum shrink-0 text-xs text-[hsl(var(--muted-foreground))]">
            {s.progress.replace('{done}', String(a.summary.done)).replace('{total}', String(a.summary.total))}
          </span>
        </div>

        <ol className="mt-4 divide-y divide-[hsl(var(--border))] rounded-[var(--radius-card)] border border-[hsl(var(--border))]">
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
                  className="flex w-full items-center gap-3 px-4 py-3 text-left hover:bg-[hsl(var(--secondary))] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-[-2px] focus-visible:outline-[hsl(var(--ring))]"
                >
                  <span
                    aria-hidden
                    className={`grid h-5 w-5 shrink-0 place-items-center rounded-full border ${
                      step.done
                        ? 'border-[hsl(var(--primary))] bg-[hsl(var(--primary))] text-[hsl(var(--primary-foreground))]'
                        : 'border-[hsl(var(--border))]'
                    }`}
                  >
                    {step.done ? <Check size={12} /> : null}
                  </span>
                  <span className={`min-w-0 flex-1 text-sm ${isCurrent ? 'font-semibold' : ''}`}>{label}</span>
                  <span className="shrink-0 text-xs text-[hsl(var(--muted-foreground))]">
                    {step.done ? c.doneLabel : isCurrent ? c.eta[step.key] : null}
                  </span>
                  <ChevronDown
                    size={16}
                    aria-hidden
                    className={`shrink-0 text-[hsl(var(--muted-foreground))] ${open ? 'rotate-180' : ''}`}
                  />
                </button>
                {open ? (
                  <div className="space-y-3 px-4 pb-4 pl-12">
                    <p className="text-sm text-[hsl(var(--muted-foreground))]">{fill(s.sentences[textKey])}</p>
                    <Link
                      href={step.href}
                      className={`inline-flex min-h-[44px] items-center rounded-lg px-4 text-sm font-medium focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[hsl(var(--ring))] ${
                        isCurrent
                          ? 'bg-[hsl(var(--primary))] text-[hsl(var(--primary-foreground))] hover:opacity-90'
                          : 'border border-[hsl(var(--border))] text-[hsl(var(--foreground))] hover:bg-[hsl(var(--secondary))]'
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
          <div className="mt-4 border-t border-border pt-3">
            <p className="text-sm font-medium">{t.dashboard.automationReview.title}</p>
            <Link href="/automations" className="inline-flex min-h-[44px] items-center text-sm font-medium underline">
              {t.dashboard.automationReview.cta}
            </Link>
          </div>
        )}
      </section>

      <aside
        aria-label={s.help.title}
        className="rounded-[var(--radius-card)] border border-[hsl(var(--border))] bg-[hsl(var(--card))] p-4"
      >
        <h2 className="text-sm font-semibold">{s.help.title}</h2>
        <ul className="mt-3 space-y-1 text-sm">
          <li>
            <button
              type="button"
              onClick={() => window.dispatchEvent(new Event(SUPPORT_OPEN_EVENT))}
              className={`${HELP_ROW} w-full text-left`}
            >
              <MessagesSquare size={16} aria-hidden /> {s.help.chat}
            </button>
          </li>
          {[
            { href: SUPPORT_WA, icon: MessageCircle, label: s.help.whatsapp },
            { href: 'mailto:support@voicenow.id', icon: Mail, label: s.help.email },
          ].map((item) => (
            <li key={item.href}>
              <a
                href={item.href}
                target="_blank"
                rel="noopener noreferrer"
                className={HELP_ROW}
              >
                <item.icon size={16} aria-hidden /> {item.label}
              </a>
            </li>
          ))}
          <li>
            <Link href="/help" className={HELP_ROW}>
              <LifeBuoy size={16} aria-hidden /> {s.help.guide}
            </Link>
          </li>
        </ul>
      </aside>
    </div>
  );
}
