'use client';

import { useCallback, useEffect, useMemo, useState } from 'react';
import Link from 'next/link';
import { useParams } from 'next/navigation';
import { toast } from 'sonner';
import { AlertTriangle, ArrowLeft, Check, Loader2, Play, Plus, Trash2 } from 'lucide-react';

import { Button } from '@/components/ui/button';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Skeleton } from '@/components/ui/skeleton';
import { apiErrorMessage } from '@/lib/i18n/errors';
import { useT } from '@/lib/i18n/use-t';
import {
  activateAutomation,
  deactivateAutomation,
  dryRunAutomation,
  fetchAutomation,
  fetchAutomationTemplates,
  saveAutomation,
} from '@/lib/flow/api';
import type { AutomationTemplatesPayload } from '@/lib/flow/api';
import type {
  AutomationAudience,
  AutomationStep,
  AutomationStatus,
  AutomationVersion,
  DryRunPayload,
} from '@/lib/flow/types';

/**
 * Penyusun otomasi (K20, K21).
 *
 * Pemeriksaan tetap datang dari server: daftar masalah per langkah dan
 * persyaratan yang belum siap ditampilkan apa adanya, dan tombol Aktifkan
 * ditolak server bila ada error. Uji interaktif memakai endpoint dry-run yang
 * tidak pernah memanggil pengirim.
 */

type Loaded = AutomationVersion & {
  id: string;
  status: AutomationStatus;
  audience: AutomationAudience;
  dirty: boolean;
  runs_7d: number;
  recent_effects?: { kind: string; status: string; created_at: string }[] | null;
  last_channel_hold?: string | null;
  issues: Record<string, string[]>;
  requirements: { ok: boolean; text: string }[];
  how_it_works: string[];
};

function newId() {
  return `s_${Math.random().toString(36).slice(2, 10)}`;
}

function walk(steps: AutomationStep[]): AutomationStep[] {
  return steps.flatMap((step) => [step, ...walk(step.yes || []), ...walk(step.no || [])]);
}

