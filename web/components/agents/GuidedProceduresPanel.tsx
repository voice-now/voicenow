'use client';

import { useCallback, useEffect, useMemo, useState } from 'react';
import { toast } from 'sonner';
import { Check, ListChecks, Loader2, Plus, RefreshCw, Send, Trash2 } from 'lucide-react';

import { Button } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import { EmptyState } from '@/components/ui/empty-state';
import { ErrorState } from '@/components/ui/error-state';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Progress } from '@/components/ui/progress';
import { Skeleton } from '@/components/ui/skeleton';
import { Switch } from '@/components/ui/switch';
import { Textarea } from '@/components/ui/textarea';
import {
  compileProcedures,
  deleteProcedure,
  fetchBlueprint,
  fetchProcedures,
  publishBlueprint,
  saveProcedure,
} from '@/lib/elevenagents-api';
import type { BlueprintResponse, Procedure } from '@/lib/elevenagents-api';
import { apiErrorMessage } from '@/lib/i18n/errors';
import { useT } from '@/lib/i18n/use-t';

/**
 * Panel SOP (fitur 3) — kartu prosedur bahasa bisnis, bukan editor naskah.
 *
 * Batas jumlah mengikuti konfigurasi server (`limit`). "Apply to agent"
 * memakai kompilasi server; bila agen belum terhubung, status jujur yang tampil
 * adalah "tersimpan, menunggu agen terhubung".
 */

const MAX_STEPS = 8;
const MAX_NAME = 80;
const MAX_TRIGGER = 200;
const MAX_STEP_CHARS = 400;
const DIALOG_CLS = 'vn-console !bg-card sm:max-w-[560px]';

const FOCUS_RING = 'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[hsl(var(--ring))] focus-visible:ring-offset-2';

type Draft = { procedure_id: string; name: string; trigger: string; steps: string; enabled: boolean };
type Editing = { mode: 'create' | 'update'; draft: Draft };

function emptyDraft(): Draft {
  return { procedure_id: '', name: '', trigger: '', steps: '', enabled: true };
}

function toDraft(procedure: Procedure): Draft {
  return {
    procedure_id: procedure.procedure_id,
    name: procedure.name,
    trigger: procedure.trigger ?? '',
    steps: (procedure.steps ?? []).join('\n'),
    enabled: procedure.enabled,
  };
}

function stepsOf(draft: Draft): string[] {
  return draft.steps
    .split('\n')
    .map((line) => line.trim())
    .filter(Boolean);
}

function ProcedureCard({
  procedure,
  busy,
  onEdit,
  onDelete,
}: {
  procedure: Procedure;
  busy: boolean;
  onEdit: () => void;
  onDelete: () => void;
}) {
  const steps = procedure.steps ?? [];
  return (
    <li className="rounded-[10px] border border-[hsl(var(--border))] bg-card p-3">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          <p className="text-sm font-semibold text-foreground">{procedure.name}</p>
          {procedure.trigger ? (
            <p className="mt-0.5 text-xs leading-relaxed text-muted-foreground">When to use: {procedure.trigger}</p>
          ) : (
            <p className="mt-0.5 text-xs text-muted-foreground">No trigger defined.</p>
          )}
        </div>
        <span className="vn-chip">{procedure.enabled ? 'Enabled' : 'Disabled'}</span>
      </div>

      {steps.length ? (
        <ol className="mt-2 space-y-1">
          {steps.slice(0, 3).map((step, index) => (
            <li key={`${procedure.procedure_id}-${index}`} className="flex items-start gap-2 text-xs text-muted-foreground">
              <span className="mt-px w-4 shrink-0 tabular-nums">{index + 1}.</span>
              <span className="min-w-0">{step}</span>
            </li>
          ))}
          {steps.length > 3 ? (
            <li className="text-[11px] text-muted-foreground">+{steps.length - 3} more steps</li>
          ) : null}
        </ol>
      ) : (
        <p className="mt-2 text-xs text-muted-foreground">This procedure has no steps.</p>
      )}

      <div className="mt-2 flex flex-wrap items-center gap-1">
        <Button variant="outline" size="sm" onClick={onEdit} disabled={busy}>Edit</Button>
        <Button variant="ghost" size="sm" onClick={onDelete} disabled={busy}>
          <Trash2 className="mr-1.5 size-3.5" aria-hidden /> Delete
        </Button>
      </div>
    </li>
  );
}

