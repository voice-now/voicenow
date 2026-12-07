'use client';

/**
 * Meter kredit D-24 (komponen bersama).
 *
 * Aturan tampil (docs/11 §Sistem kredit terpadu + §Guardrail):
 * - angka kredit tidak pernah berdiri sendiri: selalu disertai setara menit telepon
 *   dan balasan chat ("hingga X menit telepon atau Y balasan chat AI, bebas campur");
 * - `80%` = peringatan (amber), `100%` = kritis (merah) dan AI berhenti;
 * - `ai_paused_quota` adalah keadaan tersendiri: AI berhenti, pesan masuk tetap
 *   tersimpan di Inbox untuk dibalas staf — bukan "layanan mati".
 *
 * Warna memakai token (`--warning-soft`, `--destructive`) supaya tema Operational
 * tetap utuh; tidak ada literal warna baru di sini.
 */

import Link from 'next/link';
import { AlertTriangle, Gauge, MessageSquareText, PhoneCall } from 'lucide-react';
import { cn } from '@/lib/utils';
import { useT } from '@/lib/i18n/use-t';
import { useFmt } from '@/lib/i18n/use-fmt';
import type { Credits } from '@/lib/credits';
import { CREDIT_ALERT_THRESHOLDS, TRIAL_D24, creditsToMinutes, creditsToReplies } from '@/lib/d24';

type MeterProps = {
  credits: Credits;
  /** True before WhatsApp connects when trial quota hasn't started yet (0/0 on backend). */
  pendingTrial?: boolean;
  /** Ringkas = untuk rel dashboard/billing di atas lipatan. */
  compact?: boolean;
  className?: string;
};

/** Dua angka turunan (menit & balasan) dengan ikon, supaya kredit tidak tampil mentah. */
function Equivalents({ credits, className }: { credits: Credits; className?: string }) {
  const { t } = useT();
  const fmt = useFmt();
  const c = t.d24.credits;
  return (
    <dl className={cn('grid grid-cols-2 gap-3', className)}>
      <div className="min-w-0">
        <dt className="flex items-center gap-1.5 text-xs text-muted-foreground">
          <PhoneCall aria-hidden className="size-3.5 shrink-0" />
          {c.minutesLabel}
        </dt>
        <dd className="vn-tnum mt-0.5 text-lg font-semibold leading-tight">
          {fmt.num(credits.minutesLeft)}
        </dd>
      </div>
      <div className="min-w-0">
        <dt className="flex items-center gap-1.5 text-xs text-muted-foreground">
          <MessageSquareText aria-hidden className="size-3.5 shrink-0" />
          {c.repliesLabel}
        </dt>
        <dd className="vn-tnum mt-0.5 text-lg font-semibold leading-tight">
          {fmt.num(credits.repliesLeft)}
        </dd>
      </div>
    </dl>
  );
}

export function CreditMeter({ credits, pendingTrial = false, compact = false, className }: MeterProps) {
  const { t, locale } = useT();
  const fmt = useFmt();
  const c = t.d24.credits;
  const pct = pendingTrial ? 0 : Math.min(100, Math.max(0, credits.usedPercent));
  const totalCredits = pendingTrial ? TRIAL_D24.credits : credits.allocated;
  const remainingCredits = pendingTrial ? TRIAL_D24.credits : credits.remaining;
  const usedCredits = pendingTrial ? 0 : credits.used;
  const minutesLeft = pendingTrial ? creditsToMinutes(TRIAL_D24.credits) : credits.minutesLeft;
  const repliesLeft = pendingTrial ? creditsToReplies(TRIAL_D24.credits) : credits.repliesLeft;
  const displayCredits: Credits = pendingTrial
    ? { ...credits, allocated: totalCredits, remaining: remainingCredits, used: usedCredits, usedPercent: 0, paused: false, minutesLeft, repliesLeft }
    : credits;
  const level = pendingTrial ? 0 : credits.paused ? 100 : pct >= 100 ? 100 : pct >= CREDIT_ALERT_THRESHOLDS[0] ? 80 : 0;
  const barClass = level >= 100 ? 'bg-destructive' : level >= 80 ? 'bg-warning-solid' : 'bg-brand';
  const remainingUnit = pendingTrial
    ? (locale === 'en' ? 'trial credits ready' : 'kredit trial tersedia')
    : c.creditUnit;
  const cycleCaption = pendingTrial
    ? (locale === 'en' ? '7-day trial starts once WhatsApp connects' : 'Mulai 7 hari setelah WhatsApp terhubung')
    : credits.cycleEnd
      ? c.cycleEnds.replace('{date}', fmt.date(credits.cycleEnd))
      : c.cycleNow;

  return (
    <section
      data-testid="credit-meter"
      data-state={pendingTrial ? 'pending_trial' : credits.paused ? 'ai_paused_quota' : level === 100 ? 'exhausted' : level === 80 ? 'warning' : 'ok'}
      aria-labelledby="credit-meter-title"
      className={cn('space-y-3', className)}
    >
      <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1">
        <h2 id="credit-meter-title" className="flex items-center gap-2 text-[15px] font-semibold">
          <Gauge aria-hidden className="size-4 shrink-0 text-primary" />
          {c.title}
        </h2>
        <p className="text-xs text-muted-foreground">{cycleCaption}</p>
      </div>

      {/* Angka utama: kredit + setara menit/balasan dalam satu kalimat manusia. */}
      <div className="flex flex-wrap items-baseline gap-x-2 gap-y-1">
        <p className="vn-tnum text-2xl font-semibold leading-none">{fmt.num(remainingCredits)}</p>
        <p className="text-sm font-medium">{remainingUnit}</p>
        {!pendingTrial && credits.topupRemaining > 0 ? (
          <p className="text-xs text-muted-foreground">
            {c.topupIncluded.replace('{n}', fmt.num(credits.topupRemaining))}
          </p>
        ) : null}
      </div>
      <p className="max-w-[62ch] text-sm leading-relaxed text-muted-foreground" data-testid="credit-usage-phrase">
        {c.usagePhrase
          .replace('{minutes}', fmt.num(minutesLeft))
          .replace('{replies}', fmt.num(repliesLeft))}
      </p>

      <div
        className="h-2 overflow-hidden rounded-full bg-secondary"
        role="progressbar"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={pct}
        aria-label={c.usageAria.replace('{pct}', String(pct))}
      >
        <div className={cn('h-full rounded-full', barClass)} style={{ width: `${pct}%` }} />
      </div>
      <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1 text-xs text-muted-foreground">
        <span>{c.usedNote.replace('{used}', fmt.num(usedCredits)).replace('{total}', fmt.num(totalCredits))}</span>
        <span className="vn-tnum">{c.percentUsed.replace('{pct}', String(pct))}</span>
      </div>

      {!compact ? <Equivalents credits={displayCredits} /> : null}

      {!compact && pendingTrial ? (
        <p className="text-xs text-muted-foreground">
          <Link href="/connect" className="text-primary underline underline-offset-2">
            {locale === 'en'
              ? 'Connect WhatsApp to activate your 7-day trial.'
              : 'Hubungkan WhatsApp untuk mengaktifkan masa uji coba 7 hari.'}
          </Link>
        </p>
      ) : null}

      {credits.concurrency.cap ? (
        <p className="text-xs text-muted-foreground" data-testid="credit-concurrency">
          {c.concurrency
            .replace('{active}', credits.concurrency.active == null ? '—' : fmt.num(credits.concurrency.active))
            .replace('{cap}', fmt.num(credits.concurrency.cap))}
        </p>
      ) : null}
    </section>
  );
}

