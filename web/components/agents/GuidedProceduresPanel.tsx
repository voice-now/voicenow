'use client';

import { useCallback, useEffect, useMemo, useState } from 'react';
import Link from 'next/link';
import { toast } from 'sonner';
import { AlertTriangle, Check, ListChecks, Loader2, Lock, Plus, RefreshCw, Send, Trash2 } from 'lucide-react';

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
import { planLabel } from '@/lib/agent-features';
import { apiErrorMessage } from '@/lib/i18n/errors';
import { useT } from '@/lib/i18n/use-t';

/**
 * Panel SOP (fitur 3) — kartu prosedur bahasa bisnis, bukan editor naskah.
 *
 * Batas jumlah mengikuti paket (`procedures_max`). Bila paket belum memuat SOP,
 * panel menampilkan kartu terkunci dengan penjelasan — bukan menyembunyikan
 * fitur. "Terapkan ke agen" memakai kompilasi server; bila agen belum terhubung,
 * status jujur yang tampil adalah "tersimpan, menunggu agen terhubung".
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
            <p className="mt-0.5 text-xs leading-relaxed text-muted-foreground">Dipakai saat: {procedure.trigger}</p>
          ) : (
            <p className="mt-0.5 text-xs text-muted-foreground">Belum ada syarat pemakaian.</p>
          )}
        </div>
        <span className="vn-chip">{procedure.enabled ? 'Aktif' : 'Nonaktif'}</span>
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
            <li className="text-[11px] text-muted-foreground">+{steps.length - 3} langkah lain</li>
          ) : null}
        </ol>
      ) : (
        <p className="mt-2 text-xs text-muted-foreground">SOP ini belum punya langkah.</p>
      )}

      <div className="mt-2 flex flex-wrap items-center gap-1">
        <Button variant="outline" size="sm" onClick={onEdit} disabled={busy}>Ubah</Button>
        <Button variant="ghost" size="sm" onClick={onDelete} disabled={busy}>
          <Trash2 className="mr-1.5 size-3.5" aria-hidden /> Hapus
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

  const planCode = blueprintInfo?.plan_code ?? 'starter';
  const features = blueprintInfo?.features;
  const published = blueprintInfo?.published ?? null;
  const limitReached = limit > 0 && procedures.length >= limit;
  const locked = limit <= 0;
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
      setSaveError('Beri nama SOP supaya staf mudah mengenalinya.');
      return;
    }
    if (name.length > MAX_NAME) {
      setSaveError(`Nama SOP maksimal ${MAX_NAME} karakter.`);
      return;
    }
    if ((draft.trigger ?? '').length > MAX_TRIGGER) {
      setSaveError(`Kapan dipakai maksimal ${MAX_TRIGGER} karakter.`);
      return;
    }
    if (steps.length === 0) {
      setSaveError('Tulis minimal satu langkah, satu langkah per baris.');
      return;
    }
    if (steps.length > MAX_STEPS) {
      setSaveError(`Maksimal ${MAX_STEPS} langkah per SOP.`);
      return;
    }
    if (steps.some((step) => step.length > MAX_STEP_CHARS)) {
      setSaveError(`Satu langkah maksimal ${MAX_STEP_CHARS} karakter.`);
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
      toast.success(editing.mode === 'update' ? 'SOP diperbarui.' : 'SOP baru tersimpan.');
    } catch (e) {
      setSaveError(apiErrorMessage(e, t.common.httpError));
    } finally {
      setSaving(false);
    }
  }

  async function remove(procedure: Procedure) {
    if (busy) return;
    if (!window.confirm(`Hapus SOP "${procedure.name}"? Tindakan ini tidak bisa dibatalkan.`)) return;
    setBusy(true);
    try {
      const result = await deleteProcedure(procedure.procedure_id);
      setProcedures(result.procedures ?? []);
      toast.success('SOP dihapus.');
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
        toast.success('SOP diterapkan ke agen.');
      } else {
        toast.warning('SOP tersimpan, menunggu agen terhubung ke layanan suara.');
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
    if (!window.confirm('Terbitkan pengaturan agen sekarang? Agen yang sudah terhubung akan memakai pengaturan ini.')) return;
    setPublishing(true);
    try {
      const result = await publishBlueprint();
      toast.success(`Pengaturan diterbitkan. ${result.procedures_synced} SOP tersinkron.`);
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
          <h2 className="text-lg font-semibold text-foreground">SOP & alur kerja</h2>
          <p className="mt-0.5 max-w-prose text-sm leading-relaxed text-muted-foreground">
            SOP membantu agen mengikuti langkah baku bisnis Anda, misalnya menangani komplain atau meminta data pengiriman.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <span className="vn-chip">Paket {planLabel(planCode)}</span>
          <span className="vn-chip">
            {published ? `Published ${new Date(published.published_at).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' })}` : 'Not published yet'}
          </span>
          {!locked ? (
            <>
              <Button variant="outline" size="sm" onClick={() => void applyToAgent()} loading={compiling}>
                {compiling ? null : <Send className="mr-1.5 size-3.5" aria-hidden />} Terapkan ke agen
              </Button>
              <Button size="sm" onClick={() => void publish()} loading={publishing}>
                {publishing ? null : <Check className="mr-1.5 size-3.5" aria-hidden />} Terbitkan
              </Button>
            </>
          ) : null}
        </div>
      </div>

      {locked ? (
        <Card className="border-dashed">
          <CardContent className="flex flex-col items-start gap-2 p-4">
            <p className="inline-flex items-center gap-2 text-sm font-semibold text-foreground">
              <Lock className="size-4" aria-hidden /> SOP tersedia untuk paket Pro dan Bisnis
            </p>
            <p className="max-w-prose text-sm leading-relaxed text-muted-foreground">
              Paket {planLabel(planCode)} belum mencakup SOP. Anda tetap bisa memakai alur percakapan dan template.
              Halaman Tagihan menjelaskan paket yang memuat SOP.
            </p>
            <Button variant="outline" size="sm" asChild>
              <Link className="rounded-sm underline underline-offset-2 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[hsl(var(--ring))]" href="/billing">Lihat paket</Link>
            </Button>
          </CardContent>
        </Card>
      ) : (
        <>
          <div className="rounded-[10px] border border-[hsl(var(--border))] bg-card p-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <p className="text-xs text-muted-foreground">
                <span className="font-medium tabular-nums text-foreground">{procedures.length}</span> dari {limit} SOP
              </p>
              <p className="text-[11px] text-muted-foreground">
                {synced ? 'Sudah terhubung ke agen suara.' : 'Tersimpan di VoiceNow; menunggu agen terhubung ke layanan suara.'}
              </p>
            </div>
            <Progress
              className="mt-2"
              ariaLabel="Pemakaian SOP"
              value={limit > 0 ? (procedures.length / limit) * 100 : 0}
            />
          </div>

          {procedures.length === 0 ? (
            <EmptyState
              icon={ListChecks}
              title="Belum ada SOP"
              description="SOP membuat jawaban agen tetap sama setiap kali pelanggan menanyakan hal yang sama."
              action={<Button onClick={openCreate}><Plus className="mr-1.5 size-4" aria-hidden /> Tambah SOP</Button>}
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
                  <Plus className="mr-1.5 size-4" aria-hidden /> Tambah SOP
                </Button>
                {limitReached ? (
                  <p className="text-[11px] text-muted-foreground">
                    Batas paket tercapai: {limit} SOP. Upgrade untuk menambah.
                  </p>
                ) : null}
                <Button variant="ghost" size="sm" onClick={() => void load()}>
                  <RefreshCw className="mr-1.5 size-3.5" aria-hidden /> Muat ulang
                </Button>
              </div>
            </>
          )}
        </>
      )}

      {features && features.procedures_max > 0 && features.procedures_max !== limit ? (
        <p className="flex items-start gap-1.5 text-[11px] leading-relaxed text-muted-foreground">
          <AlertTriangle className="mt-0.5 size-3 shrink-0" aria-hidden />
          Server menyebut batas {features.procedures_max} SOP untuk paket ini; angka di atas berasal dari daftar SOP Anda.
        </p>
      ) : null}

      <Dialog open={!!editing} onOpenChange={(open) => { if (!open) setEditing(null); }}>
        <DialogContent className={DIALOG_CLS}>
          <DialogHeader>
            <DialogTitle>{editing?.mode === 'update' ? 'Ubah SOP' : 'SOP baru'}</DialogTitle>
            <DialogDescription>
              Tulis langkah dalam bahasa yang dipakai staf Anda. Agen mengikuti urutan ini saat pelanggan memicunya.
            </DialogDescription>
          </DialogHeader>

          {editing ? (
            <div className="flex flex-col gap-3">
              <div className="space-y-1.5">
                <Label htmlFor="sop-name">Nama SOP</Label>
                <Input
                  id="sop-name"
                  value={editing.draft.name}
                  maxLength={MAX_NAME}
                  placeholder="Contoh: SOP Komplain"
                  onChange={(event) => setEditing({ ...editing, draft: { ...editing.draft, name: event.target.value } })}
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="sop-trigger">Kapan dipakai</Label>
                <Input
                  id="sop-trigger"
                  value={editing.draft.trigger}
                  maxLength={MAX_TRIGGER}
                  placeholder="Contoh: Pelanggan menyebut pesanan terlambat"
                  onChange={(event) => setEditing({ ...editing, draft: { ...editing.draft, trigger: event.target.value } })}
                />
                <p className="text-[11px] text-muted-foreground">Opsional. Membantu agen mengenali situasi yang tepat.</p>
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="sop-steps">Langkah</Label>
                <Textarea
                  id="sop-steps"
                  value={editing.draft.steps}
                  rows={6}
                  placeholder={'Minta nomor pesanan\nCek status di sistem\nSampaikan perkiraan tiba'}
                  onChange={(event) => setEditing({ ...editing, draft: { ...editing.draft, steps: event.target.value } })}
                />
                <p className={draftTooLong ? 'text-[11px] text-destructive' : 'text-[11px] text-muted-foreground'}>
                  Satu langkah per baris. {draftSteps.length} dari {MAX_STEPS} langkah.
                </p>
              </div>
              <label className="flex items-center justify-between gap-3 rounded-[10px] border border-[hsl(var(--border))] px-3 py-2.5">
                <span className="text-sm">SOP aktif</span>
                <Switch
                  checked={editing.draft.enabled}
                  onCheckedChange={(checked) => setEditing({ ...editing, draft: { ...editing.draft, enabled: checked } })}
                />
              </label>
              {saveError ? <p className="text-sm text-destructive" role="alert">{saveError}</p> : null}
            </div>
          ) : null}

          <DialogFooter className="gap-2">
            <Button variant="outline" onClick={() => setEditing(null)} disabled={saving}>Batal</Button>
            <Button onClick={() => void submit()} disabled={saving || !hasDraft} loading={saving}>
              {saving ? null : <Loader2 className="mr-1.5 size-4 animate-spin motion-reduce:animate-none" aria-hidden />} Simpan SOP
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
