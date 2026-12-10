'use client';

import { Info } from 'lucide-react';
import { useRef, useState, type ChangeEvent } from 'react';

import { FieldError } from '@/components/ui/field-error';
import { Label } from '@/components/ui/label';
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover';
import { Textarea } from '@/components/ui/textarea';
import { ToggleGroup, ToggleGroupItem } from '@/components/ui/toggle-group';
import { useT } from '@/lib/i18n/use-t';

import { insertVariable } from './model';

export type MessageMode = 'literal' | 'prompt';

/**
 * The message editor the Say and Prompt agent nodes share: an optional
 * Literal | Prompt control (Say only — the engine has no prompt mode yet), the
 * textarea, and the variable picker that finishes a `{name}` token at the
 * caret. The trigger text and the inserted token both use the single-brace
 * syntax `src/flow/graph/compile.py` substitutes.
 */
export function MessageField({
  id,
  label,
  placeholder,
  text,
  hint,
  errors,
  variables,
  onChange,
  mode,
}: {
  id: string;
  label: string;
  placeholder: string;
  text: string;
  hint: string;
  errors: string[];
  variables: string[];
  onChange: (text: string) => void;
  mode?: { value: MessageMode; onChange: (mode: MessageMode) => void };
}) {
  const { t } = useT();
  const g = t.graphEditor.form;
  const copy = g.say.mode;
  const vars = g.variables;
  const area = useRef<HTMLTextAreaElement>(null);
  const [caret, setCaret] = useState({ start: 0, end: 0 });
  const [open, setOpen] = useState(false);

  const remember = () => {
    const element = area.current;
    if (element) setCaret({ start: element.selectionStart, end: element.selectionEnd });
  };

  const insert = (name: string) => {
    const result = insertVariable(text, name, caret.start, caret.end);
    onChange(result.text);
    setOpen(false);
    setCaret({ start: result.caret, end: result.caret });
    requestAnimationFrame(() => {
      const element = area.current;
      if (!element) return;
      element.focus();
      element.setSelectionRange(result.caret, result.caret);
    });
  };

  const onValueChange = (event: ChangeEvent<HTMLTextAreaElement>) => {
    const element = event.target;
    onChange(element.value);
    // A brace just typed at the end is the picker's cue; it replaces the brace
    // with the full `{name}` token, so nothing is doubled.
    if (
      element.value.length === text.length + 1 &&
      element.value.endsWith('{') &&
      element.selectionStart === element.value.length
    ) {
      setCaret({ start: element.selectionStart, end: element.selectionStart });
      setOpen(true);
    }
  };

  return (
    <div className="space-y-2">
      {mode ? (
        <div className="space-y-1.5">
          <ToggleGroup
            type="single"
            value={mode.value}
            aria-label={copy.label}
            onValueChange={(value) => {
              if (value === 'literal' || value === 'prompt') mode.onChange(value);
            }}
            className="grid w-full grid-cols-2 rounded-lg border border-[hsl(var(--border))] bg-[hsl(var(--muted))] p-1"
          >
            <ToggleGroupItem
              value="literal"
              className="rounded-md px-3 py-1.5 text-sm data-[state=on]:bg-[hsl(var(--card))] data-[state=on]:text-[hsl(var(--foreground))] data-[state=on]:shadow-sm"
            >
              {copy.literal}
            </ToggleGroupItem>
            <ToggleGroupItem
              value="prompt"
              disabled
              className="rounded-md px-3 py-1.5 text-sm disabled:cursor-not-allowed disabled:opacity-100 data-[state=on]:bg-[hsl(var(--card))] data-[state=on]:text-[hsl(var(--muted-foreground))]"
            >
              {copy.prompt}
            </ToggleGroupItem>
          </ToggleGroup>
          <p className="flex items-start gap-1.5 text-xs leading-snug text-[hsl(var(--muted-foreground))]">
            <Info className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden />
            <span>{copy.promptUnavailable}</span>
          </p>
        </div>
      ) : null}
      <Label htmlFor={id}>{label}</Label>
      <Textarea
        ref={area}
        id={id}
        value={text}
        rows={4}
        placeholder={placeholder}
        aria-invalid={errors.length ? true : undefined}
        aria-describedby={
          [`${id}-helper`, errors.length ? `${id}-error-0` : ''].filter(Boolean).join(' ') || undefined
        }
        onChange={onValueChange}
        onSelect={remember}
        onClick={remember}
        onKeyUp={remember}
      />
      {errors.map((message, index) => (
        <FieldError key={`${id}-${index}`} id={`${id}-error-${index}`}>
          {message}
        </FieldError>
      ))}
      <Popover open={open} onOpenChange={setOpen}>
        <PopoverTrigger asChild>
          <button
            id={`${id}-helper`}
            type="button"
            className="rounded-sm text-xs text-[hsl(var(--muted-foreground))] underline-offset-2 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[hsl(var(--ring))] focus-visible:ring-offset-2"
          >
            {vars.trigger}
          </button>
        </PopoverTrigger>
        <PopoverContent align="start" side="top" sideOffset={6} className="w-72 p-3">
          <p className="text-sm font-medium">{vars.title}</p>
          <p className="mt-1 text-xs leading-snug text-[hsl(var(--muted-foreground))]">{vars.hint}</p>
          {variables.length ? (
            <div className="mt-2 flex max-h-56 flex-col gap-0.5 overflow-y-auto">
              {variables.map((name) => (
                <button
                  key={name}
                  type="button"
                  onClick={() => insert(name)}
                  aria-label={vars.insert.replace('{name}', name)}
                  className="flex w-full items-center rounded-sm px-2 py-1.5 text-left font-mono text-sm hover:bg-[hsl(var(--accent))] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[hsl(var(--ring))]"
                >
                  {`{${name}}`}
                </button>
              ))}
            </div>
          ) : (
            <div className="mt-2 rounded-md border border-dashed border-[hsl(var(--border))] p-2 text-xs leading-snug text-[hsl(var(--muted-foreground))]">
              <p>{vars.empty}</p>
              <p className="mt-0.5">{vars.emptyHint}</p>
            </div>
          )}
        </PopoverContent>
      </Popover>
      <p className="text-xs leading-relaxed text-[hsl(var(--muted-foreground))]">{hint}</p>
    </div>
  );
}
