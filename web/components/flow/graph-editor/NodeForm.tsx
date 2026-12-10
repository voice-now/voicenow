'use client';

import { Badge } from '@/components/ui/badge';
import { useT } from '@/lib/i18n/use-t';
import type { GraphDoc } from '@/lib/flow/graph-types';

import { EndFields, HandoffFields, PromptFields, SayFields, StartFields } from './NodeFields';
import { UpdateFields, WaitFields } from './DataFields';
import { ToolFields } from './ToolFields';
import { nodeMessages } from './model';
import type { FieldMessages, NodeUpdate } from './editor-props';
import type { MappedErrors } from './model';

/**
 * The right pane: one field set per node type. Fields are generated from the
 * version-2 node shape, so a type the form does not know is impossible here -
 * the validator rejects it before it can be stored.
 */
export function NodeForm({
  doc,
  nodeId,
  update,
  messages,
  mapped,
}: {
  doc: GraphDoc;
  nodeId: string;
  update: NodeUpdate;
  messages: FieldMessages;
  mapped: MappedErrors | null;
}) {
  const { t } = useT();
  const g = t.graphEditor.form;
  const node = doc.nodes[nodeId];
  if (!node) return null;
  const issues = nodeMessages(mapped, nodeId);
  const shared = { node, doc, update, messages };

  return (
    <div className="space-y-4 p-4">
      <div className="flex flex-wrap items-center gap-2">
        <code className="rounded bg-[hsl(var(--muted))] px-1.5 py-0.5 text-sm">{nodeId}</code>
        <Badge variant="secondary">{t.graphEditor.nodeTypes[node.type]}</Badge>
        {issues.length ? (
          <Badge variant="destructive">
            {t.graphEditor.validation.count.replace('{n}', String(issues.length))}
          </Badge>
        ) : null}
      </div>
      {issues.length ? (
        <ul className="space-y-1 rounded-[var(--radius-card)] border border-[hsl(var(--destructive))]/40 bg-[hsl(var(--destructive))]/5 p-3 text-sm text-destructive">
          {issues.map((message, index) => (
            <li key={index}>{message}</li>
          ))}
        </ul>
      ) : null}
      {node.type === 'say' ? <SayFields {...shared} /> : null}
      {node.type === 'prompt_agent' ? <PromptFields {...shared} /> : null}
      {node.type === 'tool' ? <ToolFields {...shared} /> : null}
      {node.type === 'handoff' ? <HandoffFields {...shared} /> : null}
      {node.type === 'update_state' ? <UpdateFields {...shared} /> : null}
      {node.type === 'wait' ? <WaitFields {...shared} /> : null}
      {node.type === 'start' ? <StartFields /> : null}
      {node.type === 'end' ? <EndFields {...shared} /> : null}
      <p className="text-xs leading-relaxed text-muted-foreground">{g.idHint}</p>
    </div>
  );
}
