'use client';

import { useMemo, useState } from 'react';
import { Check, ChevronDown } from 'lucide-react';
import { Input } from '@/components/ui/input';
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover';
import { cn } from '@/lib/utils';

export type ModelComboboxProps = {
  id: string;
  value: string;
  options: readonly string[];
  ariaLabel: string;
  placeholder: string;
  searchPlaceholder: string;
  useCustomTemplate: string;
  disabled?: boolean;
  invalid?: boolean;
  fetching?: boolean;
  fetchingLabel?: string;
  onChange: (value: string) => void;
  onOpenMenu?: () => void;
};

/**
 * Clickable model/voice selector built on shadcn Popover so pre-filled values
 * never suppress the rest of the provider list while still allowing custom IDs.
 */
export function ModelCombobox({
  id,
  value,
  options,
  ariaLabel,
  placeholder,
  searchPlaceholder,
  useCustomTemplate,
  disabled = false,
  invalid = false,
  fetching = false,
  fetchingLabel = '',
  onChange,
  onOpenMenu,
}: ModelComboboxProps) {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState('');

  const trimmed = query.trim();
  const filtered = useMemo(() => {
    if (!trimmed) return options;
    const needle = trimmed.toLowerCase();
    return options.filter((entry) => entry.toLowerCase().includes(needle));
  }, [options, trimmed]);
  const showCustom = Boolean(trimmed) && !options.includes(trimmed);

  function handleOpenChange(nextOpen: boolean) {
    setOpen(nextOpen);
    if (nextOpen) {
      setQuery('');
      onOpenMenu?.();
    }
  }

  function selectValue(nextValue: string) {
    onChange(nextValue);
    setOpen(false);
    setQuery('');
  }

  return (
    <Popover open={open} onOpenChange={handleOpenChange}>
      <PopoverTrigger asChild>
        <button
          id={id}
          type="button"
          role="combobox"
          aria-label={ariaLabel}
          aria-expanded={open}
          aria-controls={`${id}-list`}
          aria-invalid={invalid}
          disabled={disabled}
          className={cn(
            'flex h-11 min-w-0 flex-1 items-center justify-between gap-2 rounded-md border border-input bg-background px-3 text-left font-mono text-[13px] tabular-nums',
            'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2',
            'hover:bg-secondary/50 disabled:pointer-events-none disabled:opacity-60',
          )}
        >
          <span className={cn('min-w-0 truncate', !value && 'text-muted-foreground')}>
            {value || placeholder}
          </span>
          <ChevronDown size={15} aria-hidden className="shrink-0 opacity-60" />
        </button>
      </PopoverTrigger>
      <PopoverContent
        id={`${id}-list`}
        align="start"
        className="w-[var(--radix-popover-trigger-width)] min-w-[240px] space-y-2 p-2"
      >
        <Input
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          onKeyDown={(event) => {
            if (event.key !== 'Enter') return;
            event.preventDefault();
            if (showCustom) {
              selectValue(trimmed);
            } else if (filtered[0]) {
              selectValue(filtered[0]);
            }
          }}
          autoComplete="off"
          spellCheck={false}
          maxLength={128}
          className="h-9 font-mono text-xs"
          placeholder={searchPlaceholder}
          aria-label={searchPlaceholder}
        />
        {fetching && fetchingLabel ? (
          <p role="status" className="px-2 py-1 text-xs text-muted-foreground">{fetchingLabel}</p>
        ) : null}
        <div role="listbox" aria-label={ariaLabel} className="max-h-56 space-y-0.5 overflow-y-auto">
          {filtered.map((option) => {
            const selected = value === option;
            return (
              <button
                key={option}
                type="button"
                role="option"
                aria-selected={selected}
                onClick={() => selectValue(option)}
                className={cn(
                  'flex w-full items-center justify-between gap-2 rounded-sm px-2.5 py-2 text-left font-mono text-xs',
                  'hover:bg-accent hover:text-accent-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring',
                  selected && 'bg-accent font-medium text-primary',
                )}
              >
                <span className="min-w-0 truncate">{option}</span>
                <Check size={14} aria-hidden className={selected ? 'shrink-0 opacity-100' : 'shrink-0 opacity-0'} />
              </button>
            );
          })}
          {showCustom ? (
            <button
              type="button"
              onClick={() => selectValue(trimmed)}
              className="flex w-full items-center gap-2 rounded-sm border-t border-border px-2.5 py-2 text-left font-mono text-xs text-primary hover:bg-accent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
            >
              <span className="min-w-0 truncate">{useCustomTemplate.replace('{model}', trimmed)}</span>
            </button>
          ) : null}
        </div>
      </PopoverContent>
    </Popover>
  );
}