export default function AutomationEditorPage() {
  const params = useParams<{ id: string }>();
  const automationId = String(params?.id || '');
  const { t, locale } = useT();

  const [data, setData] = useState<Loaded | null>(null);
  const [version, setVersion] = useState<AutomationVersion | null>(null);
  const [catalogue, setCatalogue] = useState<AutomationTemplatesPayload | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [selectedStep, setSelectedStep] = useState<string | null>(null);
  const [dryRun, setDryRun] = useState<DryRunPayload | null>(null);
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [pendingAnswer, setPendingAnswer] = useState('');
  const [pendingStepId, setPendingStepId] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [detail, gallery] = await Promise.all([
        fetchAutomation(automationId),
        fetchAutomationTemplates(),
      ]);
      setCatalogue(gallery);
      const draft = (detail.draft || {}) as Partial<AutomationVersion>;
      const loaded: Loaded = {
        id: detail.id,
        status: detail.status,
        audience: detail.audience,
        dirty: detail.dirty,
        runs_7d: detail.runs_7d,
        recent_effects: detail.recent_effects,
        last_channel_hold: detail.last_channel_hold,
        issues: detail.issues,
        requirements: detail.requirements,
        how_it_works: detail.how_it_works,
        name: draft.name || '',
        trigger: draft.trigger || { type: 'request_new' },
        steps: (draft.steps || []) as AutomationStep[],
      };
      setData(loaded);
      setVersion({ name: loaded.name, trigger: loaded.trigger, steps: loaded.steps });
    } catch (e) {
      setError(apiErrorMessage(e, t.common.httpError));
    } finally {
      setLoading(false);
    }
  }, [automationId, t.common.httpError]);

  useEffect(() => {
    void load();
  }, [load]);

  const issues = data?.issues || {};
  const errorCount = useMemo(
    () => Object.values(issues).reduce((sum, messages) => sum + messages.length, 0),
    [issues],
  );
  const allSteps = useMemo(() => (version ? walk(version.steps) : []), [version]);
  const hasAsk = allSteps.some((s) => s.type === 'ask');
  const availableVars = useMemo(() => {
    if (!catalogue || !version) return [] as string[];
    const base = ['bisnis', 'jam_buka', ...(catalogue.triggers[version.trigger.type]?.vars || [])];
    return hasAsk ? [...base, 'jawaban'] : base;
  }, [catalogue, version, hasAsk]);

  const patch = (updater: (draft: AutomationVersion) => void) => {
    setVersion((current) => {
      if (!current) return current;
      const next = JSON.parse(JSON.stringify(current)) as AutomationVersion;
      updater(next);
      return next;
    });
  };

  const save = async () => {
    if (!version) return;
    setBusy('save');
    try {
      await saveAutomation(automationId, version);
      toast.success('Draf tersimpan.');
      await load();
    } catch (e) {
      toast.error(apiErrorMessage(e, t.common.httpError));
    } finally {
      setBusy(null);
    }
  };

  const activate = async () => {
    if (!version) return;
    setBusy('activate');
    try {
      await saveAutomation(automationId, version);
      await activateAutomation(automationId);
      toast.success('Otomasi aktif dan berjalan pada pemicunya.');
      await load();
    } catch (e) {
      const detail = (e as { detail?: { errors?: string[]; message?: string } })?.detail;
      const messages = detail?.errors?.length ? detail.errors : [apiErrorMessage(e, t.common.httpError)];
      toast.error(messages[0]);
    } finally {
      setBusy(null);
    }
  };

  const turnOff = async () => {
    setBusy('off');
    try {
      await deactivateAutomation(automationId);
      toast.success('Otomasi nonaktif.');
      await load();
    } catch (e) {
      toast.error(apiErrorMessage(e, t.common.httpError));
    } finally {
      setBusy(null);
    }
  };

  const run = async (extraAnswers: Record<string, string> = {}) => {
    setBusy('test');
    try {
      const result = await dryRunAutomation(automationId, { ...answers, ...extraAnswers });
      setDryRun(result);
      setPendingStepId(null);
      setPendingAnswer('');
    } catch (e) {
      toast.error(apiErrorMessage(e, t.common.httpError));
    } finally {
      setBusy(null);
    }
  };

  const stepsFor = (list: AutomationStep[], lane: 'root' | 'yes' | 'no', depth = 0) => {
    const rows: { step: AutomationStep; lane: string; depth: number }[] = [];
    list.forEach((step, index) => {
      rows.push({ step, lane, depth });
      for (const key of ['yes', 'no'] as const) {
        const children = step[key] || [];
        if (children.length) {
          rows.push(...stepsFor(children, key, depth + 1));
        }
      }
      void index;
    });
    return rows;
  };

  if (loading) {
    return (
      <div className="flex flex-col gap-3" aria-busy="true">
        <Skeleton className="h-10 w-64" />
        <Skeleton className="h-32 w-full" />
        <Skeleton className="h-64 w-full" />
      </div>
    );
  }
  if (error || !data || !version || !catalogue) {
    return (
      <Card>
        <CardContent className="flex flex-col items-start gap-3 p-6">
          <p className="text-sm text-muted-foreground">{error || 'Otomasi tidak ditemukan.'}</p>
          <Link className="text-sm underline" href="/automations">
            Kembali ke daftar Otomasi
          </Link>
        </CardContent>
      </Card>
    );
  }

  const isActive = data.status === 'active';
  const stepRows = stepsFor(version.steps, 'root');
  const selected = allSteps.find((s) => s.id === selectedStep) || null;

  return (
    <div className="flex flex-col gap-4">
      <header className="vn-pagehead">
        <div>
          <Link className="flex items-center gap-1 text-xs text-muted-foreground" href="/automations">
            <ArrowLeft className="h-3.5 w-3.5" aria-hidden /> Otomasi
          </Link>
          <h2 className="vn-pagehead__title">{version.name || 'Otomasi tanpa nama'}</h2>
          {/* §6.6 — tanpa pemisah titik tengah: tiga fakta sebagai chip terpisah. */}
          <div className="mt-1 flex flex-wrap items-center gap-2 text-xs">
            <span className="vn-chip">{isActive ? 'Aktif' : data.status === 'off' ? 'Nonaktif' : 'Draf'}</span>
            <span className="vn-chip">
              {data.audience === 'customer' ? 'ke pelanggan (WhatsApp)'
                : data.audience === 'system' ? 'ke sistem lain (webhook)'
                : 'ke tim (email)'}
            </span>
            <span className="text-muted-foreground">{data.runs_7d} kali dalam 7 hari</span>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button variant="outline" onClick={() => void save()} disabled={busy === 'save'} className="focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[hsl(var(--ring))] active:opacity-80 disabled:opacity-50">
            {busy === 'save' ? <Loader2 className="mr-2 h-4 w-4 animate-spin motion-reduce:animate-none" /> : <Check className="mr-2 h-4 w-4" />}
            Simpan draf
          </Button>
          <Button variant="outline" onClick={() => void run()} disabled={busy === 'test'}>
            {busy === 'test' ? <Loader2 className="mr-2 h-4 w-4 animate-spin motion-reduce:animate-none" /> : <Play className="mr-2 h-4 w-4" />}
            Uji
          </Button>
          {isActive ? (
            <Button variant="outline" onClick={() => void turnOff()} disabled={busy === 'off'}>
              Nonaktifkan
            </Button>
          ) : (
            <Button onClick={() => void activate()} disabled={busy === 'activate' || errorCount > 0} className="focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[hsl(var(--ring))] active:opacity-80 disabled:opacity-50">
              {busy === 'activate' ? <Loader2 className="mr-2 h-4 w-4 animate-spin motion-reduce:animate-none" /> : null}
              Aktifkan
            </Button>
          )}
        </div>
      </header>

      {errorCount > 0 && (
        <Card>
          <CardContent className="flex flex-col gap-2 p-4">
            <p className="flex items-center gap-2 text-sm font-medium">
              <AlertTriangle className="h-4 w-4 text-destructive" aria-hidden />
              {errorCount} hal harus diperbaiki sebelum otomasi bisa aktif.
            </p>
            {Object.entries(issues).map(([nodeId, messages]) =>
              messages.map((message, index) => (
                <p key={`${nodeId}-${index}`} className="text-sm text-muted-foreground">
                  {nodeId === 'trigger' ? 'Pemicu' : 'Langkah'}: {message}
                </p>
              )),
            )}
          </CardContent>
        </Card>
      )}

      <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(0,340px)]">
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-base">Pemicu dan langkah</CardTitle>
          </CardHeader>
          <CardContent className="flex flex-col gap-3 p-4">
            <div className="grid gap-2 sm:grid-cols-2">
              <div className="flex flex-col gap-1">
                <Label htmlFor="wf-name">Nama otomasi</Label>
                <Input
                  id="wf-name"
                  value={version.name}
                  onChange={(event) => patch((draft) => { draft.name = event.target.value; })}
                />
              </div>
              <div className="flex flex-col gap-1">
                <Label htmlFor="wf-trigger">Pemicu</Label>
                <select
                  id="wf-trigger"
                  className="vn-select"
                  value={version.trigger.type}
                  onChange={(event) => patch((draft) => {
                    draft.trigger = { type: event.target.value as AutomationVersion['trigger']['type'] };
                  })}
                >
                  {Object.entries(catalogue.triggers).map(([id, trigger]) => (
                    <option key={id} value={id}>{trigger.label}</option>
                  ))}
                </select>
                <p className="text-xs text-muted-foreground">
                  {catalogue.triggers[version.trigger.type]?.desc}
                </p>
              </div>
            </div>

            <ol className="flex flex-col gap-2">
              {stepRows.map(({ step, lane, depth }) => {
                const stepIssues = issues[step.id] || [];
                const label = catalogue.stepTypes[step.type]?.label || step.type;
                return (
                  <li
                    key={step.id}
                    style={{ marginLeft: Math.min(depth, 3) * 16 }}
                    className="flex flex-col gap-1"
                  >
                    {lane !== 'root' && (
                      <span className="text-xs text-muted-foreground">
                        Jalur {catalogue.lanes[version.steps.find((s) => (s.yes || []).includes(step) || (s.no || []).includes(step))?.type || 'branch']?.[lane === 'yes' ? 0 : 1] || lane}
                      </span>
                    )}
                    <div className="flex flex-wrap items-center gap-2">
                      <button
                        type="button"
                        className="vn-row flex-1"
                        data-active={selectedStep === step.id ? 'true' : undefined}
                        onClick={() => setSelectedStep(step.id)}
                      >
                        <span className="truncate">
                          {label}
                          {step.type === 'message' || step.type === 'notify' || step.type === 'ask'
                            ? `: ${(step.text || '').slice(0, 48) || 'belum diisi'}`
                            : ''}
                        </span>
                        {stepIssues.length > 0 && (
                          <span className="flex items-center gap-1 text-xs text-destructive">
                            <AlertTriangle className="h-3.5 w-3.5" aria-hidden /> {stepIssues.length}
                          </span>
                        )}
                      </button>
                      <Button
                        variant="ghost"
                        size="icon"
                        aria-label={`Buang langkah ${label}`}
                        onClick={() => patch((draft) => {
                          draft.steps = draft.steps.filter((s) => s.id !== step.id);
                          for (const parent of walk(draft.steps)) {
                            if (parent.yes) parent.yes = parent.yes.filter((s) => s.id !== step.id);
                            if (parent.no) parent.no = parent.no.filter((s) => s.id !== step.id);
                          }
                        })}
                      >
                        <Trash2 className="h-4 w-4" />
                      </Button>
                    </div>
                  </li>
                );
              })}
            </ol>

            <div className="flex flex-wrap gap-2">
              {Object.entries(catalogue.stepTypes).map(([id, meta]) => (
                <Button
                  key={id}
                  variant="outline"
                  size="sm"
                  onClick={() => {
                    const defaults = catalogue.stepDefaults[id] || {};
                    const step: AutomationStep = { id: newId(), type: id as AutomationStep['type'], ...defaults };
                    patch((draft) => { draft.steps.push(step); });
                    setSelectedStep(step.id);
                  }}
                >
                  <Plus className="mr-1 h-3.5 w-3.5" aria-hidden /> {meta.label}
                </Button>
              ))}
            </div>

            {selected && (
              <StepPanel
                step={selected}
                catalogue={catalogue}
                availableVars={availableVars}
                issues={issues[selected.id] || []}
                onChange={(updater) => patch((draft) => {
                  const target = walk(draft.steps).find((s) => s.id === selected.id);
                  if (target) updater(target);
                })}
              />
            )}
          </CardContent>
        </Card>

        <div className="flex flex-col gap-4">
          {data.last_channel_hold && <p role="status" className="text-sm text-muted-foreground">
            {data.last_channel_hold === 'official_customer_workflow_not_enabled'
              ? (locale === 'en' ? 'The last customer message was skipped. Use the Inbox to review and reply on the official channel.' : 'Pesan pelanggan terakhir dilewati. Tinjau dan balas melalui Inbox pada kanal resmi.')
              : (locale === 'en' ? 'The last customer message was skipped during the WhatsApp channel change. Check Integrations before following up.' : 'Pesan pelanggan terakhir dilewati selama peralihan kanal WhatsApp. Periksa Integrasi sebelum menindaklanjuti.')}
          </p>}
          {data.recent_effects && data.recent_effects.length > 0 && (
            <Card>
              <CardHeader className="pb-2"><CardTitle className="text-base">{locale === 'en' ? 'Recent deliveries' : 'Pengiriman terakhir'}</CardTitle></CardHeader>
              <CardContent className="p-4">
                <ul className="space-y-2 text-sm">
                  {data.recent_effects.map((event, index) => {
                    const kind: Record<string, string> = { message: 'WhatsApp', notify: 'Email', webhook: 'Webhook' };
                    const status: Record<string, [string, string]> = {
                      claimed: ['Menunggu hasil', 'Awaiting outcome'], queued: ['Dalam antrean', 'Queued'],
                      sent: ['Terkirim', 'Sent'], skipped: ['Dilewati', 'Skipped'], failed: ['Gagal', 'Failed'],
                      unknown: ['Perlu diperiksa', 'Needs review'],
                    };
                    const at = new Date(event.created_at);
                    return <li key={`${event.created_at}-${index}`}>{kind[event.kind] || event.kind} · {status[event.status]?.[locale === 'en' ? 1 : 0] || event.status}
                      {' '}<time className="text-muted-foreground" dateTime={event.created_at}>{Number.isNaN(at.getTime()) ? '' : at.toLocaleString(locale === 'en' ? 'en-GB' : 'id-ID', { dateStyle: 'short', timeStyle: 'short' })}</time>
                    </li>;
                  })}
                </ul>
              </CardContent>
            </Card>
          )}
          <Card>
            <CardHeader className="pb-2">
              <CardTitle className="text-base">Cara kerjanya</CardTitle>
            </CardHeader>
            <CardContent className="flex flex-col gap-2 p-4">
              {data.how_it_works.map((line, index) => (
                <p key={index} className="text-sm text-muted-foreground">{line}</p>
              ))}
              {data.requirements.length > 0 && (
                <div className="mt-2 flex flex-col gap-1">
                  <p className="text-xs font-medium">Yang perlu disiapkan</p>
                  {data.requirements.map((req, index) => (
                    <p key={index} className="text-xs text-muted-foreground">
                      {req.ok ? 'Siap' : 'Belum siap'}: {req.text}
                    </p>
                  ))}
                </div>
              )}
            </CardContent>
          </Card>

          <Card>
            <CardHeader className="pb-2">
              <CardTitle className="text-base">Uji tanpa mengirim</CardTitle>
            </CardHeader>
            <CardContent className="flex flex-col gap-2 p-4">
              <p className="text-sm text-muted-foreground">
                Uji menampilkan langkah yang akan berjalan dengan data contoh. Tidak ada pesan,
                email, atau webhook yang dikirim.
              </p>
              <Button variant="outline" size="sm" onClick={() => void run()} disabled={busy === 'test'}>
                Jalankan uji
              </Button>
              {dryRun && (
                <div className="flex flex-col gap-2">
                  <p className="text-xs text-muted-foreground">{dryRun.note}</p>
                  <ol className="flex flex-col gap-1">
                    {dryRun.result.steps.map((step, index) => (
                      <li key={`${step.id}-${index}`} className="text-xs text-muted-foreground">
                        {index + 1}. {catalogue.stepTypes[step.type]?.label || step.type} · {step.status}
                        {step.detail ? ` · ${step.detail}` : ''}
                        {step.reason ? ` · ${step.reason}` : ''}
                        {step.text ? ` · "${step.text.slice(0, 90)}"` : ''}
                      </li>
                    ))}
                  </ol>
                  {dryRun.result.status === 'waiting' && dryRun.would_send.length >= 0 && (
                    <div className="flex flex-col gap-1">
                      <Label htmlFor="dry-answer">Jawaban pelanggan untuk uji</Label>
                      <Input
                        id="dry-answer"
                        value={pendingAnswer}
                        onChange={(event) => setPendingAnswer(event.target.value)}
                        placeholder="mis. 2"
                      />
                      <Button
                        size="sm"
                        variant="outline"
                        onClick={() => {
                          const askStep = allSteps.find((s) => s.type === 'ask');
                          if (!askStep) return;
                          const merged = { ...answers, [askStep.id]: pendingAnswer };
                          setAnswers(merged);
                          void run({ [askStep.id]: pendingAnswer });
                        }}
                      >
                        Kirim jawaban
                      </Button>
                    </div>
                  )}
                  {dryRun.would_send.length > 0 && (
                    <div className="flex flex-col gap-1">
                      <p className="text-xs font-medium">Yang akan dikirim</p>
                      {dryRun.would_send.map((call, index) => (
                        <p key={index} className="text-xs text-muted-foreground">
                          {call.channel} · {call.text.slice(0, 120)}
                        </p>
                      ))}
                    </div>
                  )}
                </div>
              )}
              {pendingStepId && <p className="text-xs text-muted-foreground">Langkah {pendingStepId}</p>}
            </CardContent>
          </Card>
        </div>
      </div>
    </div>
  );
}

