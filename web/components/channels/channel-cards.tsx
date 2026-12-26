'use client';

/**
 * Kartu kanal D-24.
 *
 * WhatsApp Cloud API, Messenger (setup manual Meta Page), dan Instagram DM
 * (akun Professional yang tertaut ke Page) aktif. TikTok disiapkan lewat
 * `ChannelAdapter` tetapi **belum bisa diaktifkan** — kartunya ditandai
 * "Segera Hadir", `aria-disabled`, tanpa tombol aksi.
 */

import { Camera, Check, Clock, MessageCircle, Music2 } from 'lucide-react';
import { useT } from '@/lib/i18n/use-t';
import { cn } from '@/lib/utils';

type Soon = { label: string; icon: typeof MessageCircle };

export function ChannelCards({ connected, className }: { connected: boolean; className?: string }) {
  const { t } = useT();
  const c = t.d24.channels;
  const soon: Soon[] = [{ label: c.tiktok, icon: Music2 }];
  return (
    <section aria-labelledby="channel-cards-title" className={cn('space-y-2', className)}>
      <h2 id="channel-cards-title" className="text-[13px] font-semibold">{c.title}</h2>
      <ul className="grid gap-2 sm:grid-cols-2">
        <li
          data-testid="channel-card-whatsapp"
          data-state={connected ? 'connected' : 'ready'}
          className="rounded-xl border border-primary/30 bg-accent/60 p-3"
        >
          <p className="flex items-center gap-2 text-[13px] font-semibold">
            <MessageCircle aria-hidden className="size-4 shrink-0 text-primary" />
            {c.whatsapp}
            {connected ? <Check aria-hidden className="ml-auto size-4 shrink-0 text-primary" /> : null}
          </p>
          <p className="mt-1 text-xs leading-relaxed text-muted-foreground">
            {c.activeNote}
          </p>
        </li>
        <li
          data-testid="channel-card-messenger"
          data-state="ready"
          className="rounded-xl border border-primary/30 bg-accent/60 p-3"
        >
          <p className="flex items-center gap-2 text-[13px] font-semibold">
            <MessageCircle aria-hidden className="size-4 shrink-0 text-primary" />
            {c.messenger}
          </p>
          <p className="mt-1 text-xs leading-relaxed text-muted-foreground">{c.messengerNote}</p>
        </li>
        <li
          data-testid="channel-card-instagram"
          data-state="ready"
          className="rounded-xl border border-primary/30 bg-accent/60 p-3"
        >
          <p className="flex items-center gap-2 text-[13px] font-semibold">
            <Camera aria-hidden className="size-4 shrink-0 text-primary" />
            {c.instagram}
          </p>
          <p className="mt-1 text-xs leading-relaxed text-muted-foreground">{c.instagramNote}</p>
        </li>
        {soon.map((item) => (
          <li
            key={item.label}
            data-testid={`channel-card-${item.label.toLowerCase().replace(/\s+/g, '-')}`}
            aria-disabled="true"
            aria-label={c.soonAria.replace('{name}', item.label)}
            className="rounded-xl border border-dashed border-border bg-secondary/40 p-3 text-muted-foreground"
          >
            <p className="flex flex-wrap items-center gap-2 text-[13px] font-semibold">
              <item.icon aria-hidden className="size-4 shrink-0" />
              {item.label}
              <span className="ml-auto inline-flex items-center gap-1 rounded-full border border-border bg-card px-2 py-0.5 text-[10px] font-semibold">
                <Clock aria-hidden className="size-3" />
                {c.soonTitle}
              </span>
            </p>
            <p className="mt-1 text-xs leading-relaxed">{c.soonNote}</p>
          </li>
        ))}
      </ul>
    </section>
  );
}
