'use client';

import Link from 'next/link';
import { Info, OctagonAlert, TriangleAlert } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { useQuota } from '@/lib/queries';
import { useWaStatus } from '@/lib/use-wa-status';
import { planPhase } from '@/lib/plan-status';
import { useT } from '@/lib/i18n/use-t';
import { useFmt } from '@/lib/i18n/use-fmt';
import { cn } from '@/lib/utils';

type Tone = 'info' | 'warn' | 'danger';

/** docs/16 §5/§7: warna tidak pernah sendirian — selalu ikon + label.
    CR-03 — warna dari token semantik (kompatibel dark mode). */
const TONE = {
  info: { box: 'border-border bg-secondary text-foreground', icon: Info, urgent: false },
  warn: { box: 'border-warning-solid/30 bg-warning-soft text-warning', icon: TriangleAlert, urgent: true },
  danger: { box: 'border-destructive/30 bg-destructive/10 text-destructive', icon: OctagonAlert, urgent: true },
} satisfies Record<Tone, { box: string; icon: React.ComponentType<{ className?: string }>; urgent: boolean }>;

/**
 * Satu baris status trial/kuota di atas konten (TRL-04, tabel kondisi docs/05 §TRL-04).
 * Diam total bila: kuota belum dimuat, fetch gagal, field TRL-02 belum ada di API, atau
 * paket berbayar dengan kuota sehat.
 */
export function TrialBanner() {
  const { t, locale } = useT();
  const fmt = useFmt();
  const tb = t.common.trialBanner;
  const { data: q, dataUpdatedAt } = useQuota();
  const { waStatus, reconcileState } = useWaStatus();

  const phase = planPhase(q, dataUpdatedAt);
  if (!q || !phase || phase === 'no_plan') return null;

  const remaining = Math.max(0, q.raw);
  const endsAt = q.trial_ends_at ? new Date(q.trial_ends_at).getTime() : NaN;
  const daysLeft = Number.isNaN(endsAt) ? Infinity : (endsAt - dataUpdatedAt) / 86_400_000;
  const left = q.allocated > 0 ? remaining / q.allocated : 1;

  let view: { tone: Tone; text: string; cta: string; href: string } | null = null;
  if (phase === 'ended') {
    if (q.cutoff) view = { tone: 'danger', text: tb.ended, cta: tb.choosePlan, href: '/billing' };
  } else if (phase === 'paid') {
    if (left <= 0.1) {
      view = { tone: 'warn', text: tb.lowPaid.replace('{credits}', fmt.num(remaining)), cta: tb.topUp, href: '/billing#topup-credits' };
    }
  } else if (phase === 'not_started') {
    // Empty state: trial yang belum mulai dijelaskan kartu paket di sidebar dan langkah
    // terakhir halaman Mulai. Banner hanya untuk masalah nyata: kanal WhatsApp sudah
    // tertaut tetapi aktivasi langganan tertunda.
    view = waStatus === 'logged_in' && reconcileState === 'pending'
      ? { tone: 'info', text: locale === 'en' ? 'WhatsApp is connected, but trial activation is pending. Contact support for help.' : 'WhatsApp terhubung, tetapi aktivasi trial tertunda. Hubungi dukungan untuk bantuan.', cta: locale === 'en' ? 'Contact support' : 'Hubungi dukungan', href: 'mailto:support@voicenow.id' }
      : null;
  } else if (q.cutoff) {
    view = { tone: 'warn', text: tb.exhausted, cta: tb.choosePlan, href: '/billing' };
  } else if (daysLeft <= 2 || left <= 0.2) {
    const trialStatus = tb.status.replace('{credits}', fmt.num(remaining)).replace('{date}', fmt.date(q.trial_ends_at));
    view = { tone: 'warn', text: trialStatus, cta: tb.choosePlan, href: '/billing' };
  }
  // Trial yang masih longgar tidak perlu banner: kartu paket di sidebar menampilkannya.

  if (!view) return null;
  const tone = TONE[view.tone];
  const Icon = tone.icon;

  return (
    <div className={cn('border-b px-4 sm:px-6 lg:px-8 print:hidden', tone.box)} data-testid="trial-banner" data-tone={view.tone}>
      <div className="mx-auto flex max-w-[1600px] flex-wrap items-center gap-x-3 gap-y-2 py-2.5" role="status" aria-live="polite">
        <Icon className="size-4 shrink-0" aria-hidden />
        <p className="min-w-0 flex-1 text-[13px] leading-5">{view.text}</p>
        <Button
          asChild
          size="sm"
          variant={tone.urgent ? 'default' : 'outline'}
          // Teks CTA memakai brand-strong (5.7:1 di atas banner pucat); brand dasar
          // (#13814A) hanya 4.0-4.6:1 di latar ini dan ditandai axe.
          className={cn('h-8', tone.urgent ? '' : 'bg-transparent text-[hsl(var(--brand-strong))]')}
          data-testid="trial-banner-cta"
        >
          <Link href={view.href}>{view.cta}</Link>
        </Button>
      </div>
    </div>
  );
}
