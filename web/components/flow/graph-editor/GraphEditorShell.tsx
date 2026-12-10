'use client';

import { useMemo, useState } from 'react';
import { toast } from 'sonner';

import { Badge } from '@/components/ui/badge';
import { graphErrorFallback, migrateFlowGraph, parseGraphErrors, saveFlowGraph } from '@/lib/flow/graph-api';
import type { GraphDoc, GraphNode, GraphView, ServerError } from '@/lib/flow/graph-types';
import { apiErrorMessage } from '@/lib/i18n/errors';
import { useT } from '@/lib/i18n/use-t';

import { EditorToolbar } from './EditorToolbar';
import { Inspector } from './Inspector';
import { MigrationBanner } from './MigrationBanner';
import { NodeList } from './NodeList';
import { ProblemsPill } from './ProblemsPill';
import { TemplatePicker } from './TemplatePicker';
import {
  deleteNode,
  duplicateNode,
  emptyGraph,
  flowOrder,
  fromGraph,
  isEmptyGraph,
  mapServerErrors,
  messagesAt,
  patchNode,
  toGraph,
} from './model';
import type { EditorReason } from './model';
import { templateGraph, type TemplateId } from './templates';

function firstEditable(doc: GraphDoc): string {
  return flowOrder(doc).find((id) => doc.nodes[id]?.type !== 'start') ?? 'start_node';
}

/**
 * The whole editor. Data comes in from the page (`GraphView`) and every write
 * is the server's answer: this component never decides that a document is
 * valid, it only lets the tenant attempt the save and puts the refusal next to
 * the field, on the node row, in the toolbar count and in the bottom pill.
 */
export function GraphEditorShell({ initial }: { initial: GraphView }) {
  const { t } = useT();
  const g = t.graphEditor;
  const [state, setState] = useState(() =>
    fromGraph(initial.graph ?? emptyGraph(), initial.graph ? firstEditable(initial.graph) : ''),
  );
  const [source, setSource] = useState(initial.source);
  const [decisions, setDecisions] = useState(initial.needs_human_decision ?? []);
  const [warnings, setWarnings] = useState(initial.warnings ?? []);
  const [errors, setErrors] = useState<ServerError[]>([]);
  // The document that produced the errors: positions are stable, so an edit
  // after a failed save cannot move a message onto a different node.
  const [errorDoc, setErrorDoc] = useState<GraphDoc | null>(null);
  const [lastSave, setLastSave] = useState<'idle' | 'failed' | 'clean'>('idle');
  const [saving, setSaving] = useState(false);
  const [migrating, setMigrating] = useState(false);
  const mapped = useMemo(() => mapServerErrors(errorDoc ?? state.doc, errors), [errorDoc, state.doc, errors]);
  const problems = mapped.total;

  const select = (id: string) => setState((current) => ({ ...current, selected: id }));

  const changeDoc = (doc: GraphDoc) =>
    setState((current) => ({
      doc,
      order: flowOrder(doc),
      selected: current.selected && doc.nodes[current.selected] ? current.selected : '',
    }));

  const update = (mutate: (node: GraphNode) => void) => {
    // `patchNode` clones the document, so a field edit is one immutable change;
    // the functional update keeps two edits in one tick from overwriting.
    setState((current) => {
      if (!current.selected) return current;
      const doc = patchNode(current.doc, current.selected, mutate);
      return { doc, order: flowOrder(doc), selected: current.selected };
    });
  };

  const refuse = (reason: EditorReason) => toast.error(g.reasons[reason] ?? g.reasons.missing);

  const duplicate = (id: string) => {
    const result = duplicateNode(state.doc, id);
    if (!result.id) return;
    changeDoc(result.doc);
    select(result.id);
  };

  const remove = (id: string) => {
    const result = deleteNode(state.doc, id);
    if (!result.ok) {
      refuse(result.reason);
      return;
    }
    changeDoc(result.doc);
    if (state.selected === id) select('');
  };

  const onSave = async () => {
    setSaving(true);
    try {
      const sent = toGraph(state);
      const saved = await saveFlowGraph(sent);
      setState(fromGraph(saved, state.selected));
      setErrors([]);
      setErrorDoc(null);
      setLastSave('clean');
      toast.success(g.saved);
    } catch (error) {
      const parsed = parseGraphErrors(error);
      setErrors(parsed);
      setErrorDoc(toGraph(state));
      setLastSave('failed');
      toast.error(
        parsed.length ? g.validation.failedSave : graphErrorFallback(error, t.common.httpError.generic),
      );
    } finally {
      setSaving(false);
    }
  };

  const onMigrate = async () => {
    setMigrating(true);
    try {
      const result = await migrateFlowGraph(true);
      setState(fromGraph(result.graph, firstEditable(result.graph)));
      setSource(result.source);
      setDecisions(result.needs_human_decision ?? []);
      setWarnings(result.warnings ?? []);
      setErrors([]);
      setErrorDoc(null);
      setLastSave('idle');
      toast.success(result.applied ? g.migration.applied : g.migration.alreadyGraph);
    } catch (error) {
      const parsed = parseGraphErrors(error);
      toast.error(parsed.length ? parsed[0].message : apiErrorMessage(error, t.common.httpError));
    } finally {
      setMigrating(false);
    }
  };

  const onTemplate = (id: TemplateId) => {
    const next = templateGraph(id);
    setState(fromGraph(next, firstEditable(next)));
    setErrors([]);
    setErrorDoc(null);
    setLastSave('idle');
    toast.success(g.templates.picked);
  };

  const messages = (path: string) => messagesAt(mapped, state.selected, path);

  return (
    <div className="flex flex-col gap-4" data-testid="graph-editor">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div className="min-w-0">
          <h2 className="text-lg font-semibold">{g.title}</h2>
          <p className="mt-1 max-w-[70ch] text-sm leading-relaxed text-muted-foreground">{g.subtitle}</p>
        </div>
        <Badge variant="outline">{source === 'graph' ? g.sourceGraph : g.sourceSteps}</Badge>
      </div>

      {source === 'steps' ? (
        <MigrationBanner
          decisions={decisions}
          warnings={warnings}
          applying={migrating}
          onApply={() => void onMigrate()}
        />
      ) : null}

      {isEmptyGraph(state.doc) ? <TemplatePicker onPick={onTemplate} /> : null}

      <div className="grid min-h-0 grid-cols-1 gap-4 xl:min-h-[540px] xl:grid-cols-[minmax(0,1fr)_380px]">
        <div className="relative flex min-h-0 flex-col gap-3">
          <EditorToolbar
            saving={saving}
            problems={problems}
            lastSave={lastSave}
            onSave={() => void onSave()}
          />
          <NodeList
            doc={state.doc}
            order={state.order}
            selected={state.selected}
            mapped={mapped}
            onSelect={select}
            onChangeDoc={changeDoc}
            onRefuse={refuse}
          />
          <div className="pointer-events-none absolute inset-x-0 bottom-0 z-10 flex justify-start p-3">
            <ProblemsPill mapped={mapped} order={state.order} onSelect={select} />
          </div>
        </div>
        <Inspector
          doc={state.doc}
          nodeId={state.selected}
          mapped={mapped}
          update={update}
          messages={messages}
          onChangeDoc={changeDoc}
          onRefuse={refuse}
          onDuplicate={duplicate}
          onDelete={remove}
        />
      </div>
    </div>
  );
}
