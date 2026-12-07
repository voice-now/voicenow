'use client';

import { Button } from '@/components/ui/button';
import { Sheet, SheetContent, SheetHeader, SheetTitle } from '@/components/ui/sheet';
import { StatusBadge, type StatusBadgeVariant } from '@/components/vn/status-badge';
import { useTicketWaIntents, useUpdateTicket, type Ticket } from '@/lib/queries';
import { useT } from '@/lib/i18n/use-t';
import { ticketName, ticketSlots } from '@/components/board/ticket-card';

const STATUS_TONE: Record<string, StatusBadgeVariant> = {
  sent: 'green',
  pending: 'amber',
  failed: 'red',
  unknown: 'gray',
};

/**
 * Detail tiket.
 *
 * Pita kejujuran pengiriman hidup di sini, bukan di kartu: status kirim hanya
 * diketahui per tiket, dan itu butuh satu request. Kata kerjanya sengaja
 * "dikirim", bukan "terkirim" — server hanya tahu apa yang ia serahkan ke
 * gateway, bukan apa yang sampai di ponsel.
 */
export function TicketDrawer({ ticket, onClose }: { ticket: Ticket | null; onClose: () => void }) {
  const { t } = useT();
  const b = t.dashboard.board;
  const update = useUpdateTicket();
  const intents = useTicketWaIntents(ticket ? String(ticket.id) : '');
  const slots = ticket ? ticketSlots(ticket) : {};
  const name = ticket ? ticketName(ticket) || b.untitled : '';

  const entries = Object.entries(slots).filter(([, v]) => v !== null && v !== undefined && String(v).trim() !== '');

  async function setStatus(status: string) {
    if (!ticket) return;
    await update.mutateAsync({ id: ticket.id, payload: { status } });
    onClose();
  }

  return (
    <Sheet open={!!ticket} onOpenChange={(open) => { if (!open) onClose(); }}>
      <SheetContent side="right" className="flex w-full flex-col gap-0 overflow-y-auto p-0 sm:max-w-[480px]">
        <SheetHeader className="border-b px-5 py-4 pr-12 text-left">
          <SheetTitle>{name}</SheetTitle>
        </SheetHeader>
        <div className="flex flex-wrap justify-end gap-2 border-b px-5 py-3">
          <Button variant="outline" onClick={() => setStatus('cancelled')} loading={update.isPending}>
            {b.cancel}
          </Button>
          <Button variant="outline" onClick={() => setStatus('completed')} loading={update.isPending}>
            {b.complete}
          </Button>
          <Button onClick={() => setStatus('confirmed')} loading={update.isPending}>
            {b.confirm}
          </Button>
        </div>
        {ticket ? (
        <div className="space-y-5 px-5 py-4">
          {ticket.status === 'escalated' && ticket.escalation_reason ? (
            <div className="rounded-[var(--radius-card)] border border-[hsl(var(--warning))] bg-[hsl(var(--warning-soft))] p-3 text-sm">
              <p className="font-medium">{b.escalationReason}</p>
              <p className="mt-1 text-[hsl(var(--warning))]">{ticket.escalation_reason}</p>
            </div>
          ) : null}

          {ticket.ai_summary ? (
            <section>
              <h4 className="mb-1 text-sm font-medium">{b.summary}</h4>
              <p className="text-sm text-[hsl(var(--muted-foreground))]">{ticket.ai_summary}</p>
            </section>
          ) : null}

          {entries.length > 0 ? (
            <section>
              <h4 className="mb-2 text-sm font-medium">{b.detail}</h4>
              <dl className="grid grid-cols-[minmax(0,9rem)_minmax(0,1fr)] gap-x-3 gap-y-1 text-sm">
                {entries.map(([k, v]) => (
                  <div key={k} className="contents">
                    <dt className="truncate text-[hsl(var(--muted-foreground))]">{k}</dt>
                    <dd className="min-w-0 break-words">{String(v)}</dd>
                  </div>
                ))}
              </dl>
            </section>
          ) : null}

          <section>
            <h4 className="mb-2 text-sm font-medium">{b.delivery}</h4>
            {intents.isPending ? (
              <p className="text-sm text-[hsl(var(--muted-foreground))]">{b.deliveryLoading}</p>
            ) : intents.isError ? (
              <p className="text-sm text-[hsl(var(--muted-foreground))]">{b.deliveryUnknown}</p>
            ) : (intents.data?.intents ?? []).length === 0 ? (
              <p className="text-sm text-[hsl(var(--muted-foreground))]">{b.deliveryNone}</p>
            ) : (
              <ul className="space-y-2">
                {(intents.data?.intents ?? []).map((it) => (
                  <li key={it.id} className="rounded-[var(--radius-card)] border border-[hsl(var(--border))] p-3 text-sm">
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-medium">{it.action}</span>
                      <StatusBadge variant={STATUS_TONE[it.status] ?? 'gray'}>{b.intentStatus[it.status] ?? it.status}</StatusBadge>
                    </div>
                    <p className="mt-1 break-words text-[hsl(var(--muted-foreground))]">{it.message}</p>
                    {it.detail ? <p className="mt-1 text-xs text-[hsl(var(--muted-foreground))]">{it.detail}</p> : null}
                  </li>
                ))}
              </ul>
            )}
          </section>
        </div>
      ) : null}
      </SheetContent>
    </Sheet>
  );
}
