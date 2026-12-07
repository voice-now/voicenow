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
  Lock,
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
 * Langkah alur bisnis (fitur 2 — Workflow, Full Guided).
 *
 * Pemilik mengisi tujuan tiap langkah dalam bahasa bisnis; VoiceNow menyusun
 * nodes/edges resmi saat disimpan. Tidak ada editor graf bebas, tidak ada JSON.
 * Diagram di atas bersifat baca-saja; perubahan hanya lewat kartu langkah.
 *
 * Starter hanya boleh satu jalur utama + alihkan ke staf (`workflow_branches: 1`);
 * cabang tambahan tampil terkunci dengan penjelasan paket.
 */

const MAX_NODES = 20;
const MAX_LABEL = 80;
const MAX_INSTRUCTION = 1200;
const MAX_CONDITION = 200;

const FOCUS_RING =
  'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[hsl(var(--ring))] focus-visible:ring-offset-2';

const TYPE_LABEL: Record<WorkflowNodeType, string> = {
  converse: 'Percakapan',
  tool: 'Aksi otomatis',
  transfer: 'Alihkan ke staf',
  end: 'Penutup',
};

const TYPE_HELP: Record<WorkflowNodeType, string> = {
  converse: 'Agen berbicara dan menggali kebutuhan pelanggan.',
  tool: 'Agen menjalankan aksi, misalnya mencatat permintaan.',
  transfer: 'Panggilan diteruskan ke staf. Tidak ada langkah setelah ini.',
  end: 'Panggilan ditutup dengan sopan.',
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
      label: 'Tutup panggilan',
      instruction: 'Ucapkan terima kasih dan tutup panggilan dengan sopan.',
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
  if (steps.length < 2) return 'Alur butuh minimal dua langkah.';
  if (steps.length > MAX_NODES) return `Alur maksimal ${MAX_NODES} langkah.`;
  if (steps[0]?.type !== 'converse') return 'Langkah pertama harus berupa percakapan.';
  if (!steps.some((step) => step.type === 'end')) return 'Tambahkan satu langkah penutup.';
  for (const step of steps) {
    if (!step.label.trim()) return 'Setiap langkah perlu nama yang jelas.';
    if (step.label.trim().length > MAX_LABEL) return `Nama langkah maksimal ${MAX_LABEL} karakter.`;
    if (step.instruction.length > MAX_INSTRUCTION) return 'Instruksi langkah terlalu panjang.';
    for (const route of branchRoutes(step)) {
      if (!route.condition.trim()) return 'Setiap cabang perlu syarat yang jelas.';
      if (!route.target) return 'Setiap cabang perlu tujuan langkah.';
      if (route.condition.length > MAX_CONDITION) return 'Syarat cabang terlalu panjang.';
    }
  }
  return null;
}

