'use client';

import { ArrowDown, ArrowUp, Pencil, Plus, Trash2 } from 'lucide-react';
import { useState } from 'react';

import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import type { Condition, GraphDoc } from '@/lib/flow/graph-types';
import { useT } from '@/lib/i18n/use-t';

import { ConditionEditor } from './ConditionEditor';
import { collectVariables, expressionText, moveEdge, outgoingEdges, removeEdge, setEdgeCondition, setEdgeTarget } from './model';
import { addEdge } from './model';
import type { MappedErrors } from './model';
import type { ChangeDoc, Refuse } from './editor-props';

/**
 * The node's outgoing edges, in evaluation order. A default (unconditional)
 * edge is allowed once and stays last; the model refuses the alternative and
 * the reason is shown instead of quietly reordering.
 */
export function EdgeList({
  doc,
  nodeId,
  mapped,
  onChangeDoc,
  onRefuse,
}: {
  doc: GraphDoc;
  nodeId: string;
  mapped: MappedErrors | null;
  onChangeDoc: ChangeDoc;
  onRefuse: Refuse;
}) {
  const { t } = useT();
  const g = t.graphEditor.edges;
  const [editing, setEditing] = useState<string | null>(null);
  const node = doc.nodes[nodeId];
  if (!node) return null;
  const edges = outgoingEdges(doc, nodeId);
  const variables = collectVariables(doc);
  const edgeIssues = (edgeId: string) =>
    (mapped?.byNode[nodeId] ?? []).filter((item) => item.kind === 'edge' && item.edgeId === edgeId);

  const applyCondition = (edgeId: string, condition: Condition) => {
    const result = setEdgeCondition(doc, edgeId, condition);
    if (!result.ok) {
      onRefuse(result.reason);
      return;
    }
    onChangeDoc(result.doc);
    setEditing(null);
  };

  return (
    <div className="space-y-3 border-t border-[hsl(var(--border))] p-4">
      <div className="flex items-center justify-between gap-2">
        <div>
          <p className="text-sm font-medium">{g.title}</p>
          <p className="text-xs text-muted-foreground">{g.meta.replace('{n}', String(edges.length))}</p>
        </div>
        {node.type === 'end' ? null : (
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={() => {
              const result = addEdge(doc, nodeId);
              if (!result.ok) {
                onRefuse(result.reason);
                return;
              }
              onChangeDoc(result.doc);
              setEditing(result.id);
            }}
          >
            <Plus className="h-4 w-4" aria-hidden />
            {g.add}
          </Button>
        )}
      </div>
      <p className="text-xs leading-relaxed text-muted-foreground">{g.orderHint}</p>
      {node.type === 'end' ? (
        <p className="text-sm text-muted-foreground">{g.endNode}</p>
      ) : null}
      {edges.length === 0 && node.type !== 'end' ? (
        <p className="text-sm text-muted-foreground">{g.empty}</p>
      ) : null}
      {edges.map((entry, index) => {
        const condition = entry.edge.forward_condition;
        const issues = edgeIssues(entry.id);
        return (
          <div
            key={entry.id}
            className="space-y-2 rounded-[var(--radius-card)] border border-[hsl(var(--border))] p-3"
          >
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-xs text-muted-foreground">{index + 1}.</span>
              <Select
                value={entry.edge.target}
                onValueChange={(value) => onChangeDoc(setEdgeTarget(doc, entry.id, value))}
              >
                <SelectTrigger className="w-48" aria-label={g.target}>
                  <SelectValue placeholder={g.target} />
                </SelectTrigger>
                <SelectContent>
                  {Object.keys(doc.nodes)
                    .filter((id) => id !== nodeId)
                    .map((id) => (
                      <SelectItem key={id} value={id}>
                        {id}
                      </SelectItem>
                    ))}
                </SelectContent>
              </Select>
              <Badge variant={condition.type === 'unconditional' ? 'secondary' : 'outline'}>
                {condition.type === 'unconditional' ? g.defaultBadge : g.condition}
              </Badge>
              <span className="min-w-0 flex-1 truncate text-xs text-muted-foreground">
                {condition.type === 'expression'
                  ? expressionText(condition.expr)
                  : condition.type === 'llm'
                    ? condition.sentence
                    : g.defaultBadge}
              </span>
              <Button
                type="button"
                variant="ghost"
                size="icon"
                aria-label={g.up}
                disabled={index === 0}
                onClick={() => {
                  const result = moveEdge(doc, entry.id, -1);
                  if (result.ok) onChangeDoc(result.doc);
                  else onRefuse(result.reason);
                }}
              >
                <ArrowUp className="h-4 w-4" aria-hidden />
              </Button>
              <Button
                type="button"
                variant="ghost"
                size="icon"
                aria-label={g.down}
                disabled={index === edges.length - 1}
                onClick={() => {
                  const result = moveEdge(doc, entry.id, 1);
                  if (result.ok) onChangeDoc(result.doc);
                  else onRefuse(result.reason);
                }}
              >
                <ArrowDown className="h-4 w-4" aria-hidden />
              </Button>
              <Button
                type="button"
                variant="outline"
                size="icon"
                aria-label={g.edit}
                onClick={() => setEditing(editing === entry.id ? null : entry.id)}
              >
                <Pencil className="h-4 w-4" aria-hidden />
              </Button>
              <Button
                type="button"
                variant="ghost"
                size="icon"
                aria-label={g.remove}
                onClick={() => onChangeDoc(removeEdge(doc, entry.id))}
              >
                <Trash2 className="h-4 w-4" aria-hidden />
              </Button>
            </div>
            {issues.map((issue, issueIndex) => (
              <p key={issueIndex} className="text-sm text-destructive">
                {issue.field ? `${issue.field}: ` : ''}
                {issue.message}
              </p>
            ))}
            {editing === entry.id ? (
              <ConditionEditor
                condition={condition}
                variables={variables}
                onApply={(next) => applyCondition(entry.id, next)}
                onCancel={() => setEditing(null)}
              />
            ) : null}
          </div>
        );
      })}
    </div>
  );
}
