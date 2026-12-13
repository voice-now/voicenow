'use client';

import Link from 'next/link';
import { ArrowRight, MessageCircle } from 'lucide-react';
import { useT } from '@/lib/i18n/use-t';

/**
 * One calm reminder that the setup is not finished yet. It is a summary above
 * the detailed SetupGuide / WhatsApp status card, never a second status card.
 */
export function FinishSetupReminder({
  kind,
  href,
}: {
  kind: 'setup' | 'connect';
  href: string;
}) {
  const { t } = useT();
  const copy = t.dashboard.finishSetup;
  const body = kind === 'setup' ? copy.setupBody : copy.connectBody;
  const cta = kind === 'setup' ? copy.setupCta : copy.connectCta;

  return (
    <section
      aria-labelledby="finish-setup-title"
      data-testid="finish-setup-reminder"
      className="flex flex-col gap-4 rounded-[var(--radius-card)] border border-[hsl(var(--border))] bg-[hsl(var(--card))] p-4 sm:flex-row sm:items-center sm:justify-between sm:p-5"
    >
      <div className="flex min-w-0 items-start gap-3">
        <span
          aria-hidden
          className="grid h-10 w-10 shrink-0 place-items-center rounded-full bg-accent text-[hsl(var(--primary))]"
        >
          <MessageCircle size={18} />
        </span>
        <div className="min-w-0">
          <h2 id="finish-setup-title" className="text-sm font-semibold text-[hsl(var(--foreground))]">
            {copy.title}
          </h2>
          <p className="mt-1 text-sm leading-relaxed text-[hsl(var(--foreground))]">{body}</p>
        </div>
      </div>
      <Link
        href={href}
        className="inline-flex min-h-11 w-full shrink-0 items-center justify-center gap-2 rounded-lg bg-[hsl(var(--primary))] px-4 text-sm font-medium text-[hsl(var(--primary-foreground))] transition-colors hover:opacity-90 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[hsl(var(--ring))] active:opacity-80 disabled:pointer-events-none disabled:opacity-50 sm:w-auto"
      >
        {cta}
        <ArrowRight size={16} aria-hidden />
      </Link>
    </section>
  );
}
