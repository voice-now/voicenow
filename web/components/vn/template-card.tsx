import * as React from 'react';
import { Check } from 'lucide-react';
import { cn } from '@/lib/utils';

export type TemplateCardProps = {
  /** id stabil (bukan label) — sumber data-testid, tidak ikut berubah saat bahasa berganti */
  id: string;
  name: string;
  desc?: string;
  icon: React.ComponentType<{ className?: string }>;
  selected?: boolean;
  tag?: string;
  onSelect?: () => void;
  disabled?: boolean;
  className?: string;
};

/** Kartu template docs/16 §5 — border 2px, hijau + centang saat terpilih. */
export function TemplateCard({ id, name, desc, icon: Icon, selected, tag, onSelect, disabled, className }: TemplateCardProps) {
  return (
    <button
      type="button"
      aria-pressed={selected}
      onClick={onSelect}
      disabled={disabled}
      data-testid={`template-${id}`}
      className={cn(
        'group relative overflow-hidden rounded-xl border-2 bg-card p-0 text-left transition-[border-color,box-shadow] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 disabled:pointer-events-none disabled:opacity-50',
        selected ? 'border-brand' : 'border-border hover:border-brand/40 hover:shadow-md',
        className
      )}
    >
      <div className="flex h-[84px] items-center justify-center bg-accent/40 text-primary">
        <Icon className="size-9" aria-hidden />
      </div>
      <span
        aria-hidden
        className={cn(
          'absolute right-2 top-2 flex size-[22px] items-center justify-center rounded-full bg-brand text-white',
          selected ? 'flex' : 'hidden'
        )}
      >
        <Check className="size-3.5" strokeWidth={3} />
      </span>
      <div className="px-3 pb-3 pt-2.5">
        <p className="text-[13px] font-semibold">{name}</p>
        {desc ? <p className="mt-0.5 text-[11px] leading-[15px] text-muted-foreground">{desc}</p> : null}
        {tag ? (
          <span className="mt-2 inline-flex rounded-full bg-accent px-2 py-0.5 text-[10px] font-bold text-accent-foreground">
            {tag}
          </span>
        ) : null}
      </div>
    </button>
  );
}
