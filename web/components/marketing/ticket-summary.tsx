'use client';

import { useMarketingSignup } from '@/components/marketing/notify-me';
import { Fragment } from 'react';
import Link from 'next/link';
import { ClipboardCheck } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { useCallCtx } from '@/components/marketing/call-session-provider';
import { useT } from '@/lib/i18n/use-t';

/** Slot dari preview_ticket (server memotong teks dan menjepit jumlah orang). */
type Slots = Record<string, unknown>;

const text = (v: unknown) => (typeof v === 'string' && v.trim() ? v.trim() : null);

/**
 * LANDING-V3-T2 (D-20): ringkasan permintaan seperti yang masuk ke dashboard tim.
 * Dipakai sebagai contoh di section bukti (`sample`) dan sebagai hasil roleplay demo.
 * Status selalu "menunggu konfirmasi tim": agen mencatat, tim yang memutuskan.
 */
export function TicketSummary({ slots, sample = false, nested = false, className = '' }: { slots: Slots; sample?: boolean; nested?: boolean; className?: string }) {
  const { t } = useT();
  const c = t.ticket;
  const business = text(slots.business_name);
  const pax = typeof slots.party_size === 'number' && slots.party_size > 0 ? slots.party_size : null;
  const rows = (
    [
      [c.name, text(slots.customer_name)],
      [c.when, text(slots.when)],
      [c.party, pax ? `${pax} ${c.partyUnit}` : null],
      [c.notes, text(slots.notes)],
    ] as const
  ).filter((r): r is readonly [string, string] => Boolean(r[1]));

  return (
    // nested: di dalam kartu hero/panel widget → bidang berwarna, bukan kartu kedua (Hallmark Floor 4).
    <figure data-testid="ticket-summary" className={`rounded-2xl p-5 text-left ${nested ? 'bg-secondary' : 'border border-border/70 bg-card shadow-sm md:p-6'} ${className}`}>
      <figcaption className="flex items-center justify-between gap-3 text-sm text-muted-foreground">
        <span className="inline-flex min-w-0 items-center gap-2">
          <ClipboardCheck size={16} className="shrink-0 text-primary" aria-hidden="true" />
          <span className="truncate">{business ? c.titleFor.replace('{name}', business) : c.title}</span>
        </span>
        {sample && <span className="shrink-0 rounded-full bg-secondary px-2.5 py-0.5 text-xs text-secondary-foreground">{c.sample}</span>}
      </figcaption>
      <p className="mt-3 break-words font-display text-2xl font-semibold tracking-tight">{text(slots.request)}</p>
      {rows.length > 0 && (
        <dl className="mt-4 grid grid-cols-[auto_minmax(0,1fr)] gap-x-6 gap-y-2 text-[15px]">
          {rows.map(([k, v]) => (
            <Fragment key={k}>
              <dt className="text-muted-foreground">{k}</dt>
              <dd className="min-w-0 break-words font-medium">{v}</dd>
            </Fragment>
          ))}
        </dl>
      )}
      <p className="mt-5 inline-flex rounded-full bg-warning-soft px-3 py-1 text-sm font-medium text-warning">{c.status}</p>
    </figure>
  );
}

/**
 * Setelah panggilan demo selesai: ringkasan roleplay (bila ada) + trial, atau ajakan
 * bicara lagi untuk main peran. `data-cta-section` membedakan klik trial di sini dari
 * tombol hero di PostHog.
 */
export function PostCallCard({ onAgain }: { onAgain: () => void }) {
  const { t } = useT();
  const signup = useMarketingSignup();
  const cs = useCallCtx();
  const slots = cs.ticketPreview?.vertical === 'demo' ? cs.ticketPreview.slots ?? null : null;

  return (
    <div data-testid="post-call" data-cta-section="post_call" className="flex w-full flex-col items-center gap-3 text-center">
      {slots ? (
        <>
          <TicketSummary slots={slots} nested className="w-full" />
          <p className="text-sm text-muted-foreground">{t.postCall.ticketNote}</p>
        </>
      ) : (
        <p className="max-w-[36ch] text-sm text-muted-foreground">{t.postCall.noTicket}</p>
      )}
      <div className="flex w-full flex-col gap-2 sm:flex-row sm:justify-center">
        {/* MIR-03: varian demo-lagi (halaman bahasa) tidak mendorong trial. */}
        {cs.postCallCta !== 'demo-lagi' && (
          <Button asChild className="h-11 rounded-lg px-6 font-semibold">
            <Link href={signup.href}>{signup.label}</Link>
          </Button>
        )}
        <Button type="button" variant="outline" className="h-11 rounded-lg px-6" onClick={onAgain}>
          {t.postCall.again}
        </Button>
      </div>
    </div>
  );
}
