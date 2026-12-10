'use client';

import { Plus, Trash2 } from 'lucide-react';

import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { TIMEOUT_UNITS } from '@/lib/flow/graph-types';
import type { GraphDoc, GraphNode, TimeoutUnit } from '@/lib/flow/graph-types';
import { useT } from '@/lib/i18n/use-t';

import { Field } from './Field';
import { expressionText, expressionValue } from './model';
import type { FieldMessages, NodeUpdate } from './editor-props';

type FormProps = {
  node: GraphNode;
  doc: GraphDoc;
  update: NodeUpdate;
  messages: FieldMessages;
};

/** `update_state`: key + expression rows, applied in order. */
export function UpdateFields({ node, update, messages }: Omit<FormProps, 'doc'>) {
  const { t } = useT();
  const g = t.graphEditor.form.update;
  const rows = node.updates ?? [];
  const setRow = (index: number, patch: { key?: string; expr?: string }) =>
    update((next) => {
      const copy = [...(next.updates ?? [])];
      copy[index] = {
        key: patch.key ?? copy[index].key,
        expr: patch.expr === undefined ? copy[index].expr : expressionValue(patch.expr),
      };
      next.updates = copy;
    });
  return (
    <div className="space-y-3">
      <p className="text-sm font-medium">{g.title}</p>
      <p className="text-xs leading-relaxed text-muted-foreground">{g.hint}</p>
      {rows.map((row, index) => (
        <div key={index} className="flex items-end gap-2">
          <div className="w-2/5 space-y-1">
            <Label htmlFor={`update-key-${index}`}>{g.key}</Label>
            <Input
              id={`update-key-${index}`}
              value={row.key}
              onChange={(event) => setRow(index, { key: event.target.value })}
            />
          </div>
          <div className="min-w-0 flex-1 space-y-1">
            <Label htmlFor={`update-expr-${index}`}>{g.expr}</Label>
            <Input
              id={`update-expr-${index}`}
              value={expressionText(row.expr)}
              onChange={(event) => setRow(index, { expr: event.target.value })}
            />
          </div>
          <Button
            type="button"
            variant="ghost"
            size="icon"
            aria-label={g.remove}
            onClick={() =>
              update((next) => {
                next.updates = (next.updates ?? []).filter((_, item) => item !== index);
              })
            }
          >
            <Trash2 className="h-4 w-4" aria-hidden />
          </Button>
        </div>
      ))}
      {messages('updates').map((message, index) => (
        <p key={index} className="text-sm text-destructive">
          {message}
        </p>
      ))}
      <Button
        type="button"
        variant="outline"
        size="sm"
        onClick={() =>
          update((next) => {
            next.updates = [...(next.updates ?? []), { key: '', expr: '' }];
          })
        }
      >
        <Plus className="h-4 w-4" aria-hidden />
        {g.add}
      </Button>
    </div>
  );
}

/** `on_timeout`: relative duration + target, shared by wait/say/prompt_agent. */
export function TimeoutFields({
  node,
  doc,
  update,
  messages,
  removable = false,
}: FormProps & { removable?: boolean }) {
  const { t } = useT();
  const g = t.graphEditor.form.wait;
  const timeout = node.on_timeout ?? { after: { amount: 1, unit: 'hour' as TimeoutUnit }, target: '' };
  return (
    <div className="space-y-3 rounded-[var(--radius-card)] border border-[hsl(var(--border))] p-3">
      <div className="flex items-center justify-between gap-2">
        <p className="text-sm font-medium">{g.title}</p>
        {removable ? (
          <Button
            type="button"
            variant="ghost"
            size="sm"
            className="text-destructive"
            onClick={() =>
              update((next) => {
                delete next.on_timeout;
              })
            }
          >
            {g.remove}
          </Button>
        ) : null}
      </div>
      <p className="text-xs leading-relaxed text-muted-foreground">{g.hint}</p>
      <div className="grid gap-2 sm:grid-cols-3">
        <Field id="timeout-amount" label={g.amount} errors={messages('on_timeout.after.amount')}>
          <Input
            id="timeout-amount"
            type="number"
            min={1}
            value={timeout.after.amount}
            onChange={(event) =>
              update((next) => {
                next.on_timeout = {
                  after: { ...(next.on_timeout?.after ?? timeout.after), amount: Number(event.target.value) },
                  target: next.on_timeout?.target ?? '',
                };
              })
            }
          />
        </Field>
        <Field id="timeout-unit" label={g.unit} errors={messages('on_timeout.after.unit')}>
          <Select
            value={timeout.after.unit}
            onValueChange={(value) =>
              update((next) => {
                next.on_timeout = {
                  after: { ...(next.on_timeout?.after ?? timeout.after), unit: value as TimeoutUnit },
                  target: next.on_timeout?.target ?? '',
                };
              })
            }
          >
            <SelectTrigger id="timeout-unit">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {TIMEOUT_UNITS.map((unit) => (
                <SelectItem key={unit} value={unit}>
                  {g.units[unit]}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </Field>
        <Field id="timeout-target" label={g.target} errors={messages('on_timeout.target')}>
          <Select
            value={timeout.target}
            onValueChange={(value) =>
              update((next) => {
                next.on_timeout = {
                  after: next.on_timeout?.after ?? timeout.after,
                  target: value,
                };
              })
            }
          >
            <SelectTrigger id="timeout-target">
              <SelectValue placeholder={g.targetPlaceholder} />
            </SelectTrigger>
            <SelectContent>
              {Object.keys(doc.nodes).map((id) => (
                <SelectItem key={id} value={id}>
                  {id}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </Field>
      </div>
    </div>
  );
}

/** `wait`: a pause with a mandatory timer, edited through the same fields. */
export function WaitFields({ node, doc, update, messages }: FormProps) {
  return <TimeoutFields node={node} doc={doc} update={update} messages={messages} />;
}
