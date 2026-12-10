'use client';

import { Plus, Trash2 } from 'lucide-react';

import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { CAPTURE_KINDS } from '@/lib/flow/graph-types';
import type { CaptureField, CaptureKind, GraphNode } from '@/lib/flow/graph-types';
import { useT } from '@/lib/i18n/use-t';

import { Field } from './Field';
import type { FieldMessages, NodeUpdate } from './editor-props';

/**
 * The captured-field rows read by the legacy extractor. Only `say` and
 * `prompt_agent` may carry them, so this lives in one place.
 */
export function CaptureRows({
  node,
  update,
  messages,
}: {
  node: GraphNode;
  update: NodeUpdate;
  messages: FieldMessages;
}) {
  const { t } = useT();
  const g = t.graphEditor.form.capture;
  const rows = node.capture ?? [];

  const setRow = (index: number, patch: Partial<CaptureField>) =>
    update((next) => {
      const copy = [...(next.capture ?? [])];
      copy[index] = { ...copy[index], ...patch };
      next.capture = copy;
    });

  const addRow = () =>
    update((next) => {
      next.capture = [...(next.capture ?? []), { key: '', kind: 'text' }];
    });

  const removeRow = (index: number) =>
    update((next) => {
      next.capture = (next.capture ?? []).filter((_, item) => item !== index);
    });

  return (
    <div className="space-y-2">
      <div className="flex items-center justify-between gap-2">
        <p className="text-sm font-medium">{g.title}</p>
        <Button type="button" variant="outline" size="sm" onClick={addRow}>
          <Plus className="h-4 w-4" aria-hidden />
          {g.add}
        </Button>
      </div>
      <p className="text-xs leading-relaxed text-muted-foreground">{g.hint}</p>
      {rows.length === 0 ? <p className="text-sm text-muted-foreground">{g.empty}</p> : null}
      {rows.map((field, index) => (
        <fieldset
          key={`${field.key}-${index}`}
          className="space-y-2 rounded-[var(--radius-card)] border border-[hsl(var(--border))] p-3"
        >
          <legend className="px-1 text-xs text-muted-foreground">
            {g.row.replace('{n}', String(index + 1))}
          </legend>
          <div className="grid gap-2 sm:grid-cols-2">
            <Field id={`capture-key-${index}`} label={g.key} errors={messages(`capture[${index}].key`)}>
              <Input
                id={`capture-key-${index}`}
                value={field.key}
                onChange={(event) => setRow(index, { key: event.target.value })}
              />
            </Field>
            <Field id={`capture-kind-${index}`} label={g.kind} errors={messages(`capture[${index}].kind`)}>
              <Select
                value={field.kind}
                onValueChange={(value) => setRow(index, { kind: value as CaptureKind })}
              >
                <SelectTrigger id={`capture-kind-${index}`}>
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {CAPTURE_KINDS.map((kind) => (
                    <SelectItem key={kind} value={kind}>
                      {g.kinds[kind]}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </Field>
            <Field id={`capture-label-${index}`} label={g.label}>
              <Input
                id={`capture-label-${index}`}
                value={field.label ?? ''}
                onChange={(event) => setRow(index, { label: event.target.value })}
              />
            </Field>
            <Field id={`capture-ask-${index}`} label={g.ask}>
              <Input
                id={`capture-ask-${index}`}
                value={field.ask ?? ''}
                onChange={(event) => setRow(index, { ask: event.target.value })}
              />
            </Field>
          </div>
          <label className="flex items-center gap-2 text-sm">
            <input
              type="checkbox"
              className="h-4 w-4 rounded border-[hsl(var(--border))]"
              checked={Boolean(field.req)}
              onChange={(event) => setRow(index, { req: event.target.checked })}
            />
            {g.required}
          </label>
          {field.kind === 'choice' ? (
            <Field id={`capture-options-${index}`} label={g.options} hint={g.optionsHint} errors={messages(`capture[${index}].options`)}>
              <Input
                id={`capture-options-${index}`}
                value={(field.options ?? []).join(', ')}
                onChange={(event) =>
                  setRow(index, {
                    options: event.target.value
                      .split(',')
                      .map((option) => option.trim())
                      .filter(Boolean),
                  })
                }
              />
            </Field>
          ) : null}
          <Button
            type="button"
            variant="ghost"
            size="sm"
            className="text-destructive"
            onClick={() => removeRow(index)}
          >
            <Trash2 className="h-4 w-4" aria-hidden />
            {g.remove}
          </Button>
        </fieldset>
      ))}
    </div>
  );
}
