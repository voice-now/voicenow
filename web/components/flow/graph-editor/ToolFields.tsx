'use client';

import { Plus, Trash2 } from 'lucide-react';

import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { useT } from '@/lib/i18n/use-t';

import { Field } from './Field';
import { argumentText, argumentValue } from './model';
import type { FieldMessages, NodeUpdate } from './editor-props';
import type { GraphDoc, GraphNode } from '@/lib/flow/graph-types';

type FormProps = {
  node: GraphNode;
  doc: GraphDoc;
  update: NodeUpdate;
  messages: FieldMessages;
};

/** `tool`: registry name, literal or `$var` arguments, result key, failure policy. */
export function ToolFields({ node, update, messages }: Omit<FormProps, 'doc'>) {
  const { t } = useT();
  const g = t.graphEditor.form.tool;
  const entries = Object.entries(node.arguments ?? {});
  const setEntry = (index: number, key: string, value: unknown) =>
    update((next) => {
      const rows = Object.entries(next.arguments ?? {});
      rows[index] = [key, value];
      next.arguments = Object.fromEntries(rows);
    });
  return (
    <div className="space-y-4">
      <Field id="tool-name" label={g.tool} hint={g.hint} errors={messages('tool')}>
        <Input
          id="tool-name"
          value={node.tool ?? ''}
          placeholder={g.placeholder}
          onChange={(event) =>
            update((next) => {
              next.tool = event.target.value;
            })
          }
        />
      </Field>
      <div className="space-y-2">
        <div className="flex items-center justify-between gap-2">
          <p className="text-sm font-medium">{g.arguments}</p>
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={() =>
              update((next) => {
                const args = { ...(next.arguments ?? {}) };
                let key = 'arg';
                let suffix = 1;
                while (key in args) key = `arg_${suffix++}`;
                next.arguments = { ...args, [key]: '' };
              })
            }
          >
            <Plus className="h-4 w-4" aria-hidden />
            {g.addArgument}
          </Button>
        </div>
        <p className="text-xs leading-relaxed text-muted-foreground">{g.argumentsHint}</p>
        {entries.length === 0 ? <p className="text-sm text-muted-foreground">{g.noArguments}</p> : null}
        {entries.map(([key, value], index) => (
          <div key={`${key}-${index}`} className="flex items-end gap-2">
            <div className="w-2/5 space-y-1">
              <Label htmlFor={`arg-key-${index}`}>{g.argKey}</Label>
              <Input
                id={`arg-key-${index}`}
                value={key}
                onChange={(event) => setEntry(index, event.target.value, value)}
              />
            </div>
            <div className="min-w-0 flex-1 space-y-1">
              <Label htmlFor={`arg-value-${index}`}>{g.argValue}</Label>
              <Input
                id={`arg-value-${index}`}
                value={argumentText(value)}
                onChange={(event) => setEntry(index, key, argumentValue(event.target.value))}
              />
            </div>
            <Button
              type="button"
              variant="ghost"
              size="icon"
              aria-label={g.removeArgument}
              onClick={() =>
                update((next) => {
                  const rows = Object.entries(next.arguments ?? {});
                  next.arguments = Object.fromEntries(rows.filter((_, item) => item !== index));
                })
              }
            >
              <Trash2 className="h-4 w-4" aria-hidden />
            </Button>
          </div>
        ))}
        {messages('arguments').map((message, index) => (
          <p key={index} className="text-sm text-destructive">
            {message}
          </p>
        ))}
      </div>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field id="tool-result-key" label={g.resultKey} errors={messages('result_key')}>
          <Input
            id="tool-result-key"
            value={node.result_key ?? ''}
            placeholder="tool_result"
            onChange={(event) =>
              update((next) => {
                next.result_key = event.target.value;
              })
            }
          />
        </Field>
        <Field id="tool-on-error" label={g.onError} errors={messages('on_error')}>
          <Select
            value={node.on_error ?? 'continue'}
            onValueChange={(value) =>
              update((next) => {
                next.on_error = value === 'stop' ? 'stop' : 'continue';
              })
            }
          >
            <SelectTrigger id="tool-on-error">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="continue">{g.continue}</SelectItem>
              <SelectItem value="stop">{g.stop}</SelectItem>
            </SelectContent>
          </Select>
        </Field>
      </div>
    </div>
  );
}

