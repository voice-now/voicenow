'use client';

import { useMemo, useState } from 'react';
import Link from 'next/link';
import { ToggleGroup, ToggleGroupItem } from '@/components/ui/toggle-group';
import { ArrowRight } from 'lucide-react';
import type { Ticket } from '@/lib/queries';
import { useT } from '@/lib/i18n/use-t';
import { TicketCard } from '@/components/board/ticket-card';

type ColumnKey = 'open' | 'confirmed' | 'done';

const COLUMNS: { key: ColumnKey; statuses: string[] }[] = [
  { key: 'open', statuses: ['open', 'escalated', 'new', 'pending'] },
  { key: 'confirmed', statuses: ['confirmed', 'dikonfirmasi'] },
  { key: 'done', statuses: ['completed', 'done', 'cancelled', 'canceled', 'selesai', 'dibatalkan'] },
];

/**
 * Papan tiket dashboard.
 *
 * Tiga kolom yang sama di desktop dan mobile; di layar sempit kolom dipilih
 * lewat segmented control, bukan ditumpuk dengan scroll horizontal (pola itu
 * menyembunyikan pekerjaan yang menunggu keputusan).
 */
export function TicketBoard({
  tickets,
  loading,
  error,
  onOpen,
  emptyState,
}: {
  tickets: Ticket[];
  loading: boolean;
  error: boolean;
  onOpen: (t: Ticket) => void;
  /** OPS-04 — papan terbit tanpa tiket: empty state beraksi dari pemanggil.
   *  Biarkan kosong untuk mempertahankan kartu contoh 17 Nov di konteks lain. */
  emptyState?: React.ReactNode;
}) {
  const { t } = useT();
  const b = t.dashboard.board;
  const [column, setColumn] = useState<ColumnKey>('open');

  const grouped = useMemo(() => {
    const byStatus = (statuses: string[]) => tickets.filter((tk) => statuses.includes(String(tk.status)));
    const open = byStatus(COLUMNS[0].statuses).sort((a, c) => {
      // Eskalasi selalu di atas: itu satu-satunya yang menunggu manusia.
      const ae = a.status === 'escalated' ? 0 : 1;
      const ce = c.status === 'escalated' ? 0 : 1;
      return ae - ce || Date.parse(a.created_at) - Date.parse(c.created_at);
    });
    return {
      open,
      confirmed: byStatus(COLUMNS[1].statuses),
      done: byStatus(COLUMNS[2].statuses),
    } as Record<ColumnKey, Ticket[]>;
  }, [tickets]);

  const total = tickets.length;

  if (loading) {
    return (
      <div className="grid gap-4 lg:grid-cols-3" aria-busy>
        {COLUMNS.map((c) => (
          <div key={c.key} className="space-y-2">
            <div className="h-5 w-28 rounded bg-[hsl(var(--secondary))]" />
            <div className="h-20 rounded-[var(--radius-card)] bg-[hsl(var(--secondary))]" />
            <div className="h-20 rounded-[var(--radius-card)] bg-[hsl(var(--secondary))]" />
          </div>
        ))}
      </div>
    );
  }

  if (error) {
    return (
      <p role="alert" className="rounded-[var(--radius-card)] border border-[hsl(var(--border))] p-4 text-sm text-[hsl(var(--muted-foreground))]">
        {b.errorBody}
      </p>
    );
  }

  // §6.2 — papan TETAP tiga kolom meski kosong; tiap kolom kosong punya satu kalimat
  // sendiri, jadi tidak ada banner tambahan di atasnya.
  // OPS-04 — kecuali pemanggil memberi emptyState: papan terbit tanpa tiket
  // menampilkan satu empty state beraksi, bukan tiga kolom kosong + kartu contoh.
  if (total === 0 && emptyState) return <>{emptyState}</>;

  const visible: ColumnKey[] = ['open'];
  const label: Record<ColumnKey, string> = {
    open: b.needsDecision,
    confirmed: b.confirmed,
    done: b.done,
  };

  return (
    <div>
      <div className="mb-3 lg:hidden">
        <ToggleGroup
          type="single"
          value={column}
          onValueChange={(value) => { if (value) setColumn(value as ColumnKey); }}
          className="grid grid-cols-3 gap-1 rounded-lg border border-border bg-secondary p-1"
          aria-label="Ticket board"
        >
          {COLUMNS.map((c) => (
            <ToggleGroupItem
              key={c.key}
              value={c.key}
              className="h-9 min-w-0 px-2 text-xs data-[state=on]:bg-card data-[state=on]:shadow-sm"
            >
              <span className="truncate">
                {grouped[c.key].length === 0 ? label[c.key].split(' ')[0] : `${label[c.key]} (${grouped[c.key].length})`}
              </span>
            </ToggleGroupItem>
          ))}
        </ToggleGroup>
      </div>

      <div className="grid gap-4 lg:grid-cols-3">
        {COLUMNS.map((c) => {
          const hiddenOnMobile = c.key !== column;
          return (
            <section
              key={c.key}
              aria-label={label[c.key]}
              className={`${hiddenOnMobile ? 'hidden lg:block' : ''} min-w-0`}
            >
              <h3 className="mb-2 flex items-center justify-between text-sm font-medium text-[hsl(var(--muted-foreground))]">
                <span>{label[c.key]}</span>
                <span>{grouped[c.key].length}</span>
              </h3>
              {grouped[c.key].length === 0 && c.key === 'open' && total === 0 && !loading && !error ? (
                // Empty state 17 Nov: papan belum pernah terisi → satu kartu contoh berlabel
                // jelas, tombol nonaktif; hilang begitu permintaan nyata pertama masuk.
                <div
                  data-testid="board-sample"
                  className="space-y-1 rounded-[var(--radius-card)] border border-dashed border-[hsl(var(--border))] bg-[hsl(var(--card))] p-3"
                >
                  <p className="text-[11px] font-medium text-[hsl(var(--muted-foreground))]">{b.sample.label}</p>
                  <p className="text-sm font-medium">{b.sample.name}</p>
                  <p className="text-xs text-[hsl(var(--muted-foreground))]">{b.sample.meta}</p>
                  <p className="text-sm">{b.sample.body}</p>
                  <button
                    type="button"
                    disabled
                    aria-disabled="true"
                    className="mt-1 min-h-[36px] cursor-not-allowed rounded-md bg-[hsl(var(--primary))] px-3 text-xs font-medium text-[hsl(var(--primary-foreground))] opacity-50"
                  >
                    {b.sample.confirm}
                  </button>
                </div>
              ) : grouped[c.key].length === 0 ? (
                <p className="rounded-[var(--radius-card)] border border-dashed border-[hsl(var(--border))] px-3 py-4 text-xs text-[hsl(var(--muted-foreground))]">
                  {c.key === 'open' ? b.clearColumn : b.emptyColumn}
                </p>
              ) : (
                <ul className="space-y-2">
                  {grouped[c.key].slice(0, 12).map((tk) => (
                    <TicketCard key={tk.id} ticket={tk} onOpen={onOpen} />
                  ))}
                </ul>
              )}
            </section>
          );
        })}
      </div>

      {total > 12 ? (
        <div className="mt-3 text-right">
          <Link
            href="/reservations"
            className="text-sm font-medium text-[hsl(var(--primary))] hover:underline focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[hsl(var(--ring))]"
          >
            {b.viewAll} <ArrowRight size={14} aria-hidden className="inline" />
          </Link>
        </div>
      ) : null}
    </div>
  );
}
