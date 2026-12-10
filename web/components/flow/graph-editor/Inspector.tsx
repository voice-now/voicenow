'use client';

import { BookOpen, Copy, FlaskConical, Trash2 } from 'lucide-react';
import type { LucideIcon } from 'lucide-react';

import { Button } from '@/components/ui/button';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs';
import { Pane, PaneBody, PaneHeader } from '@/components/layout/prototype-workspace';
import type { GraphDoc } from '@/lib/flow/graph-types';
import { useT } from '@/lib/i18n/use-t';

import { EdgeList } from './EdgeList';
import { NodeForm } from './NodeForm';
import type { MappedErrors } from './model';
import type { ChangeDoc, FieldMessages, NodeUpdate, Refuse } from './editor-props';

const TAB_CLASS =
  'rounded-none border-b-2 border-transparent px-0 pb-2 pt-1 text-sm font-medium text-muted-foreground data-[state=active]:border-[hsl(var(--foreground))] data-[state=active]:bg-transparent data-[state=active]:text-[hsl(var(--foreground))] data-[state=active]:shadow-none';

/**
 * The right pane: the node's identity and actions, then the four inspector
 * tabs. General is the per-type form; Edges is the ordered outgoing list that
 * used to sit under the form. Knowledge and Tests are honest empty states -
 * the engine has nothing behind them in this run, so they must not pretend.
 */
export function Inspector({
  doc,
  nodeId,
  tab,
  mapped,
  update,
  messages,
  onTabChange,
  onChangeDoc,
  onRefuse,
  onDuplicate,
  onDelete,
}: {
  doc: GraphDoc;
  nodeId: string;
  tab: string;
  mapped: MappedErrors | null;
  update: NodeUpdate;
  messages: FieldMessages;
  onTabChange: (tab: string) => void;
  onChangeDoc: ChangeDoc;
  onRefuse: Refuse;
  onDuplicate: (id: string) => void;
  onDelete: (id: string) => void;
}) {
  const { t } = useT();
  const g = t.graphEditor;
  const node = doc.nodes[nodeId];
  if (!node) {
    return (
      <Pane label={g.form.noSelection} testId="graph-inspector" className="min-h-0">
        <PaneHeader title={g.form.noSelection} />
        <PaneBody>
          <p className="p-4 text-sm text-muted-foreground">{g.form.noSelectionHint}</p>
        </PaneBody>
      </Pane>
    );
  }

  return (
    <Pane label={g.inspector.label} testId="graph-inspector" className="min-h-0">
      <PaneHeader
        title={
          <span className="flex items-center gap-1.5">
            <span className="truncate">{nodeId}</span>
            <span aria-hidden className="text-muted-foreground">
              {g.inspector.separator}
            </span>
            <span className="truncate text-muted-foreground">{g.nodeTypes[node.type]}</span>
          </span>
        }
        actions={
          <>
            <Button
              type="button"
              variant="ghost"
              size="icon"
              aria-label={g.inspector.duplicate}
              title={g.inspector.duplicate}
              onClick={() => onDuplicate(nodeId)}
            >
              <Copy className="h-4 w-4" aria-hidden />
            </Button>
            <Button
              type="button"
              variant="ghost"
              size="icon"
              className="text-destructive"
              aria-label={g.inspector.remove}
              title={g.inspector.remove}
              onClick={() => onDelete(nodeId)}
            >
              <Trash2 className="h-4 w-4" aria-hidden />
            </Button>
          </>
        }
      />
      <Tabs
        key={nodeId}
        value={tab}
        onValueChange={onTabChange}
        className="flex min-h-0 flex-1 flex-col"
      >
        <TabsList
          aria-label={g.tabs.label}
          className="h-auto w-full shrink-0 justify-start gap-5 rounded-none border-b border-[hsl(var(--border))] bg-transparent px-4 pb-0 pt-1"
        >
          <TabsTrigger value="general" className={TAB_CLASS}>
            {g.tabs.general}
          </TabsTrigger>
          <TabsTrigger value="knowledge" className={TAB_CLASS}>
            {g.tabs.knowledge}
          </TabsTrigger>
          <TabsTrigger value="tests" className={TAB_CLASS}>
            {g.tabs.tests}
          </TabsTrigger>
          <TabsTrigger value="edges" className={TAB_CLASS}>
            {g.tabs.edges}
          </TabsTrigger>
        </TabsList>
        <TabsContent value="general" className="mt-0 min-h-0 flex-1 overflow-y-auto">
          <NodeForm
            doc={doc}
            nodeId={nodeId}
            update={update}
            messages={messages}
            mapped={mapped}
          />
          <p className="px-4 pb-4 text-xs leading-relaxed text-muted-foreground">{g.form.idHint}</p>
        </TabsContent>
        <TabsContent value="knowledge" className="mt-0 min-h-0 flex-1 overflow-y-auto">
          <EmptyCapability
            icon={BookOpen}
            title={g.inspector.knowledge.title}
            body={g.inspector.knowledge.body}
          />
        </TabsContent>
        <TabsContent value="tests" className="mt-0 min-h-0 flex-1 overflow-y-auto">
          <EmptyCapability
            icon={FlaskConical}
            title={g.inspector.tests.title}
            body={g.inspector.tests.body}
          />
        </TabsContent>
        <TabsContent value="edges" className="mt-0 min-h-0 flex-1 overflow-y-auto">
          <EdgeList
            doc={doc}
            nodeId={nodeId}
            mapped={mapped}
            onChangeDoc={onChangeDoc}
            onRefuse={onRefuse}
          />
        </TabsContent>
      </Tabs>
    </Pane>
  );
}

function EmptyCapability({
  icon: Icon,
  title,
  body,
}: {
  icon: LucideIcon;
  title: string;
  body: string;
}) {
  return (
    <div className="flex flex-col items-center gap-2 p-8 text-center" data-testid="graph-empty-capability">
      <span className="grid h-10 w-10 place-items-center rounded-full bg-[hsl(var(--muted))] text-[hsl(var(--muted-foreground))]">
        <Icon className="h-5 w-5" aria-hidden />
      </span>
      <p className="text-sm font-medium">{title}</p>
      <p className="max-w-[34ch] text-xs leading-relaxed text-muted-foreground">{body}</p>
    </div>
  );
}
