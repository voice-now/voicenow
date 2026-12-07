import * as React from 'react';
import { Check } from 'lucide-react';
import { cn } from '@/lib/utils';

export type SelectCardProps = {
  selected?: boolean;
  onSelect?: () => void;
  title: React.ReactNode;
  description?: React.ReactNode;
  icon?: React.ReactNode;
  disabled?: boolean;
  className?: string;
};

/** Kartu pilihan docs/16 §5 — native button + aria-pressed, selected =
 *  border primary + tint + centang. Satu pola untuk onboarding (P04) dan
 *  console (P07–P12); varian persona/voice dibangun di slice masing-masing. */
export function SelectCard({ selected, onSelect, title, description, icon, disabled, className }: SelectCardProps) {
  return (
    <button
      type="button"
      aria-pressed={!!selected}
      disabled={disabled}
      onClick={onSelect}
      className={cn(
        'relative flex min-h-[44px] w-full items-start gap-2.5 rounded-lg border border-input bg-card p-3 text-left transition-colors',
        'hover:border-primary/60 hover:bg-accent/40',
        selected && 'border-primary bg-accent text-accent-foreground shadow-[inset_0_0_0_1px_hsl(var(--primary))]',
        className
      )}
    >
      {icon ? (
        <span aria-hidden className={cn('grid size-8 shrink-0 place-items-center rounded-md', selected ? 'bg-primary text-primary-foreground' : 'bg-accent text-accent-foreground')}>
          {icon}
        </span>
      ) : null}
      <span className="min-w-0 flex-1">
        <span className="block pr-6 text-[13px] font-semibold leading-snug">{title}</span>
        {description ? <span className="mt-0.5 block text-xs leading-relaxed opacity-80">{description}</span> : null}
      </span>
      <span
        aria-hidden
        className={cn(
          'absolute right-2.5 top-2.5 grid size-5 shrink-0 place-items-center rounded-full border-[1.5px] transition-colors',
          selected ? 'border-primary bg-primary text-primary-foreground' : 'border-input bg-card text-transparent'
        )}
      >
        <Check className="size-3" strokeWidth={3} />
      </span>
    </button>
  );
}