export function GuidedProceduresPanel() {
  const { t } = useT();
  const [procedures, setProcedures] = useState<Procedure[]>([]);
  const [limit, setLimit] = useState(0);
  const [synced, setSynced] = useState(false);
  const [blueprintInfo, setBlueprintInfo] = useState<BlueprintResponse | null>(null);

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [compiling, setCompiling] = useState(false);
  const [publishing, setPublishing] = useState(false);

  const [editing, setEditing] = useState<Editing | null>(null);
  const [saveError, setSaveError] = useState('');
  const [saving, setSaving] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [data, blueprint] = await Promise.all([
        fetchProcedures(),
        fetchBlueprint().catch(() => null),
      ]);
      setProcedures(data.procedures ?? []);
      setLimit(typeof data.limit === 'number' ? data.limit : 0);
      setSynced(data.synced === true);
      setBlueprintInfo(blueprint);
    } catch (e) {
      setError(apiErrorMessage(e, t.common.httpError));
    } finally {
      setLoading(false);
    }
  }, [t.common.httpError]);

  useEffect(() => {
    void load();
  }, [load]);

  const published = blueprintInfo?.published ?? null;
  const limitReached = limit > 0 && procedures.length >= limit;
  const [hasDraft, setHasDraft] = useState(false);
  useEffect(() => {
    if (!editing) return;
    const original = editing.mode === 'update' ? procedures.find((p) => p.procedure_id === editing.draft.procedure_id) : null;
    const baseline = original ? toDraft(original) : emptyDraft();
    setHasDraft(JSON.stringify(baseline) !== JSON.stringify(editing.draft));
  }, [editing, procedures]);

  const draftSteps = useMemo(() => (editing ? stepsOf(editing.draft) : []), [editing]);
  const draftTooLong = editing ? draftSteps.length > MAX_STEPS : false;

  function openCreate() {
    setSaveError('');
    setEditing({ mode: 'create', draft: emptyDraft() });
  }

  function openEdit(procedure: Procedure) {
    setSaveError('');
    setEditing({ mode: 'update', draft: toDraft(procedure) });
  }

  async function submit() {
    if (!editing || saving) return;
    const draft = editing.draft;
    const name = draft.name.trim();
    const steps = stepsOf(draft);
    if (!name) {
      setSaveError('Enter a descriptive procedure name.');
      return;
    }
    if (name.length > MAX_NAME) {
      setSaveError(`Use up to ${MAX_NAME} characters for the procedure name.`);
      return;
    }
    if ((draft.trigger ?? '').length > MAX_TRIGGER) {
      setSaveError(`Use up to ${MAX_TRIGGER} characters for the trigger.`);
      return;
    }
    if (steps.length === 0) {
      setSaveError('Enter at least one step, with one step per line.');
      return;
    }
    if (steps.length > MAX_STEPS) {
      setSaveError(`Each procedure can have up to ${MAX_STEPS} steps.`);
      return;
    }
    if (steps.some((step) => step.length > MAX_STEP_CHARS)) {
      setSaveError(`Each step can have up to ${MAX_STEP_CHARS} characters.`);
      return;
    }

    setSaving(true);
    setSaveError('');
    try {
      const payload: Procedure = {
        procedure_id: draft.procedure_id || name.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, ''),
        name,
        trigger: draft.trigger.trim(),
        steps,
        enabled: draft.enabled,
      };
      const result = await saveProcedure(payload, editing.mode);
      setProcedures(result.procedures ?? []);
      setEditing(null);
      toast.success(editing.mode === 'update' ? 'Procedure updated.' : 'Procedure saved.');
    } catch (e) {
      setSaveError(apiErrorMessage(e, t.common.httpError));
    } finally {
      setSaving(false);
    }
  }

  async function remove(procedure: Procedure) {
    if (busy) return;
    if (!window.confirm(`Delete the procedure “${procedure.name}”? This cannot be undone.`)) return;
    setBusy(true);
    try {
      const result = await deleteProcedure(procedure.procedure_id);
      setProcedures(result.procedures ?? []);
      toast.success('Procedure deleted.');
    } catch (e) {
      toast.error(apiErrorMessage(e, t.common.httpError));
    } finally {
      setBusy(false);
    }
  }

  async function applyToAgent() {
    if (compiling) return;
    setCompiling(true);
    try {
      const result = await compileProcedures();
      const warnings = result.warnings ?? [];
      if (result.synced) {
        toast.success('Procedures applied to the agent.');
      } else {
        toast.warning('Procedures saved. Waiting for the agent to connect.');
      }
      if (warnings.length) toast.message(warnings[0]);
    } catch (e) {
      toast.error(apiErrorMessage(e, t.common.httpError));
    } finally {
      setCompiling(false);
    }
  }

  async function publish() {
    if (publishing) return;
    if (!window.confirm('Publish these settings to your agent?')) return;
    setPublishing(true);
    try {
      const result = await publishBlueprint();
      toast.success(`Settings published. Procedures synced: ${result.procedures_synced}.`);
      await load();
    } catch (e) {
      toast.error(apiErrorMessage(e, t.common.httpError));
    } finally {
      setPublishing(false);
    }
  }

  if (loading) {
    return (
      <div className="flex flex-col gap-3" aria-busy="true">
        <Skeleton className="h-8 w-56" />
        <Skeleton className="h-40 w-full" />
        <Skeleton className="h-40 w-full" />
      </div>
    );
  }
  if (error) return <ErrorState message={error} onRetry={() => void load()} />;

  return (
    <div className="flex flex-col gap-4" data-testid="guided-procedures">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <h2 className="text-lg font-semibold text-foreground">Procedures</h2>
          <p className="mt-0.5 max-w-prose text-sm leading-relaxed text-muted-foreground">
            Give the agent standard steps for tasks like handling complaints or requesting shipping details.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <span className="vn-chip">
            {published ? `Published ${new Date(published.published_at).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' })}` : 'Not published yet'}
          </span>
          <Button variant="outline" size="sm" onClick={() => void applyToAgent()} loading={compiling}>
            {compiling ? null : <Send className="mr-1.5 size-3.5" aria-hidden />} Apply to agent
          </Button>
          <Button size="sm" onClick={() => void publish()} loading={publishing}>
            {publishing ? null : <Check className="mr-1.5 size-3.5" aria-hidden />} Publish
          </Button>
        </div>
      </div>

      <div className="rounded-[10px] border border-[hsl(var(--border))] bg-card p-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <p className="text-xs text-muted-foreground">
            <span className="font-medium tabular-nums text-foreground">{procedures.length}</span> of {limit} procedures
          </p>
          <p className="text-[11px] text-muted-foreground">
            {synced ? 'Synced to the agent.' : 'Saved. Waiting for the agent to connect.'}
          </p>
        </div>
        <Progress
          className="mt-2"
          ariaLabel="Procedure limit"
          value={limit > 0 ? (procedures.length / limit) * 100 : 0}
        />
      </div>

      {procedures.length === 0 ? (
        <EmptyState
          icon={ListChecks}
          title="No procedures yet"
          description="Create a procedure to guide the agent through a recurring request."
          action={<Button onClick={openCreate}><Plus className="mr-1.5 size-4" aria-hidden /> Add procedure</Button>}
        />
      ) : (
        <>
          <ul className="flex flex-col gap-2">
            {procedures.map((procedure) => (
              <ProcedureCard
                key={procedure.procedure_id}
                procedure={procedure}
                busy={busy}
                onEdit={() => openEdit(procedure)}
                onDelete={() => void remove(procedure)}
              />
            ))}
          </ul>
          <div className="flex flex-wrap items-center gap-2">
            <Button variant="outline" size="sm" onClick={openCreate} disabled={limitReached}>
              <Plus className="mr-1.5 size-4" aria-hidden /> Add procedure
            </Button>
            {limitReached ? (
              <p className="text-[11px] text-muted-foreground">
                You have reached the limit of {limit} procedures.
              </p>
            ) : null}
            <Button variant="ghost" size="sm" onClick={() => void load()}>
              <RefreshCw className="mr-1.5 size-3.5" aria-hidden /> Reload
            </Button>
          </div>
        </>
      )}
      <Dialog open={!!editing} onOpenChange={(open) => { if (!open) setEditing(null); }}>
        <DialogContent className={DIALOG_CLS}>
          <DialogHeader>
            <DialogTitle>{editing?.mode === 'update' ? 'Edit procedure' : 'New procedure'}</DialogTitle>
            <DialogDescription>
              The agent follows these steps in order when the trigger matches.
            </DialogDescription>
          </DialogHeader>

          {editing ? (
            <div className="flex flex-col gap-3">
              <div className="space-y-1.5">
                <Label htmlFor="sop-name">Procedure name</Label>
                <Input
                  id="sop-name"
                  value={editing.draft.name}
                  maxLength={MAX_NAME}
                  placeholder="Handle a complaint"
                  onChange={(event) => setEditing({ ...editing, draft: { ...editing.draft, name: event.target.value } })}
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="sop-trigger">When to use</Label>
                <Input
                  id="sop-trigger"
                  value={editing.draft.trigger}
                  maxLength={MAX_TRIGGER}
                  placeholder="A customer reports a late order"
                  onChange={(event) => setEditing({ ...editing, draft: { ...editing.draft, trigger: event.target.value } })}
                />
                <p className="text-[11px] text-muted-foreground">Optional. Describe the situation that should trigger the procedure.</p>
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="sop-steps">Steps</Label>
                <Textarea
                  id="sop-steps"
                  value={editing.draft.steps}
                  rows={6}
                  placeholder={'Ask for the order number\nCheck the order status\nShare the estimated arrival time'}
                  onChange={(event) => setEditing({ ...editing, draft: { ...editing.draft, steps: event.target.value } })}
                />
                <p className={draftTooLong ? 'text-[11px] text-destructive' : 'text-[11px] text-muted-foreground'}>
                  One step per line. {draftSteps.length} of {MAX_STEPS} steps.
                </p>
              </div>
              <label className="flex items-center justify-between gap-3 rounded-[10px] border border-[hsl(var(--border))] px-3 py-2.5">
                <span className="text-sm">Enable procedure</span>
                <Switch
                  checked={editing.draft.enabled}
                  onCheckedChange={(checked) => setEditing({ ...editing, draft: { ...editing.draft, enabled: checked } })}
                />
              </label>
              {saveError ? <p className="text-sm text-destructive" role="alert">{saveError}</p> : null}
            </div>
          ) : null}

          <DialogFooter className="gap-2">
            <Button variant="outline" onClick={() => setEditing(null)} disabled={saving}>Cancel</Button>
            <Button onClick={() => void submit()} disabled={saving || !hasDraft} loading={saving}>
              {saving ? null : <Loader2 className="mr-1.5 size-4 animate-spin motion-reduce:animate-none" aria-hidden />} Save procedure
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
