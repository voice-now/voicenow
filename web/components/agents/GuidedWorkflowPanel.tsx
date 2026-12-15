'use client';

import { useCallback, useEffect, useMemo, useState } from 'react';
import Link from 'next/link';
import { toast } from 'sonner';
import {
  ArrowDown,
  Bot,
  Check,
  ChevronDown,
  Loader2,
  Plus,
  RefreshCw,
  Save,
  Trash2,
  UserRound,
} from 'lucide-react';

import { Button } from '@/components/ui/button';
import { EmptyState } from '@/components/ui/empty-state';
import { ErrorState } from '@/components/ui/error-state';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Skeleton } from '@/components/ui/skeleton';
import { Textarea } from '@/components/ui/textarea';
import { fetchBlueprint, saveBlueprint } from '@/lib/elevenagents-api';
import type {
  Blueprint,
  BlueprintResponse,
  BlueprintWorkflow,
  BlueprintWorkflowEdge,
  BlueprintWorkflowNode,
  WorkflowNodeType,
} from '@/lib/elevenagents-api';
import { apiErrorMessage } from '@/lib/i18n/errors';
import { useT } from '@/lib/i18n/use-t';

/**
 * Flow steps (fitur 2 — Workflow, Full Guided).
 *
 * Pemilik mengisi tujuan tiap langkah dalam bahasa bisnis; VoiceNow menyusun
 * nodes/edges resmi saat disimpan. Tidak ada editor graf bebas, tidak ada JSON.
 * Diagram di atas bersifat baca-saja; perubahan hanya lewat kartu langkah.
 */

const MAX_NODES = 20;
const MAX_LABEL = 80;
const MAX_INSTRUCTION = 1200;
const MAX_CONDITION = 200;

const FOCUS_RING =
  'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[hsl(var(--ring))] focus-visible:ring-offset-2';

const TYPE_LABEL: Record<WorkflowNodeType, string> = {
  converse: 'Conversation',
  tool: 'Automated action',
  transfer: 'Hand off to staff',
  end: 'Closing',
};

const TYPE_HELP: Record<WorkflowNodeType, string> = {
  converse: 'The agent asks what the customer needs.',
  tool: 'The agent runs an action such as recording a request.',
  transfer: 'Hand off the conversation to staff and end the flow.',
  end: 'End the conversation politely.',
};

type RouteDraft = { condition: string; target: string };

type StepDraft = {
  key: string;
  node_id: string;
  type: WorkflowNodeType;
  label: string;
  instruction: string;
  tool_kind: string;
  routes: RouteDraft[];
};

let uid = 0;
function nextKey(): string {
  uid += 1;
  return `step-${Date.now()}-${uid}`;
}

function slug(value: string, fallback = 'langkah'): string {
  const out = value
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '_')
    .replace(/^_+|_+$/g, '')
    .slice(0, 40);
  return out || fallback;
}

function uniqueNodeId(base: string, used: Set<string>): string {
  let candidate = base;
  let n = 2;
  while (used.has(candidate)) {
    candidate = `${base.slice(0, 37)}_${n}`;
    n += 1;
  }
  used.add(candidate);
  return candidate;
}

function emptyStep(index: number): StepDraft {
  return {
    key: nextKey(),
    node_id: `langkah_${index + 1}`,
    type: 'converse',
    label: '',
    instruction: '',
    tool_kind: 'handoff',
    routes: [],
  };
}

function toDrafts(workflow: BlueprintWorkflow | undefined): StepDraft[] {
  const nodes = workflow?.nodes ?? [];
  const edges = workflow?.edges ?? [];
  return nodes.map((node) => {
    const outgoing = edges.filter(
      (edge) => (edge.source || edge.source_node_id) === node.node_id,
    );
    const routes = outgoing.map((edge) => ({
      condition: edge.condition ?? '',
      target: edge.target || edge.target_node_id || '',
    }));
    return {
      key: nextKey(),
      node_id: node.node_id,
      type: node.type,
      label: node.label ?? '',
      instruction: node.instruction ?? '',
      tool_kind: node.tool_kind || 'handoff',
      routes,
    } satisfies StepDraft;
  });
}

function primaryTarget(step: StepDraft): string {
  return step.routes[0]?.target ?? '';
}

function branchRoutes(step: StepDraft): RouteDraft[] {
  return step.routes.slice(1);
}

