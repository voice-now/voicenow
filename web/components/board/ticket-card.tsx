'use client';

import { AlertTriangle } from 'lucide-react';
import type { Ticket } from '@/lib/queries';
import { useT } from '@/lib/i18n/use-t';

/** Slot bebas bentuk dari backend — dibaca defensif, tidak pernah melempar. */
export function ticketSlots(tk: Ticket): Record<string, unknown> {
  try {
    return JSON.parse(tk.slots_json || '{}') as Record<string, unknown>;
  } catch {
    return {};
  }
}

export function ticketName(tk: Ticket): string {
  const o = ticketSlots(tk);
  return String(o.nama ?? o.name ?? '');
}

/** Umur tiket dalam jam, dari `created_at` — bukan jam browser. */
export function ticketAgeHours(tk: Ticket): number {
  const created = Date.parse(tk.created_at);
  if (Number.isNaN(created)) return 0;
  return Math.max(0, Math.floor((Date.now() - created) / 3_600_000));
}

/**
 * Satu kartu tiket di papan.
 *
 * Tidak ada titik status dekoratif, tidak ada string meta bertitik tengah
 * (Floor 10): umur dan alasan eskalasi dinyatakan sebagai kata.
 */
export function TicketCard({ ticket, onOpen }: { ticket: Ticket; onOpen: (t: Ticket) => void }) {
  const { t } = useT();
  const b = t.dashboard.board;
  const slots = ticketSlots(ticket);
  const name = ticketName(ticket) || b.untitled;
  const meta = [slots.tanggal ?? slots.date, slots.pax ? `${slots.pax} ${b.pax}` : '', slots.malam ? `${slots.malam} ${b.nights}` : '']
    .filter(Boolean)
    .map(String);
  const escalated = ticket.status === 'escalated';
  const age = ticketAgeHours(ticket);

  return (
    <li>
      {/* Bukan antd Button: kartu ini permukaan kustom, dan Button memusatkan
          isinya sehingga teks nama tidak rata kiri. */}
      <button
        type="button"
        onClick={() => onOpen(ticket)}
        data-testid={`board-ticket-${ticket.id}`}
        className="w-full rounded-[var(--radius-card)] border border-[hsl(var(--border))] bg-[hsl(var(--card))] p-3 text-left hover:border-[hsl(var(--primary))] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[hsl(var(--ring))]"
      >
        <span className="flex w-full flex-col gap-1">
          <span className="flex items-start justify-between gap-2">
            <span className="min-w-0 flex-1 truncate text-sm font-medium text-[hsl(var(--foreground))]">{name}</span>
            {escalated ? (
              <span className="inline-flex shrink-0 items-center gap-1 rounded-full bg-[hsl(var(--warning-soft))] px-2 py-0.5 text-[11px] text-[hsl(var(--warning))]">
                <AlertTriangle size={11} aria-hidden />
                {b.escalated}
              </span>
            ) : null}
          </span>
          {meta.length > 0 ? (
            <span className="flex flex-wrap items-center gap-x-2 text-xs text-[hsl(var(--muted-foreground))]">
              {meta.map((m, i) => (
                <span key={`${m}-${i}`}>{m}</span>
              ))}
            </span>
          ) : null}
          <span className="text-[11px] text-[hsl(var(--muted-foreground))]">
            {age < 1 ? b.justNow : age < 24 ? b.ageHours.replace('{n}', String(age)) : b.ageDays.replace('{n}', String(Math.floor(age / 24)))}
          </span>
        </span>
      </button>
    </li>
  );
}
