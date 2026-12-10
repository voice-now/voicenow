'use client';

import { Plus, Trash2 } from 'lucide-react';
import { useState } from 'react';

import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { Switch } from '@/components/ui/switch';
import { COMPARISON_OPS } from '@/lib/flow/graph-types';
import type { ComparisonOp, Condition } from '@/lib/flow/graph-types';
import { useT } from '@/lib/i18n/use-t';

import { Field } from './Field';
import { buildCondition, expressionText, parseCondition } from './model';
import type { ConditionBuilder } from './model';

/**
 * The small expression builder: a variable picker, five comparisons, and
 * `all_of` / `any_of` / `not`. It writes exactly the JSON the schema expects;
 * anything outside those shapes opens read-only with a deliberate "replace"
 * action instead of being silently rewritten.
 */
export function ConditionEditor({
  condition,
  variables,
  error,
  onApply,
  onCancel,
}: {
  condition: Condition;
  variables: string[];
  error?: string;
  onApply: (condition: Condition) => void;
  onCancel: () => void;
}) {
  const { t } = useT();
  const g = t.graphEditor.edges;
  const [builder, setBuilder] = useState<ConditionBuilder | null>(() => parseCondition(condition));

  if (!builder) {
    return (
      <div className="space-y-2 rounded-[var(--radius-card)] border border-[hsl(var(--border))] p-3">
        <p className="text-sm font-medium">{g.raw}</p>
        <p className="text-xs leading-relaxed text-muted-foreground">{g.rawHint}</p>
        <pre className="max-h-40 overflow-auto rounded bg-[hsl(var(--muted))] p-2 text-xs">
          {JSON.stringify(condition, null, 2)}
        </pre>
        <div className="flex gap-2">
          <Button
            type="button"
            size="sm"
            onClick={() =>
              setBuilder({
                mode: 'expression',
                joiner: 'all_of',
                negate: false,
                rows: [{ variable: '', op: 'eq', value: '' }],
              })
            }
          >
            {g.editAsBuilder}
          </Button>
          <Button type="button" size="sm" variant="ghost" onClick={onCancel}>
            {g.cancel}
          </Button>
        </div>
      </div>
    );
  }

  const setRow = (
    index: number,
    patch: Partial<{ variable: string; op: ComparisonOp; value: string }>,
  ) => {
    setBuilder((current) => {
      if (!current || current.mode !== 'expression') return current;
      const rows = [...current.rows];
      rows[index] = { ...rows[index], ...patch };
      return { ...current, rows };
    });
  };

  const built = builder.mode === 'expression' ? buildCondition(builder) : null;

  return (
    <div className="space-y-3 rounded-[var(--radius-card)] border border-[hsl(var(--border))] p-3">
      <Field id="condition-kind" label={g.condition}>
        <Select
          value={builder.mode}
          onValueChange={(value) => {
            if (value === 'unconditional') setBuilder({ mode: 'unconditional' });
            else if (value === 'llm') setBuilder({ mode: 'llm', sentence: '' });
            else
              setBuilder({
                mode: 'expression',
                joiner: 'all_of',
                negate: false,
                rows: [{ variable: '', op: 'eq', value: '' }],
              });
          }}
        >
          <SelectTrigger id="condition-kind">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="unconditional">{g.unconditional}</SelectItem>
            <SelectItem value="llm">{g.llm}</SelectItem>
            <SelectItem value="expression">{g.expression}</SelectItem>
          </SelectContent>
        </Select>
      </Field>

      {builder.mode === 'llm' ? (
        <Field id="condition-sentence" label={g.sentence}>
          <Input
            id="condition-sentence"
            value={builder.sentence}
            placeholder={g.sentencePlaceholder}
            onChange={(event) => setBuilder({ mode: 'llm', sentence: event.target.value })}
          />
        </Field>
      ) : null}

      {builder.mode === 'unconditional' ? (
        <p className="text-xs leading-relaxed text-muted-foreground">{g.defaultNote}</p>
      ) : null}

      {builder.mode === 'expression' ? (
        <>
          <div className="flex flex-wrap items-end gap-3">
            <Field id="condition-joiner" label={g.joiner} className="w-32">
              <Select
                value={builder.joiner}
                onValueChange={(value) =>
                  setBuilder({
                    ...builder,
                    joiner: value === 'any_of' ? 'any_of' : 'all_of',
                  })
                }
              >
                <SelectTrigger id="condition-joiner">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="all_of">{g.all}</SelectItem>
                  <SelectItem value="any_of">{g.any}</SelectItem>
                </SelectContent>
              </Select>
            </Field>
            <div className="flex items-center gap-2 pb-2">
              <Switch
                id="condition-not"
                checked={builder.negate}
                onCheckedChange={(checked) => setBuilder({ ...builder, negate: checked })}
              />
              <label htmlFor="condition-not" className="text-sm">
                {g.not}
              </label>
            </div>
          </div>
          {builder.rows.map((row, index) => (
            <div key={index} className="flex items-end gap-2">
              <div className="min-w-0 flex-1 space-y-1">
                <label className="text-xs text-muted-foreground" htmlFor={`condition-var-${index}`}>
                  {g.variable}
                </label>
                <Input
                  id={`condition-var-${index}`}
                  list="graph-variables"
                  value={row.variable}
                  placeholder={g.variablePlaceholder}
                  onChange={(event) => setRow(index, { variable: event.target.value })}
                />
              </div>
              <div className="w-28 space-y-1">
                <label className="text-xs text-muted-foreground" htmlFor={`condition-op-${index}`}>
                  {g.operator}
                </label>
                <Select
                  value={row.op}
                  onValueChange={(value) => setRow(index, { op: value as ComparisonOp })}
                >
                  <SelectTrigger id={`condition-op-${index}`}>
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    {COMPARISON_OPS.map((op) => (
                      <SelectItem key={op} value={op}>
                        {g.ops[op]}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
              <div className="w-32 space-y-1">
                <label className="text-xs text-muted-foreground" htmlFor={`condition-value-${index}`}>
                  {g.value}
                </label>
                <Input
                  id={`condition-value-${index}`}
                  value={row.value}
                  placeholder={g.valuePlaceholder}
                  onChange={(event) => setRow(index, { value: event.target.value })}
                />
              </div>
              <Button
                type="button"
                variant="ghost"
                size="icon"
                aria-label={g.removeRow}
                disabled={builder.rows.length === 1}
                onClick={() =>
                  setBuilder({ ...builder, rows: builder.rows.filter((_, item) => item !== index) })
                }
              >
                <Trash2 className="h-4 w-4" aria-hidden />
              </Button>
            </div>
          ))}
          <datalist id="graph-variables">
            {variables.map((variable) => (
              <option key={variable} value={variable} />
            ))}
          </datalist>
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={() =>
              setBuilder({
                ...builder,
                rows: [...builder.rows, { variable: '', op: 'eq', value: '' }],
              })
            }
          >
            <Plus className="h-4 w-4" aria-hidden />
            {g.addRow}
          </Button>
          <p className="text-xs leading-relaxed text-muted-foreground">
            {g.preview}:{' '}
            <code>{built?.type === 'expression' ? expressionText(built.expr) : ''}</code>
          </p>
        </>
      ) : null}

      {error ? <p className="text-sm text-destructive">{error}</p> : null}
      <div className="flex gap-2">
        <Button type="button" size="sm" onClick={() => onApply(buildCondition(builder))}>
          {g.apply}
        </Button>
        <Button type="button" size="sm" variant="ghost" onClick={onCancel}>
          {g.cancel}
        </Button>
      </div>
    </div>
  );
}