function StepPanel({
  step,
  catalogue,
  availableVars,
  issues,
  onChange,
}: {
  step: AutomationStep;
  catalogue: AutomationTemplatesPayload;
  availableVars: string[];
  issues: string[];
  onChange: (updater: (step: AutomationStep) => void) => void;
}) {
  const label = catalogue.stepTypes[step.type]?.label || step.type;
  return (
    <div className="vn-panel">
      <p className="vn-panel__title">Atur langkah: {label}</p>
      {issues.map((message, index) => (
        <p key={index} className="text-sm text-destructive">{message}</p>
      ))}

      {(step.type === 'message' || step.type === 'notify' || step.type === 'ask') && (
        <>
          <Label htmlFor={`text-${step.id}`}>Teks pesan</Label>
          <textarea
            id={`text-${step.id}`}
            className="vn-textarea"
            rows={3}
            value={step.text || ''}
            onChange={(event) => onChange((draft) => { draft.text = event.target.value; })}
          />
          <div className="flex flex-wrap gap-1" aria-label="Variabel yang tersedia">
            {availableVars.map((name) => (
              <button
                key={name}
                type="button"
                className="vn-chip"
                onClick={() => onChange((draft) => { draft.text = `${draft.text || ''}{${name}}`; })}
              >
                {`{${name}}`} · {catalogue.vars[name] || name}
              </button>
            ))}
          </div>
          <p className="text-xs text-muted-foreground">
            Pratinjau: {renderPreview(step.text || '', catalogue.vars)}
          </p>
        </>
      )}

      {step.type === 'ask' && (
        <div className="grid gap-2 sm:grid-cols-2">
          <div className="flex flex-col gap-1">
            <Label htmlFor={`answer-${step.id}`}>Jenis jawaban</Label>
            <select
              id={`answer-${step.id}`}
              className="vn-select"
              value={step.answer || 'choice'}
              onChange={(event) => onChange((draft) => { draft.answer = event.target.value as AutomationStep['answer']; })}
            >
              {catalogue.answerTypes.map((type) => (
                <option key={type.id} value={type.id}>{type.label}</option>
              ))}
            </select>
          </div>
          <div className="flex flex-col gap-1">
            <Label htmlFor={`timeout-${step.id}`}>Batas waktu menunggu</Label>
            <div className="flex gap-2">
              <Input
                id={`timeout-${step.id}`}
                type="number"
                value={step.timeout ?? 6}
                onChange={(event) => onChange((draft) => { draft.timeout = Number(event.target.value); })}
              />
              <select
                className="vn-select"
                aria-label="Satuan batas waktu"
                value={step.timeoutUnit || 'jam'}
                onChange={(event) => onChange((draft) => { draft.timeoutUnit = event.target.value as AutomationStep['timeoutUnit']; })}
              >
                {catalogue.waitUnits.map((unit) => (
                  <option key={unit} value={unit}>{unit}</option>
                ))}
              </select>
            </div>
          </div>
          {step.answer === 'choice' && (
            <div className="flex flex-col gap-1 sm:col-span-2">
              <Label htmlFor={`options-${step.id}`}>Pilihan jawaban (pisahkan dengan koma)</Label>
              <Input
                id={`options-${step.id}`}
                value={(step.options || []).join(', ')}
                onChange={(event) => onChange((draft) => {
                  draft.options = event.target.value.split(',').map((o) => o.trim()).filter(Boolean);
                })}
              />
            </div>
          )}
        </div>
      )}

      {step.type === 'wait' && (
        <div className="grid gap-2 sm:grid-cols-2">
          <div className="flex flex-col gap-1">
            <Label htmlFor={`wait-mode-${step.id}`}>Cara menunggu</Label>
            <select
              id={`wait-mode-${step.id}`}
              className="vn-select"
              value={step.mode || 'for'}
              onChange={(event) => onChange((draft) => { draft.mode = event.target.value as AutomationStep['mode']; })}
            >
              <option value="for">Jeda durasi</option>
              <option value="before">Sebelum tanggal permintaan</option>
            </select>
          </div>
          <div className="flex flex-col gap-1">
            <Label htmlFor={`wait-amount-${step.id}`}>Lama</Label>
            <div className="flex gap-2">
              <Input
                id={`wait-amount-${step.id}`}
                type="number"
                value={step.amount ?? 30}
                onChange={(event) => onChange((draft) => { draft.amount = Number(event.target.value); })}
              />
              <select
                className="vn-select"
                aria-label="Satuan lama menunggu"
                value={step.unit || 'menit'}
                onChange={(event) => onChange((draft) => { draft.unit = event.target.value as AutomationStep['unit']; })}
              >
                {catalogue.waitUnits.map((unit) => (
                  <option key={unit} value={unit}>{unit}</option>
                ))}
              </select>
            </div>
          </div>
          {step.mode === 'before' && (
            <div className="flex flex-col gap-1">
              <Label htmlFor={`wait-at-${step.id}`}>Pukul</Label>
              <Input
                id={`wait-at-${step.id}`}
                value={step.at || '10:00'}
                onChange={(event) => onChange((draft) => { draft.at = event.target.value; })}
              />
            </div>
          )}
        </div>
      )}

      {step.type === 'branch' && (
        <div className="grid gap-2 sm:grid-cols-3">
          <div className="flex flex-col gap-1">
            <Label htmlFor={`var-${step.id}`}>Data</Label>
            <select
              id={`var-${step.id}`}
              className="vn-select"
              value={step.var || 'jawaban'}
              onChange={(event) => onChange((draft) => { draft.var = event.target.value; })}
            >
              {availableVars.map((name) => (
                <option key={name} value={name}>{catalogue.vars[name] || name}</option>
              ))}
            </select>
          </div>
          <div className="flex flex-col gap-1">
            <Label htmlFor={`op-${step.id}`}>Perbandingan</Label>
            <select
              id={`op-${step.id}`}
              className="vn-select"
              value={step.op || 'eq'}
              onChange={(event) => onChange((draft) => { draft.op = event.target.value as AutomationStep['op']; })}
            >
              {catalogue.ops.map((op) => (
                <option key={op.id} value={op.id}>{op.label}</option>
              ))}
            </select>
          </div>
          <div className="flex flex-col gap-1">
            <Label htmlFor={`value-${step.id}`}>Nilai</Label>
            <Input
              id={`value-${step.id}`}
              value={step.value || ''}
              onChange={(event) => onChange((draft) => { draft.value = event.target.value; })}
            />
          </div>
        </div>
      )}

      {step.type === 'update' && (
        <div className="flex flex-col gap-1">
          <Label htmlFor={`status-${step.id}`}>Status permintaan</Label>
          <select
            id={`status-${step.id}`}
            className="vn-select"
            value={step.status || 'completed'}
            onChange={(event) => onChange((draft) => { draft.status = event.target.value as AutomationStep['status']; })}
          >
            {catalogue.updateStatuses.map((status) => (
              <option key={status.id} value={status.id}>{status.label}</option>
            ))}
          </select>
        </div>
      )}

      {step.type === 'webhook' && (
        <div className="flex flex-col gap-1">
          <Label htmlFor={`url-${step.id}`}>Alamat web sistem Anda</Label>
          <Input
            id={`url-${step.id}`}
            value={step.url || ''}
            placeholder="https://"
            onChange={(event) => onChange((draft) => { draft.url = event.target.value; })}
          />
          <p className="text-xs text-muted-foreground">
            Hanya https dan alamat publik. Data dikirim bertanda tangan; rahasianya tidak ditampilkan.
          </p>
        </div>
      )}

      {step.type === 'run' && (
        <div className="flex flex-col gap-1">
          <Label htmlFor={`target-${step.id}`}>Otomasi yang dijalankan</Label>
          <Input
            id={`target-${step.id}`}
            value={step.target || ''}
            placeholder="id otomasi tujuan"
            onChange={(event) => onChange((draft) => { draft.target = event.target.value; })}
          />
        </div>
      )}
    </div>
  );
}

function renderPreview(text: string, vars: Record<string, string>): string {
  const sample: Record<string, string> = {
    nama: 'Rina', nomor: '0812-0000-0001', bisnis: 'Warung Sari', jam_buka: '10:00',
    kebutuhan: 'Reservasi meja, 4 orang', jam: '19:00', tanggal: 'besok', jumlah: '4',
    status: 'Perlu keputusan', tautan: 'voicenow.id/p/contoh', ringkasan: 'Reservasi empat orang',
    durasi: '2 menit', hasil: 'Permintaan dicatat', jawaban: 'Tetap datang',
  };
  return text.replace(/\{([a-z_]+)\}/g, (match, name: string) => sample[name] ?? match) || '—';
}
