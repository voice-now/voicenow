'use client';
import * as React from 'react';
import { Check } from 'lucide-react';

type SelectCardProps = {
  selected: boolean;
  onSelect: () => void;
  testId: string;
  icon: React.ReactNode;
  title: string;
  desc?: string;
  children?: React.ReactNode;
  disabled?: boolean;
};

/**
 * Kartu pilihan untuk wizard onboarding (step Vertikal/Kepribadian/Suara).
 * Mobile: baris (ikon kiri). sm+: kolom (ikon atas) — kontrak visual Opsi B.
 */
export default function SelectCard({ selected, onSelect, testId, icon, title, desc, children, disabled }: SelectCardProps) {
  return (
    <button
      type="button"
      data-testid={testId}
      aria-pressed={selected}
      onClick={onSelect}
      disabled={disabled}
      className={`relative rounded-xl border p-4 text-left transition-all flex flex-row items-center gap-4 sm:flex-col sm:items-stretch sm:gap-2 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 disabled:opacity-50 disabled:pointer-events-none ${
        selected
          ? 'border-primary ring-1 ring-primary bg-primary/5 shadow-[0_6px_18px_-8px_rgba(22,163,74,0.35)]'
          : 'border-input hover:border-primary/40 hover:bg-accent/60 hover:-translate-y-0.5 hover:shadow-sm active:translate-y-0 active:scale-[0.99]'
      }`}
    >
      <span
        aria-hidden
        className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-lg transition-colors ${
          selected ? 'bg-primary text-primary-foreground' : 'bg-accent text-accent-foreground'
        }`}
      >
        {icon}
      </span>
      <span className="min-w-0 flex-1 flex flex-col gap-0.5 pr-5 sm:pr-0">
        <span className="text-sm font-semibold text-foreground">{title}</span>
        {desc ? <span className="text-xs text-muted-foreground leading-relaxed">{desc}</span> : null}
        {children}
      </span>
      <span
        aria-hidden
        className={`absolute right-3 top-3 flex h-5 w-5 items-center justify-center rounded-full border transition-all ${
          selected
            ? 'bg-primary text-primary-foreground border-primary opacity-100 scale-100'
            : 'bg-background border-input text-transparent opacity-100 scale-100'
        }`}
      >
        <Check className="h-3 w-3" strokeWidth={3} />
      </span>
    </button>
  );
}
