'use client';

import { useCallback, useEffect, useMemo, useState } from 'react';
import Link from 'next/link';
import { toast } from 'sonner';
import { AlertTriangle, Check, Loader2, Play, Plus, RefreshCw, Trash2 } from 'lucide-react';

import { StatusBadge } from '@/components/vn/status-badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import { EmptyState } from '@/components/ui/empty-state';
import { ErrorState } from '@/components/ui/error-state';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Progress } from '@/components/ui/progress';
import { Skeleton } from '@/components/ui/skeleton';
import { Textarea } from '@/components/ui/textarea';
import {
  deleteTest,
  fetchTestResults,
  fetchTests,
  runTests,
  saveTest,
} from '@/lib/elevenagents-api';
import type { TestQuota, TestResultRow, TestScenario } from '@/lib/elevenagents-api';
import { testStatusMeta } from '@/lib/agent-features';
import { apiErrorMessage } from '@/lib/i18n/errors';
import { useT } from '@/lib/i18n/use-t';
import { cn } from '@/lib/utils';

/**
 * Uji otomatis (fitur 13).
 *
 * Skenario disimpan sebagai harapan bisnis (ucapan pelanggan + perilaku yang
 * diharapkan), lalu simulasi dijalankan lewat server. Hasil memakai empat status
 * yang jujur — termasuk "Menunggu" saat agen belum terhubung ke layanan suara.
 * Kuota bulanan dan biaya kredit ditampilkan dari respons server, bukan dikarang.
 */

const DIALOG_CLS = 'vn-console !bg-card sm:max-w-[560px]';

const FOCUS_RING = 'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[hsl(var(--ring))] focus-visible:ring-offset-2';
const TONE_VARIANT = { success: 'green', warning: 'amber', danger: 'red', neutral: 'gray' } as const;

type Draft = { test_id: string; name: string; utterances: string; expected: string };
type Editing = { mode: 'create' | 'update'; draft: Draft };

function emptyDraft(): Draft {
  return { test_id: '', name: '', utterances: '', expected: '' };
}

function toDraft(scenario: TestScenario): Draft {
  return {
    test_id: scenario.test_id,
    name: scenario.name,
    utterances: (scenario.utterances ?? []).join('\n'),
    expected: scenario.expected_behavior ?? '',
  };
}

function utterancesOf(draft: Draft): string[] {
  return draft.utterances
    .split('\n')
    .map((line) => line.trim())
    .filter(Boolean);
}

function StatusChip({ status }: { status: string }) {
  const meta = testStatusMeta(status);
  return <StatusBadge variant={TONE_VARIANT[meta.tone]}>{meta.label}</StatusBadge>;
}