/**
 * Banner guardrail. Muncul untuk 80% (peringatan) dan 100% (AI berhenti) serta
 * `ai_paused_quota` (keadaan tersendiri yang menjelaskan Inbox tetap menerima pesan).
 */
export function CreditBanner({ credits, onTopup, className }: { credits: Credits; onTopup?: () => void; className?: string }) {
  const { t } = useT();
  const c = t.d24.credits;
  const paused = credits.paused;
  const exhausted = !paused && credits.allocated > 0 && credits.remaining <= 0;
  if (!paused && !exhausted && credits.usedPercent < CREDIT_ALERT_THRESHOLDS[0]) return null;
  const critical = paused || exhausted || credits.usedPercent >= 100;
  const title = paused ? c.pausedTitle : critical ? c.exhaustedTitle : c.warningTitle;
  const body = paused ? c.pausedBody : critical ? c.exhaustedBody : c.warningBody.replace('{minutes}', String(credits.minutesLeft)).replace('{replies}', String(credits.repliesLeft));
  return (
    <div
      role="alert"
      data-testid={paused ? 'credit-banner-paused' : critical ? 'credit-banner-100' : 'credit-banner-80'}
      className={cn(
        'flex flex-wrap items-start gap-x-3 gap-y-2 rounded-xl border px-4 py-3 text-sm',
        critical
          ? 'border-destructive/30 bg-destructive/5 text-foreground'
          : 'border-warning-solid/30 bg-warning-soft text-warning',
        className,
      )}
    >
      <AlertTriangle aria-hidden className={cn('mt-0.5 size-4 shrink-0', critical ? 'text-destructive' : 'text-warning-solid')} />
      <div className="min-w-0 flex-1 space-y-1">
        <p className="font-semibold">{title}</p>
        <p className="max-w-[70ch] leading-relaxed">{body}</p>
      </div>
      {onTopup ? (
        <button
          type="button"
          onClick={onTopup}
          className="inline-flex min-h-11 shrink-0 items-center rounded-md border border-current px-3 text-[13px] font-medium focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[hsl(var(--ring))]"
        >
          {c.topupCta}
        </button>
      ) : null}
    </div>
  );
}

/** Keadaan "belum dapat dimuat" untuk kredit — bukan 0 kredit. */
export function CreditUnavailable({ onRetry, reason, className }: { onRetry?: () => void; reason?: 'unconfigured' | 'auth' | 'network' | 'error'; className?: string }) {
  const { t } = useT();
  const c = t.d24.credits;
  const message = reason === 'unconfigured' ? c.unconfigured : reason === 'auth' ? c.auth : reason === 'network' ? c.network : c.loadFailed;
  return (
    <div role="status" data-testid="credit-unavailable" className={cn('rounded-xl border border-border bg-secondary/60 px-4 py-3 text-sm text-muted-foreground', className)}>
      <p>{message}</p>
      {onRetry && reason !== 'unconfigured' && reason !== 'auth' ? (
        <button type="button" onClick={onRetry} className="mt-2 inline-flex min-h-11 items-center text-[13px] font-medium text-primary underline-offset-2 hover:underline">
          {c.retry}
        </button>
      ) : null}
    </div>
  );
}

/** Skeleton singkat saat kredit dimuat. */
export function CreditSkeleton({ className }: { className?: string }) {
  const { t } = useT();
  return (
    <div role="status" aria-busy="true" className={cn('space-y-3', className)}>
      <p className="text-sm text-muted-foreground">{t.d24.credits.loading}</p>
      <div className="h-2 w-full animate-pulse rounded-full bg-secondary motion-reduce:animate-none" />
    </div>
  );
}
