'use client';

import { FieldError } from '@/components/ui/field-error';
import type { GraphDoc } from '@/lib/flow/graph-types';

import { EndFields, HandoffFields, PromptFields, SayFields, StartFields } from './NodeFields';
import { UpdateFields, WaitFields } from './DataFields';
import { ToolFields } from './ToolFields';
import { collectVariables, nodeLevelMessages } from './model';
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
  const node = doc.nodes[nodeId];
  if (!node) return null;
  const issues = nodeLevelMessages(mapped, nodeId);
  const shared = { node, doc, update, messages, variables: collectVariables(doc) };

  return (
    <div className="space-y-4 p-4">
      {issues.length ? (
        <div className="space-y-1">
          {issues.map((message, index) => (
            <FieldError key={index} id={`node-${nodeId}-error-${index}`}>
              {message}
            </FieldError>
          ))}
        </div>
      ) : null}
      {node.type === 'say' ? <SayFields {...shared} /> : null}
      {node.type === 'prompt_agent' ? <PromptFields {...shared} /> : null}
      {node.type === 'tool' ? <ToolFields {...shared} /> : null}
      {node.type === 'handoff' ? <HandoffFields {...shared} /> : null}
      {node.type === 'update_state' ? <UpdateFields {...shared} /> : null}
      {node.type === 'wait' ? <WaitFields {...shared} /> : null}
      {node.type === 'start' ? <StartFields /> : null}
      {node.type === 'end' ? <EndFields {...shared} /> : null}
    </div>
  );
}
