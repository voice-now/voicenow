'use client';
import { cn } from '@/lib/utils';

/**
 * ONB-L1 — Progress bar tunggal (determinate + indeterminate).
 *
 * Kontrak psikologi tunggu (docs/16 + NN/g): persen determinate HANYA saat
 * angkanya nyata (byte terkirim dari browser); durasi tak terukur memakai
 * indeterminate + teks tahap — dilarang mengarang persen.
 * Warna: brand (emerald) sesuai docs/16 v2 — progress adalah salah satu
 * permukaan yang boleh memakai brand.
 */
type ProgressProps = {
  /** 0–100 saat determinate; undefined/null saat durasi tak terukur. */
  value?: number | null;
  /** Label aksesibilitas (role=progressbar tanpa label = pelanggaran a11y). */
  ariaLabel: string;
  className?: string;
};

export function Progress({ value, ariaLabel, className }: ProgressProps) {
  const determinate = typeof value === 'number' && Number.isFinite(value);
  const pct = determinate ? Math.min(100, Math.max(0, Math.round(value as number))) : undefined;
  return (
    <div
      role="progressbar"
      aria-label={ariaLabel}
      {...(determinate ? { 'aria-valuemin': 0, 'aria-valuemax': 100, 'aria-valuenow': pct } : {})}
      className={cn('h-2 w-full overflow-hidden rounded-full bg-muted', className)}
    >
      {determinate ? (
        <div
          className="h-full rounded-full bg-brand transition-[width] duration-300 ease-out"
          style={{ width: `${pct}%` }}
        />
      ) : (
        // Indeterminate: h-2 penuh tanpa track terlihat aneh → segmen 40% menyapu.
        // prefers-reduced-motion: animasi tak terpasang → bar statis + teks tahap
        // tetap menjelaskan status (tidak pernah diam tanpa penjelasan).
        <div className="h-full w-2/5 rounded-full bg-brand motion-safe:animate-progress-indeterminate" />
      )}
    </div>
  );
}