function buildWorkflow(steps: StepDraft[]): BlueprintWorkflow {
  const used = new Set<string>();
  const ids = steps.map((step, index) => {
    const base = slug(step.label || `langkah_${index + 1}`, `langkah_${index + 1}`);
    return uniqueNodeId(base, used);
  });

  const nodes: BlueprintWorkflowNode[] = steps.map((step, index) => {
    const node: BlueprintWorkflowNode = {
      node_id: ids[index],
      type: step.type,
      label: step.label.trim(),
      instruction: step.instruction.trim(),
    };
    if (step.type === 'tool') node.tool_kind = step.tool_kind || 'note';
    if (step.type === 'transfer') node.transfer_to = 'staff';
    return node;
  });

  const endIndex = steps.findIndex((step) => step.type === 'end');
  const endId = endIndex >= 0 ? ids[endIndex] : uniqueNodeId('selesai', used);
  if (endIndex < 0) {
    nodes.push({
      node_id: endId,
      type: 'end',
      label: 'End the conversation',
      instruction: 'Thank the customer and end the conversation politely.',
    });
  }

  const edges: BlueprintWorkflowEdge[] = [];
  steps.forEach((step, index) => {
    if (step.type === 'end') return;
    if (step.type === 'transfer') {
      const kept = step.routes.filter((route) => route.target);
      if (kept.length) {
        for (const route of kept) {
          edges.push({ source: ids[index], target: route.target, condition: route.condition.trim() });
        }
      } else if (endId !== ids[index]) {
        edges.push({ source: ids[index], target: endId, condition: '' });
      }
      return;
    }
    const targets = step.routes
      .map((route) => ({ condition: route.condition.trim(), target: route.target }))
      .filter((route) => route.target);
    if (!targets.length) {
      const fallback = steps[index + 1] ? ids[index + 1] : endId;
      edges.push({ source: ids[index], target: fallback, condition: '' });
      return;
    }
    for (const route of targets) {
      edges.push({ source: ids[index], target: route.target, condition: route.condition });
    }
  });

  return { nodes, edges, prevent_subagent_loops: true };
}

function validate(steps: StepDraft[]): string | null {
  if (steps.length < 2) return 'Add at least two steps.';
  if (steps.length > MAX_NODES) return `A flow can have up to ${MAX_NODES} steps.`;
  if (steps[0]?.type !== 'converse') return 'Start the flow with a conversation step.';
  if (!steps.some((step) => step.type === 'end')) return 'Add a closing step.';
  for (const step of steps) {
    if (!step.label.trim()) return 'Give each step a name.';
    if (step.label.trim().length > MAX_LABEL) return `Use up to ${MAX_LABEL} characters for each step name.`;
    if (step.instruction.length > MAX_INSTRUCTION) return 'Shorten the step instructions.';
    for (const route of branchRoutes(step)) {
      if (!route.condition.trim()) return 'Enter a condition for every branch.';
      if (!route.target) return 'Choose a destination for every branch.';
      if (route.condition.length > MAX_CONDITION) return 'Shorten the branch condition.';
    }
  }
  return null;
}

function FlowPreview({ steps }: { steps: StepDraft[] }) {
  const safe = steps.filter((step) => step.label.trim());
  if (!safe.length) {
    return <p className="text-xs text-muted-foreground">Add a step to see the diagram.</p>;
  }
  return (
    <ol className="flex flex-col items-stretch gap-1.5" aria-label="Read-only flow diagram">
      {safe.map((step, index) => (
        <li key={step.key} className="flex flex-col items-stretch">
          <div className="flex items-start gap-2 rounded-[10px] border border-[hsl(var(--border))] bg-[hsl(var(--secondary))] px-3 py-2">
            <span className="mt-0.5 inline-flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-card text-[11px] font-semibold tabular-nums text-muted-foreground">
              {index + 1}
            </span>
            <div className="min-w-0 flex-1">
              <p className="truncate text-sm font-medium text-foreground">{step.label.trim()}</p>
              <p className="text-[11px] text-muted-foreground">{TYPE_LABEL[step.type]}</p>
              {branchRoutes(step).length ? (
                <ul className="mt-1 space-y-0.5">
                  {branchRoutes(step).map((route, routeIndex) => (
                    <li key={`${step.key}-branch-${routeIndex}`} className="text-[11px] text-muted-foreground">
                      If {route.condition.trim() || '…'} → {steps.find((item) => item.node_id === route.target)?.label || '…'}
                    </li>
                  ))}
                </ul>
              ) : null}
            </div>
            {step.type === 'transfer' ? <UserRound className="h-4 w-4 text-muted-foreground" aria-hidden /> : null}
            {step.type === 'tool' ? <Bot className="h-4 w-4 text-muted-foreground" aria-hidden /> : null}
          </div>
          {index < safe.length - 1 ? (
            <ArrowDown className="mx-auto my-0.5 h-3.5 w-3.5 text-[hsl(var(--muted-foreground))]" aria-hidden />
          ) : null}
        </li>
      ))}
    </ol>
  );
}