export function AutomatedTestingPanel() {
  const { t } = useT();
  const [scenarios, setScenarios] = useState<TestScenario[]>([]);
  const [suggested, setSuggested] = useState<TestScenario[]>([]);
  const [quota, setQuota] = useState<TestQuota | null>(null);
  const [creditFee, setCreditFee] = useState(0);
  const [results, setResults] = useState<TestResultRow[]>([]);
  const [history, setHistory] = useState<TestResultRow[]>([]);
  const [selected, setSelected] = useState<Set<string>>(new Set());

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [running, setRunning] = useState(false);
  const [creditsCharged, setCreditsCharged] = useState(0);

  const [editing, setEditing] = useState<Editing | null>(null);
  const [saveError, setSaveError] = useState('');
  const [saving, setSaving] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await fetchTests();
      setScenarios(data.scenarios ?? []);
      setSuggested(data.suggested ?? []);
      setQuota(data.quota ?? null);
      setCreditFee(data.credit_fee ?? 0);
      setSelected(new Set((data.scenarios ?? []).map((item) => item.test_id)));
      try {
        const past = await fetchTestResults(30);
        setHistory(past.results ?? []);
        if (past.quota) setQuota(past.quota);
      } catch {
        setHistory([]);
      }
    } catch (e) {
      setError(apiErrorMessage(e, t.common.httpError));
    } finally {
      setLoading(false);
    }
  }, [t.common.httpError]);

  useEffect(() => {
    void load();
  }, [load]);

  const selectedIds = useMemo(() => scenarios.filter((item) => selected.has(item.test_id)).map((item) => item.test_id), [scenarios, selected]);
  const quotaReached = !!quota && quota.limit > 0 && quota.remaining <= 0;

  function toggle(id: string) {
    setSelected((current) => {
      const next = new Set(current);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }

  function openCreate(from?: TestScenario) {
    setSaveError('');
    setEditing({
      mode: 'create',
      draft: from
        ? { test_id: '', name: from.name, utterances: (from.utterances ?? []).join('\n'), expected: from.expected_behavior ?? '' }
        : emptyDraft(),
    });
  }

  function openEdit(scenario: TestScenario) {
    setSaveError('');
    setEditing({ mode: 'update', draft: toDraft(scenario) });
  }

  async function submit() {
    if (!editing || saving) return;
    const name = editing.draft.name.trim();
    const utterances = utterancesOf(editing.draft);
    if (!name) {
      setSaveError('Beri nama skenario lebih dulu.');
      return;
    }
    if (utterances.length === 0) {
      setSaveError('Tulis minimal satu ucapan pelanggan.');
      return;
    }
    if (utterances.length > 20) {
      setSaveError('Maksimal 20 ucapan per skenario.');
      return;
    }
    setSaving(true);
    setSaveError('');
    try {
      const scenario: TestScenario = {
        test_id: editing.draft.test_id || `uji_${Date.now().toString(36)}`,
        name,
        utterances,
        expected_behavior: editing.draft.expected.trim(),
      };
      const result = await saveTest(scenario, editing.mode);
      setScenarios(result.scenarios ?? []);
      setSelected((current) => new Set([...current, scenario.test_id]));
      setEditing(null);
      toast.success(editing.mode === 'update' ? 'Skenario diperbarui.' : 'Skenario tersimpan.');
    } catch (e) {
      setSaveError(apiErrorMessage(e, t.common.httpError));
    } finally {
      setSaving(false);
    }
  }

  async function remove(scenario: TestScenario) {
    if (!window.confirm(`Hapus skenario "${scenario.name}"?`)) return;
    try {
      const result = await deleteTest(scenario.test_id);
      setScenarios(result.scenarios ?? []);
      setSelected((current) => {
        const next = new Set(current);
        next.delete(scenario.test_id);
        return next;
      });
      toast.success('Skenario dihapus.');
    } catch (e) {
      toast.error(apiErrorMessage(e, t.common.httpError));
    }
  }

  async function run() {
    if (running) return;
    const ids = selectedIds.length ? selectedIds : scenarios.map((item) => item.test_id);
    if (ids.length === 0) {
      toast.error('Belum ada skenario untuk dijalankan.');
      return;
    }
    setRunning(true);
    try {
      const result = await runTests(ids, true);
      setResults(result.results ?? []);
      setQuota(result.quota ?? quota);
      setCreditsCharged(result.credits_charged ?? 0);
      const completed = (result.results ?? []).filter((row) => row.status !== 'menunggu');
      const failed = completed.filter((row) => row.status === 'gagal' || row.status === 'perlu_perbaikan').length;
      if (result.credits_charged > 0) {
        toast.message(`Simulasi memakai ${result.credits_charged} kredit di luar kuota bulanan.`);
      }
      if (completed.length > 0) {
        toast.success(failed ? `${completed.length} skenario diproses. ${failed} perlu ditinjau.` : `${completed.length} skenario diuji.`);
      }
      if (result.warnings?.length) toast.message(result.warnings[0]);
      try {
        const past = await fetchTestResults(30);
        setHistory(past.results ?? []);
      } catch {
        /* riwayat bersifat tambahan; hasil run tetap tampil */
      }
    } catch (e) {
      const status = (e as { status?: number } | null)?.status;
      toast.error(
        status === 402
          ? 'Kuota uji bulan ini habis dan kredit tidak cukup. Top-up kredit atau tunggu siklus berikutnya.'
          : apiErrorMessage(e, t.common.httpError),
      );
    } finally {
      setRunning(false);
    }
  }

  if (loading) {
    return (
      <div className="flex flex-col gap-3" aria-busy="true">
        <Skeleton className="h-8 w-64" />
        <Skeleton className="h-32 w-full" />
        <Skeleton className="h-32 w-full" />
      </div>
    );
  }
  if (error) return <ErrorState message={error} onRetry={() => void load()} />;

  const shownResults = results.length ? results : history;

  return (
    <div className="flex flex-col gap-4" data-testid="automated-testing">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <h2 className="text-lg font-semibold text-foreground">Uji otomatis</h2>
          <p className="mt-0.5 max-w-prose text-sm leading-relaxed text-muted-foreground">
            Simpan skenario percakapan penting, lalu jalankan bersama untuk melihat apakah agen menanganinya dengan benar.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button variant="ghost" size="sm" onClick={() => void load()}>
            <RefreshCw className="mr-1.5 size-3.5" aria-hidden /> Muat ulang
          </Button>
          <Button variant="outline" size="sm" onClick={() => openCreate()}>
            <Plus className="mr-1.5 size-4" aria-hidden /> Skenario baru
          </Button>
          <Button size="sm" onClick={() => void run()} disabled={running || scenarios.length === 0} loading={running}>
            {running ? null : <Play className="mr-1.5 size-4" aria-hidden />} Jalankan simulasi
          </Button>
        </div>
      </div>

      {quota ? (
        <div className="rounded-[10px] border border-[hsl(var(--border))] bg-card p-3">
          <div className="flex flex-wrap items-baseline justify-between gap-2">
            <p className="text-xs text-muted-foreground">
              Sisa uji bulan ini: <span className="font-semibold tabular-nums text-foreground">{quota.remaining}</span> dari {quota.limit}
            </p>
            <span className="vn-chip">Siklus mulai {quota.cycle_key}</span>
          </div>
          <Progress
            className="mt-2"
            ariaLabel="Pemakaian kuota uji bulan ini"
            value={quota.limit > 0 ? ((quota.limit - quota.remaining) / quota.limit) * 100 : 0}
          />
          <p className="mt-2 inline-flex items-start gap-1.5 text-[11px] leading-relaxed text-muted-foreground">
            <AlertTriangle className="mt-0.5 size-3 shrink-0" aria-hidden />
            {creditFee > 0
              ? `Kuota habis tidak memblokir uji: setiap simulasi berikutnya memakai ${creditFee} kredit.`
              : 'Simulasi memakai kuota bulanan paket Anda.'}
          </p>
        </div>
      ) : null}

      {scenarios.length === 0 ? (
        <EmptyState
          icon={Check}
          title="Belum ada skenario uji"
          description="Mulai dari contoh yang sudah disiapkan, atau tulis sendiri pertanyaan pelanggan yang paling sering muncul."
          action={<Button onClick={() => openCreate()}><Plus className="mr-1.5 size-4" aria-hidden /> Buat skenario</Button>}
        />
      ) : (
        <ul className="flex flex-col gap-2">
          {scenarios.map((scenario) => {
            const active = selected.has(scenario.test_id);
            return (
              <li key={scenario.test_id}>
                <Card>
                  <CardContent className="flex flex-col gap-2 p-3">
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <label className="flex min-w-0 items-start gap-2">
                        <input
                          type="checkbox"
                          className="mt-1 size-4 shrink-0 rounded-sm accent-[hsl(var(--primary))] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[hsl(var(--ring))]"
                          checked={active}
                          onChange={() => toggle(scenario.test_id)}
                          aria-label={`Sertakan ${scenario.name} dalam simulasi`}
                        />
                        <span className="min-w-0">
                          <span className="block text-sm font-semibold text-foreground">{scenario.name}</span>
                          <span className="mt-0.5 block text-[11px] text-muted-foreground">
                            {(scenario.utterances ?? []).length} ucapan
                            {scenario.expected_behavior ? `. Diharapkan: ${scenario.expected_behavior}` : ''}
                          </span>
                        </span>
                      </label>
                      <div className="flex shrink-0 items-center gap-1">
                        <Button variant="outline" size="sm" onClick={() => openEdit(scenario)}>Ubah</Button>
                        <Button variant="ghost" size="icon" aria-label={`Hapus ${scenario.name}`} onClick={() => void remove(scenario)}>
                          <Trash2 className="size-4" aria-hidden />
                        </Button>
                      </div>
                    </div>
                    <ul className="flex flex-col gap-0.5 pl-6">
                      {(scenario.utterances ?? []).slice(0, 3).map((utterance, index) => (
                        <li key={index} className="text-xs text-muted-foreground">“{utterance}”</li>
                      ))}
                      {(scenario.utterances ?? []).length > 3 ? (
                        <li className="text-[11px] text-muted-foreground">+{(scenario.utterances ?? []).length - 3} ucapan lain</li>
                      ) : null}
                    </ul>
                  </CardContent>
                </Card>
              </li>
            );
          })}
        </ul>
      )}

      {suggested.length > 0 ? (
        <Card>
          <CardContent className="flex flex-col gap-2 p-4">
            <div>
              <h3 className="text-sm font-semibold text-foreground">Contoh skenario siap pakai</h3>
              <p className="mt-0.5 text-xs leading-relaxed text-muted-foreground">Tambahkan sebagai skenario baru bila relevan untuk bisnis Anda.</p>
            </div>
            <ul className="flex flex-col divide-y divide-[hsl(var(--border))] rounded-[10px] border border-[hsl(var(--border))]">
              {suggested.slice(0, 6).map((item) => (
                <li key={item.test_id} className="flex flex-wrap items-center justify-between gap-2 px-3 py-2">
                  <div className="min-w-0">
                    <p className="text-sm text-foreground">{item.name}</p>
                    <p className="text-[11px] text-muted-foreground">“{(item.utterances ?? [])[0] ?? ''}”</p>
                  </div>
                  <Button variant="outline" size="sm" onClick={() => openCreate(item)}>
                    <Plus className="mr-1 size-3.5" aria-hidden /> Tambahkan
                  </Button>
                </li>
              ))}
            </ul>
          </CardContent>
        </Card>
      ) : null}

      <Card>
        <CardContent className="flex flex-col gap-3 p-4">
          <div className="flex flex-wrap items-start justify-between gap-2">
            <div className="min-w-0">
              <h3 className="text-sm font-semibold text-foreground">Hasil simulasi</h3>
              <p className="mt-0.5 max-w-prose text-xs leading-relaxed text-muted-foreground">
                Hasil datang dari server. “Menunggu” berarti simulasi belum berjalan karena agen belum terhubung ke layanan suara.
              </p>
            </div>
            {creditsCharged > 0 ? <span className="vn-chip">{creditsCharged} kredit terpakai</span> : null}
          </div>

          {quotaReached && results.length === 0 ? (
            <p className="rounded-[10px] border border-[hsl(var(--border))] bg-[hsl(var(--secondary))] px-3 py-2 text-xs leading-relaxed text-muted-foreground">
              Kuota uji bulan ini habis. Simulasi berikutnya memakai kredit; bila kredit tidak cukup, top-up kredit atau tunggu siklus berikutnya.
            </p>
          ) : null}

          {shownResults.length === 0 ? (
            <p className="text-xs text-muted-foreground">Belum ada hasil. Pilih skenario lalu tekan “Jalankan simulasi”.</p>
          ) : (
            <ul className="flex flex-col gap-2">
              {shownResults.slice(0, 12).map((row, index) => {
                const meta = testStatusMeta(row.status);
                return (
                  <li key={`${row.test_id}-${index}`} className="rounded-[10px] border border-[hsl(var(--border))] p-3">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <p className="min-w-0 text-sm font-medium text-foreground">{row.name || row.test_id}</p>
                      <StatusChip status={row.status} />
                    </div>
                    <p className="mt-1 text-xs leading-relaxed text-muted-foreground">{row.summary || meta.hint}</p>
                    {row.details?.length ? (
                      <ul className="mt-1 list-inside list-disc space-y-0.5 text-[11px] text-muted-foreground">
                        {row.details.slice(0, 4).map((detail, detailIndex) => (
                          <li key={detailIndex}>{detail}</li>
                        ))}
                      </ul>
                    ) : null}
                  </li>
                );
              })}
            </ul>
          )}

          {history.length > 0 && results.length === 0 ? (
            <p className="text-[11px] text-muted-foreground">Menampilkan hasil terakhir yang tersimpan (30 hari).</p>
          ) : null}
        </CardContent>
      </Card>

      <p className="text-[11px] leading-relaxed text-muted-foreground">
        Simulasi memakai data contoh dan tidak menelepon nomor sungguhan. Kuota dan kredit mengikuti paket Anda;{' '}
        <Link className="underline" href="/billing">halaman Tagihan</Link> menjelaskan sisa kuota.
      </p>

      <Dialog open={!!editing} onOpenChange={(open) => { if (!open) setEditing(null); }}>
        <DialogContent className={DIALOG_CLS}>
          <DialogHeader>
            <DialogTitle>{editing?.mode === 'update' ? 'Ubah skenario uji' : 'Skenario uji baru'}</DialogTitle>
            <DialogDescription>
              Tulis ucapan pelanggan dan perilaku yang Anda harapkan. Agen diuji dengan skenario ini saja.
            </DialogDescription>
          </DialogHeader>

          {editing ? (
            <div className="flex flex-col gap-3">
              <div className="space-y-1.5">
                <Label htmlFor="test-name">Nama skenario</Label>
                <Input
                  id="test-name"
                  value={editing.draft.name}
                  maxLength={80}
                  placeholder="Contoh: Tanya jam buka"
                  onChange={(event) => setEditing({ ...editing, draft: { ...editing.draft, name: event.target.value } })}
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="test-utterances">Ucapan pelanggan</Label>
                <Textarea
                  id="test-utterances"
                  rows={4}
                  value={editing.draft.utterances}
                  placeholder={'Jam buka sampai jam berapa?\nBisa reservasi untuk 4 orang?'}
                  onChange={(event) => setEditing({ ...editing, draft: { ...editing.draft, utterances: event.target.value } })}
                />
                <p className="text-[11px] text-muted-foreground">Satu ucapan per baris, berurutan seperti percakapan sungguhan.</p>
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="test-expected">Perilaku yang diharapkan</Label>
                <Textarea
                  id="test-expected"
                  rows={2}
                  value={editing.draft.expected}
                  placeholder="Contoh: Menyebut jam buka dan menawarkan mencatat permintaan."
                  onChange={(event) => setEditing({ ...editing, draft: { ...editing.draft, expected: event.target.value } })}
                />
              </div>
              {saveError ? <p className="text-sm text-destructive" role="alert">{saveError}</p> : null}
            </div>
          ) : null}

          <DialogFooter className="gap-2">
            <Button variant="outline" onClick={() => setEditing(null)} disabled={saving}>Batal</Button>
            <Button onClick={() => void submit()} loading={saving} disabled={saving}>
              {saving ? null : <Loader2 className="mr-1.5 size-4 animate-spin motion-reduce:animate-none" aria-hidden />} Simpan skenario
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
