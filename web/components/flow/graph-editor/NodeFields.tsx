'use client';

import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { Switch } from '@/components/ui/switch';
import { Textarea } from '@/components/ui/textarea';
import type { GraphDoc, GraphNode } from '@/lib/flow/graph-types';
import { useT } from '@/lib/i18n/use-t';

import { CaptureRows } from './CaptureRows';
import { Field } from './Field';
import { MessageField } from './MessageField';
import { TimeoutFields } from './DataFields';
import { expressionText, expressionValue } from './model';
import type { FieldMessages, NodeUpdate } from './editor-props';

type FormProps = {
  node: GraphNode;
  doc: GraphDoc;
  update: NodeUpdate;
  messages: FieldMessages;
  variables: string[];
};

/** `say`: what is said, to whom, and whether the customer answers it. */
export function SayFields({ node, doc, update, messages, variables }: FormProps) {
  const { t } = useT();
  const g = t.graphEditor.form.say;
  const text = node.message?.text ?? '';
  const mode = node.message?.mode === 'prompt' ? 'prompt' : 'literal';
  return (
    <div className="space-y-4">
      <MessageField
        id="say-message"
        label={mode === 'prompt' ? g.messagePrompt : g.message}
        hint={mode === 'prompt' ? g.promptHint : g.hint}
        placeholder={mode === 'prompt' ? g.promptPlaceholder : g.placeholder}
        text={text}
        errors={messages('message.text')}
        variables={variables}
        mode={{
          value: mode,
          onChange: (mode) =>
            update((next) => {
              next.message = { mode, text: next.message?.text ?? '' };
            }),
        }}
        onChange={(value) =>
          update((next) => {
            next.message = { mode: next.message?.mode ?? 'literal', text: value };
          })
        }
      />
      <Field id="say-channel" label={g.channel} errors={messages('channel')}>
        <Select
          value={node.channel ?? 'customer'}
          onValueChange={(value) =>
            update((next) => {
              next.channel = value === 'team' ? 'team' : 'customer';
            })
          }
        >
          <SelectTrigger id="say-channel">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="customer">{g.customer}</SelectItem>
            <SelectItem value="team">{g.team}</SelectItem>
          </SelectContent>
        </Select>
      </Field>
      <div className="flex items-center justify-between gap-3">
        <div className="space-y-0.5">
          <Label htmlFor="say-wait">{g.wait}</Label>
          <p className="text-xs text-muted-foreground">{g.waitHint}</p>
        </div>
        <Switch
          id="say-wait"
          checked={Boolean(node.wait_for_user_response)}
          onCheckedChange={(checked) =>
            update((next) => {
              next.wait_for_user_response = checked;
            })
          }
        />
      </div>
      <CaptureRows node={node} update={update} messages={messages} />
      {node.on_timeout ? (
        <TimeoutFields node={node} doc={doc} update={update} messages={messages} removable />
      ) : null}
    </div>
  );
}

/** `prompt_agent`: the extra prompt for this turn and the fields it captures. */
export function PromptFields({ node, doc, update, messages, variables }: FormProps) {
  const { t } = useT();
  const g = t.graphEditor.form.prompt;
  return (
    <div className="space-y-4">
      <MessageField
        id="prompt-additional"
        label={g.prompt}
        hint={g.hint}
        placeholder={g.placeholder}
        text={node.additional_prompt ?? ''}
        errors={messages('additional_prompt')}
        variables={variables}
        onChange={(value) =>
          update((next) => {
            next.additional_prompt = value;
          })
        }
      />
      <CaptureRows node={node} update={update} messages={messages} />
      {node.on_timeout ? (
        <TimeoutFields node={node} doc={doc} update={update} messages={messages} removable />
      ) : null}
    </div>
  );
}

/** `handoff`: why a human is needed and the expression that becomes the summary. */
export function HandoffFields({ node, update, messages }: Omit<FormProps, 'doc'>) {
  const { t } = useT();
  const g = t.graphEditor.form.handoff;
  return (
    <div className="space-y-4">
      <Field id="handoff-reason" label={g.reason} errors={messages('reason')}>
        <Textarea
          id="handoff-reason"
          value={node.reason ?? ''}
          rows={3}
          placeholder={g.reasonPlaceholder}
          onChange={(event) =>
            update((next) => {
              next.reason = event.target.value;
            })
          }
        />
      </Field>
      <Field
        id="handoff-summary"
        label={g.summary}
        hint={g.summaryHint}
        errors={messages('summary_expr')}
      >
        <Input
          id="handoff-summary"
          value={node.summary_expr === undefined ? '' : expressionText(node.summary_expr)}
          onChange={(event) =>
            update((next) => {
              next.summary_expr = expressionValue(event.target.value);
            })
          }
        />
      </Field>
    </div>
  );
}

/** `start`: nothing to fill in, but the node still needs to be explainable. */
export function StartFields() {
  const { t } = useT();
  return <p className="text-sm leading-relaxed text-muted-foreground">{t.graphEditor.form.start.hint}</p>;
}

/** `end`: the outcome the run records when it reaches this node. */
export function EndFields({ node, update, messages }: Omit<FormProps, 'doc'>) {
  const { t } = useT();
  const g = t.graphEditor.form.end;
  return (
    <Field id="end-outcome" label={g.outcome} hint={g.hint} errors={messages('outcome')}>
      <Input
        id="end-outcome"
        value={node.outcome ?? ''}
        placeholder={g.placeholder}
        onChange={(event) =>
          update((next) => {
            next.outcome = event.target.value;
          })
        }
      />
    </Field>
  );
}