export function GuidedWorkflowPanel() {
  const { t } = useT();
  const [data, setData] = useState<BlueprintResponse | null>(null);
  const [steps, setSteps] = useState<StepDraft[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [dirty, setDirty] = useState(false);
  const [open, setOpen] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const response = await fetchBlueprint();
      setData(response);
      setSteps(toDrafts(response.blueprint?.workflow));
      setDirty(false);
    } catch (err) {
      setError(apiErrorMessage(err, t.common.httpError));
    } finally {
      setLoading(false);
    }
  }, [t.common.httpError]);

  useEffect(() => {
    void load();
  }, [load]);

  const blueprint = data?.blueprint ?? null;

  const update = useCallback((key: string, patch: Partial<StepDraft>) => {
    setSteps((current) => current.map((step) => (step.key === key ? { ...step, ...patch } : step)));
    setDirty(true);
  }, []);

  const addStep = useCallback(() => {
    setSteps((current) => {
      if (current.length >= MAX_NODES) return current;
      const draft = emptyStep(current.length);
      setOpen(draft.key);
      return [...current, draft];
    });
    setDirty(true);
  }, []);

  const removeStep = useCallback((key: string) => {
    setSteps((current) => current.filter((step) => step.key !== key));
    setDirty(true);
  }, []);

  const save = useCallback(async () => {
    if (!blueprint) return;
    const problem = validate(steps);
    if (problem) {
      toast.error(problem);
      return;
    }
    setSaving(true);
    try {
      const workflow = buildWorkflow(steps);
      const next: Blueprint = { ...blueprint, workflow };
      const response = await saveBlueprint(next);
      setSteps(toDrafts(response.blueprint.workflow));
      setData((current) => (current ? { ...current, blueprint: response.blueprint } : current));
      setDirty(false);
      toast.success('Flow steps saved to the draft.');
    } catch (err) {
      toast.error(apiErrorMessage(err, t.common.httpError));
    } finally {
      setSaving(false);
    }
  }, [blueprint, steps, t.common.httpError]);

  const targets = useMemo(
    () =>
      steps
        .filter((step) => step.type !== 'end')
        .map((step) => ({ node_id: step.node_id, label: step.label || 'Untitled step' })),
    [steps],
  );

  if (loading) {
    return (
      <div className="space-y-2" data-testid="alur-langkah-loading">
        <Skeleton className="h-9 w-48" />
        <Skeleton className="h-24 w-full" />
        <Skeleton className="h-24 w-full" />
      </div>
    );
  }

  if (error) {
    return <ErrorState message={error} onRetry={() => void load()} />;
  }

  if (!blueprint) {
    return (
      <EmptyState
        icon={Bot}
        title="No flow yet"
        description="Apply a template to get a starting flow you can edit."
        action={
          <Button asChild>
            <Link href="/agents/galeri">Choose a template</Link>
          </Button>
        }
      />
    );
  }

  return (
    <div className="flex flex-col gap-4" data-testid="alur-langkah-panel">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 className="text-base font-semibold text-foreground">Flow steps</h2>
          <p className="mt-0.5 max-w-2xl text-xs leading-relaxed text-muted-foreground">
            Define what the agent does at each step, from the greeting to the closing.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <span className={`vn-chip ${dirty ? '' : 'text-[hsl(var(--muted-foreground))]'}`}>
            {dirty ? 'Unsaved' : 'Saved'}
          </span>
          <Button variant="outline" size="sm" onClick={() => void load()} disabled={saving} className={FOCUS_RING}>
            <RefreshCw className="mr-1.5 h-3.5 w-3.5" aria-hidden />
            Reload
          </Button>
          <Button size="sm" onClick={() => void save()} disabled={saving || !dirty} className={FOCUS_RING}>
            {saving ? <Loader2 className="mr-1.5 h-3.5 w-3.5 animate-spin" aria-hidden /> : <Save className="mr-1.5 h-3.5 w-3.5" aria-hidden />}
            Save steps
          </Button>
        </div>
      </div>

      <div className="grid gap-4 lg:grid-cols-[minmax(0,340px)_minmax(0,1fr)]">
        <section aria-labelledby="alur-preview-heading" className="rounded-[12px] border border-[hsl(var(--border))] bg-card p-3">
          <h3 id="alur-preview-heading" className="text-xs font-semibold text-foreground">
            Flow diagram
          </h3>
          <p className="mt-0.5 text-[11px] text-muted-foreground">Use the step cards to edit the flow.</p>
          <div className="mt-2">
            <FlowPreview steps={steps} />
          </div>
        </section>

        <section aria-labelledby="alur-langkah-heading" className="flex flex-col gap-2">
          <div className="flex items-center justify-between">
            <h3 id="alur-langkah-heading" className="text-xs font-semibold text-foreground">
              Steps ({steps.length})
            </h3>
            <Button variant="outline" size="sm" onClick={addStep} disabled={steps.length >= MAX_NODES} className={FOCUS_RING}>
              <Plus className="mr-1.5 h-3.5 w-3.5" aria-hidden />
              Add step
            </Button>
          </div>

          {steps.map((step, index) => {
            const expanded = open === step.key;
            return (
              <article key={step.key} className="rounded-[10px] border border-[hsl(var(--border))] bg-card">
                <button
                  type="button"
                  onClick={() => setOpen(expanded ? null : step.key)}
                  aria-expanded={expanded}
                  className={`flex w-full items-start gap-3 rounded-[10px] p-3 text-left ${FOCUS_RING}`}
                >
                  <span className="mt-0.5 inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-[hsl(var(--secondary))] text-[11px] font-semibold tabular-nums">
                    {index + 1}
                  </span>
                  <span className="min-w-0 flex-1">
                    <span className="block truncate text-sm font-medium text-foreground">
                      {step.label.trim() || 'Untitled step'}
                    </span>
                    <span className="mt-0.5 block text-[11px] text-muted-foreground">
                      {TYPE_LABEL[step.type]}
                      {step.type !== 'end' && step.type !== 'transfer'
                        ? ` · ${primaryTarget(step) ? `go to ${targets.find((item) => item.node_id === primaryTarget(step))?.label ?? '…'}` : 'continues automatically'}`
                        : ''}
                      {branchRoutes(step).length ? ` · ${branchRoutes(step).length} branches` : ''}
                    </span>
                  </span>
                  <ChevronDown className={`mt-1 h-4 w-4 shrink-0 text-muted-foreground transition-transform ${expanded ? 'rotate-180' : ''}`} aria-hidden />
                </button>

                {expanded ? (
                  <div className="space-y-3 border-t border-[hsl(var(--border))] p-3">
                    <div className="space-y-1">
                      <Label htmlFor={`${step.key}-label`}>Step name</Label>
                      <Input
                        id={`${step.key}-label`}
                        value={step.label}
                        maxLength={MAX_LABEL}
                        placeholder="Understand the request"
                        onChange={(event) => update(step.key, { label: event.target.value })}
                      />
                    </div>

                    <div className="grid gap-3 sm:grid-cols-2">
                      <div className="space-y-1">
                        <Label htmlFor={`${step.key}-type`}>Step type</Label>
                        <select
                          id={`${step.key}-type`}
                          value={step.type}
                          onChange={(event) => update(step.key, { type: event.target.value as WorkflowNodeType })}
                          className="vn-select w-full"
                        >
                          <option value="converse">Conversation</option>
                          <option value="tool">Automated action</option>
                          <option value="transfer">Hand off to staff</option>
                          <option value="end">Closing</option>
                        </select>
                        <p className="text-[11px] text-muted-foreground">{TYPE_HELP[step.type]}</p>
                      </div>

                      {step.type === 'tool' ? (
                        <div className="space-y-1">
                          <Label htmlFor={`${step.key}-tool`}>Action to run</Label>
                          <select
                            id={`${step.key}-tool`}
                            value={step.tool_kind}
                            onChange={(event) => update(step.key, { tool_kind: event.target.value })}
                            className="vn-select w-full"
                          >
                            <option value="note">Record a message</option>
                            <option value="handoff">Hand off to staff</option>
                            <option value="booking">VoiceNow Booking</option>
                            <option value="notify">Notify staff about a lead</option>
                          </select>
                        </div>
                      ) : null}
                    </div>

                    <div className="space-y-1">
                      <Label htmlFor={`${step.key}-instruction`}>What should the agent do?</Label>
                      <Textarea
                        id={`${step.key}-instruction`}
                        value={step.instruction}
                        maxLength={MAX_INSTRUCTION}
                        rows={3}
                        placeholder="Describe the goal of this step."
                        onChange={(event) => update(step.key, { instruction: event.target.value })}
                      />
                    </div>

                    {step.type !== 'end' && step.type !== 'transfer' ? (
                      <div className="space-y-2">
                        <div className="space-y-1">
                          <Label htmlFor={`${step.key}-next`}>After this step</Label>
                          <select
                            id={`${step.key}-next`}
                            value={primaryTarget(step)}
                            onChange={(event) => {
                              const target = event.target.value;
                              const rest = branchRoutes(step);
                              update(step.key, {
                                routes: target ? [{ condition: '', target }, ...rest] : rest,
                              });
                            }}
                            className="vn-select w-full"
                          >
                            <option value="">Continue to the next step</option>
                            {targets
                              .filter((target) => target.node_id !== step.node_id)
                              .map((target) => (
                                <option key={target.node_id} value={target.node_id}>
                                  {target.label}
                                </option>
                              ))}
                          </select>
                        </div>

                        {branchRoutes(step).map((route, routeIndex) => (
                          <div key={`${step.key}-route-${routeIndex}`} className="grid gap-2 sm:grid-cols-[minmax(0,1fr)_minmax(0,1fr)_auto]">
                            <Input
                              value={route.condition}
                              maxLength={MAX_CONDITION}
                              placeholder="The customer asks to speak to a person"
                              onChange={(event) => {
                                const routes = [...step.routes];
                                routes[routeIndex + 1] = { ...route, condition: event.target.value };
                                update(step.key, { routes });
                              }}
                              aria-label="Branch condition"
                            />
                            <select
                              value={route.target}
                              onChange={(event) => {
                                const routes = [...step.routes];
                                routes[routeIndex + 1] = { ...route, target: event.target.value };
                                update(step.key, { routes });
                              }}
                              className="vn-select w-full"
                              aria-label="Branch destination"
                            >
                              <option value="">Choose a destination</option>
                              {targets
                                .filter((target) => target.node_id !== step.node_id)
                                .map((target) => (
                                  <option key={target.node_id} value={target.node_id}>
                                    {target.label}
                                  </option>
                                ))}
                            </select>
                            <Button
                              variant="ghost"
                              size="icon"
                              aria-label="Remove branch"
                              onClick={() => {
                                const routes = step.routes.filter((_, idx) => idx !== routeIndex + 1);
                                update(step.key, { routes });
                              }}
                              className={FOCUS_RING}
                            >
                              <Trash2 className="h-4 w-4" aria-hidden />
                            </Button>
                          </div>
                        ))}

                        <Button
                          variant="outline"
                          size="sm"
                          onClick={() =>
                            update(step.key, {
                              routes: [...step.routes, { condition: '', target: '' }],
                            })
                          }
                          className={FOCUS_RING}
                        >
                          <Plus className="mr-1.5 h-3.5 w-3.5" aria-hidden />
                          Add branch
                        </Button>
                      </div>
                    ) : null}

                    <div className="flex items-center justify-between border-t border-[hsl(var(--border))] pt-2">
                      <p className="text-[11px] text-muted-foreground">
                        {step.type === 'transfer'
                          ? 'The agent hands off to staff and ends the flow.'
                          : step.type === 'end'
                            ? 'The conversation ends after this step.'
                            : 'Save the step to update the draft.'}
                      </p>
                      <Button
                        variant="ghost"
                        size="sm"
                        onClick={() => removeStep(step.key)}
                        disabled={steps.length <= 2}
                        className={`text-[hsl(var(--destructive))] ${FOCUS_RING}`}
                      >
                        <Trash2 className="mr-1.5 h-3.5 w-3.5" aria-hidden />
                        Remove step
                      </Button>
                    </div>
                  </div>
                ) : null}
              </article>
            );
          })}
        </section>
      </div>

      <p className="flex items-center gap-1.5 text-[11px] text-muted-foreground">
        <Check className="h-3.5 w-3.5" aria-hidden />
        Publish the draft when you are ready to activate the flow.
      </p>
    </div>
  );
}