function FlowPreview({ steps }: { steps: StepDraft[] }) {
  const safe = steps.filter((step) => step.label.trim());
  if (!safe.length) {
    return <p className="text-xs text-muted-foreground">Tambahkan langkah untuk melihat diagram.</p>;
  }
  return (
    <ol className="flex flex-col items-stretch gap-1.5" aria-label="Diagram alur bisnis (baca saja)">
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
                      Jika {route.condition.trim() || '…'} → {steps.find((item) => item.node_id === route.target)?.label || '…'}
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
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const multiBranch = data ? data.features.workflow_branches !== 1 : false;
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
      toast.success('Langkah alur tersimpan sebagai draf.');
    } catch (err) {
      toast.error(apiErrorMessage(err, t.common.httpError));
    } finally {
      setSaving(false);
    }
  }, [blueprint, steps]);

  const targets = useMemo(
    () =>
      steps
        .filter((step) => step.type !== 'end')
        .map((step) => ({ node_id: step.node_id, label: step.label || 'Langkah tanpa nama' })),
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
        title="Belum ada alur"
        description="Mulai dari template agar langkah alur bisnis langsung terisi, lalu sesuaikan."
        action={
          <Button asChild>
            <Link href="/agents/galeri">Pilih template</Link>
          </Button>
        }
      />
    );
  }

  const branchesLocked = !multiBranch;

  return (
    <div className="flex flex-col gap-4" data-testid="alur-langkah-panel">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 className="text-base font-semibold text-foreground">Langkah alur bisnis</h2>
          <p className="mt-0.5 max-w-2xl text-xs leading-relaxed text-muted-foreground">
            Susun apa yang dilakukan agen dari sapaan sampai penutup. VoiceNow menyusun alurnya untuk agen
            setelah Anda simpan.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <span className={`vn-chip ${dirty ? '' : 'text-[hsl(var(--muted-foreground))]'}`}>
            {dirty ? 'Belum tersimpan' : 'Tersimpan'}
          </span>
          <Button variant="outline" size="sm" onClick={() => void load()} disabled={saving} className={FOCUS_RING}>
            <RefreshCw className="mr-1.5 h-3.5 w-3.5" aria-hidden />
            Muat ulang
          </Button>
          <Button size="sm" onClick={() => void save()} disabled={saving || !dirty} className={FOCUS_RING}>
            {saving ? <Loader2 className="mr-1.5 h-3.5 w-3.5 animate-spin" aria-hidden /> : <Save className="mr-1.5 h-3.5 w-3.5" aria-hidden />}
            Simpan langkah
          </Button>
        </div>
      </div>

      <div className="grid gap-4 lg:grid-cols-[minmax(0,340px)_minmax(0,1fr)]">
        <section aria-labelledby="alur-preview-heading" className="rounded-[12px] border border-[hsl(var(--border))] bg-card p-3">
          <h3 id="alur-preview-heading" className="text-xs font-semibold text-foreground">
            Diagram alur
          </h3>
          <p className="mt-0.5 text-[11px] text-muted-foreground">Baca saja. Ubah lewat kartu langkah di samping.</p>
          <div className="mt-2">
            <FlowPreview steps={steps} />
          </div>
        </section>

        <section aria-labelledby="alur-langkah-heading" className="flex flex-col gap-2">
          <div className="flex items-center justify-between">
            <h3 id="alur-langkah-heading" className="text-xs font-semibold text-foreground">
              Langkah ({steps.length})
            </h3>
            <Button variant="outline" size="sm" onClick={addStep} disabled={steps.length >= MAX_NODES} className={FOCUS_RING}>
              <Plus className="mr-1.5 h-3.5 w-3.5" aria-hidden />
              Tambah langkah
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
                      {step.label.trim() || 'Langkah tanpa nama'}
                    </span>
                    <span className="mt-0.5 block text-[11px] text-muted-foreground">
                      {TYPE_LABEL[step.type]}
                      {step.type !== 'end' && step.type !== 'transfer'
                        ? ` · ${primaryTarget(step) ? `menuju ${targets.find((item) => item.node_id === primaryTarget(step))?.label ?? '…'}` : 'lanjut otomatis'}`
                        : ''}
                      {branchRoutes(step).length ? ` · ${branchRoutes(step).length} cabang` : ''}
                    </span>
                  </span>
                  <ChevronDown className={`mt-1 h-4 w-4 shrink-0 text-muted-foreground transition-transform ${expanded ? 'rotate-180' : ''}`} aria-hidden />
                </button>

                {expanded ? (
                  <div className="space-y-3 border-t border-[hsl(var(--border))] p-3">
                    <div className="space-y-1">
                      <Label htmlFor={`${step.key}-label`}>Nama langkah</Label>
                      <Input
                        id={`${step.key}-label`}
                        value={step.label}
                        maxLength={MAX_LABEL}
                        placeholder="Contoh: Pahami kebutuhan"
                        onChange={(event) => update(step.key, { label: event.target.value })}
                      />
                    </div>

                    <div className="grid gap-3 sm:grid-cols-2">
                      <div className="space-y-1">
                        <Label htmlFor={`${step.key}-type`}>Jenis langkah</Label>
                        <select
                          id={`${step.key}-type`}
                          value={step.type}
                          onChange={(event) => update(step.key, { type: event.target.value as WorkflowNodeType })}
                          className="h-9 w-full rounded-[8px] border border-[hsl(var(--border))] bg-card px-2 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[hsl(var(--ring))]"
                        >
                          <option value="converse">Percakapan</option>
                          <option value="tool">Aksi otomatis</option>
                          <option value="transfer">Alihkan ke staf</option>
                          <option value="end">Penutup</option>
                        </select>
                        <p className="text-[11px] text-muted-foreground">{TYPE_HELP[step.type]}</p>
                      </div>

                      {step.type === 'tool' ? (
                        <div className="space-y-1">
                          <Label htmlFor={`${step.key}-tool`}>Aksi yang dijalankan</Label>
                          <select
                            id={`${step.key}-tool`}
                            value={step.tool_kind}
                            onChange={(event) => update(step.key, { tool_kind: event.target.value })}
                            className="h-9 w-full rounded-[8px] border border-[hsl(var(--border))] bg-card px-2 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[hsl(var(--ring))]"
                          >
                            <option value="note">Catat pesan</option>
                            <option value="handoff">Alihkan ke staf</option>
                            <option value="booking">VoiceNow Booking</option>
                            <option value="notify">Notifikasi lead ke staf</option>
                          </select>
                        </div>
                      ) : null}
                    </div>

                    <div className="space-y-1">
                      <Label htmlFor={`${step.key}-instruction`}>Apa yang perlu dilakukan agen?</Label>
                      <Textarea
                        id={`${step.key}-instruction`}
                        value={step.instruction}
                        maxLength={MAX_INSTRUCTION}
                        rows={3}
                        placeholder="Tulis tujuan langkah dalam bahasa sehari-hari."
                        onChange={(event) => update(step.key, { instruction: event.target.value })}
                      />
                    </div>

                    {step.type !== 'end' && step.type !== 'transfer' ? (
                      <div className="space-y-2">
                        <div className="space-y-1">
                          <Label htmlFor={`${step.key}-next`}>Setelah langkah ini</Label>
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
                            className="h-9 w-full rounded-[8px] border border-[hsl(var(--border))] bg-card px-2 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[hsl(var(--ring))]"
                          >
                            <option value="">Lanjut ke langkah berikutnya</option>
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
                              placeholder="Jika pelanggan minta bicara dengan orang"
                              onChange={(event) => {
                                const routes = [...step.routes];
                                routes[routeIndex + 1] = { ...route, condition: event.target.value };
                                update(step.key, { routes });
                              }}
                              aria-label="Syarat cabang"
                            />
                            <select
                              value={route.target}
                              onChange={(event) => {
                                const routes = [...step.routes];
                                routes[routeIndex + 1] = { ...route, target: event.target.value };
                                update(step.key, { routes });
                              }}
                              className="h-9 w-full rounded-[8px] border border-[hsl(var(--border))] bg-card px-2 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[hsl(var(--ring))]"
                              aria-label="Tujuan cabang"
                            >
                              <option value="">Pilih tujuan</option>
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
                              aria-label="Hapus cabang"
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

                        {branchesLocked ? (
                          <p className="flex items-start gap-1.5 text-[11px] text-muted-foreground">
                            <Lock className="mt-px h-3.5 w-3.5 shrink-0" aria-hidden />
                            Paket Anda memakai satu jalur utama dan alihkan ke staf. Cabang tambahan tersedia di paket Pro.
                          </p>
                        ) : (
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
                            Tambah cabang
                          </Button>
                        )}
                      </div>
                    ) : null}

                    <div className="flex items-center justify-between border-t border-[hsl(var(--border))] pt-2">
                      <p className="text-[11px] text-muted-foreground">
                        {step.type === 'transfer'
                          ? 'Panggilan diteruskan ke staf dan berhenti di sini.'
                          : step.type === 'end'
                            ? 'Panggilan ditutup setelah langkah ini.'
                            : 'Perubahan tersimpan sebagai draf sampai Anda simpan.'}
                      </p>
                      <Button
                        variant="ghost"
                        size="sm"
                        onClick={() => removeStep(step.key)}
                        disabled={steps.length <= 2}
                        className={`text-[hsl(var(--destructive))] ${FOCUS_RING}`}
                      >
                        <Trash2 className="mr-1.5 h-3.5 w-3.5" aria-hidden />
                        Hapus langkah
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
        Perubahan di sini hanya mengubah draf. Agen menerima alur baru setelah Anda terbitkan.
      </p>
    </div>
  );
}
