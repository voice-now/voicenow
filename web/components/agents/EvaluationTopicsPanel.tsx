'use client';

import { useCallback, useEffect, useMemo, useState } from 'react';
import Link from 'next/link';
import { toast } from 'sonner';
import { Check, Loader2, Lock, Plus, RefreshCw, Trash2 } from 'lucide-react';

import { Button } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';
import { EmptyState } from '@/components/ui/empty-state';
import { ErrorState } from '@/components/ui/error-state';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Skeleton } from '@/components/ui/skeleton';
import { fetchBlueprint, fetchEvaluations, fetchTopics, saveBlueprint } from '@/lib/elevenagents-api';
import type {
  Blueprint,
  BlueprintResponse,
  DataCollectionField,
  EvaluationCriterion,
  EvaluationOverview,
  TopicsOverview,
} from '@/lib/elevenagents-api';
import {
  DATA_FIELD_PRESETS,
  EVALUATION_CRITERIA_PRESETS,
  EVALUATION_MAX_CRITERIA,
  planLabel,
} from '@/lib/agent-features';
import { apiErrorMessage } from '@/lib/i18n/errors';
import { useT } from '@/lib/i18n/use-t';
import { cn } from '@/lib/utils';

/**
 * Evaluasi & topik (fitur 4, 5, 10).
 *
 * Tiga bagian yang saling melengkapi:
 * 1. Data yang dicatat agen — preset singkat, batas jumlah per paket.
 * 2. Pertanyaan evaluasi — daftar periksa yang dinilai pada setiap panggilan.
 * 3. Ringkasan topik, nada percakapan, dan skor evaluasi — selalu menyebut
 *    sumber datanya supaya pemilik tahu dari mana angka berasal.
 *
 * Tidak ada teks pelanggan mentah di layar: backend hanya mengirim label
 * kategori dan skor, sesuai privasi v1.7.
 */

const FOCUS_RING = 'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[hsl(var(--ring))] focus-visible:ring-offset-2';

const FIELD_TYPES: { value: string; label: string }[] = [
  { value: 'string', label: 'Teks singkat' },
  { value: 'number', label: 'Angka' },
  { value: 'date', label: 'Tanggal' },
  { value: 'choice', label: 'Pilihan' },
];

function clone<T>(value: T): T {
  return JSON.parse(JSON.stringify(value)) as T;
}

function slug(value: string): string {
  return value
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '_')
    .replace(/^_|_$/g, '')
    .slice(0, 40);
}

function sourceLabel(source: string | null | undefined): { label: string; hint: string } {
  switch (source) {
    case 'provider':
      return { label: 'Dari ElevenLabs', hint: 'Topik dan nada percakapan dari layanan suara.' };
    case 'local_fallback':
      return { label: 'Dari metadata VoiceNow', hint: 'Dihitung dari data yang tersimpan di VoiceNow, bukan dari transkrip.' };
    case 'kosong':
      return { label: 'Belum ada data', hint: 'Belum ada percakapan yang cukup untuk dirangkum.' };
    default:
      return { label: 'Belum ada data', hint: 'Ringkasan belum tersedia.' };
  }
}

function SentimentBar({ label, value, total }: { label: string; value: number; total: number }) {
  const pct = total > 0 ? Math.round((value / total) * 100) : 0;
  return (
    <div className="rounded-[10px] border border-[hsl(var(--border))] p-3">
      <div className="flex items-baseline justify-between gap-2">
        <span className="text-xs font-medium text-foreground">{label}</span>
        <span className="text-sm font-semibold tabular-nums text-foreground">{value}</span>
      </div>
      <div className="mt-2 h-1.5 w-full overflow-hidden rounded-full bg-[hsl(var(--secondary))]">
        <div className="h-full rounded-full bg-[hsl(var(--primary))]" style={{ width: `${pct}%` }} />
      </div>
      <p className="mt-1 text-[11px] text-muted-foreground">{pct}% dari percakapan</p>
    </div>
  );
}

export function EvaluationTopicsPanel() {
  const { t } = useT();
  const [data, setData] = useState<BlueprintResponse | null>(null);
  const [blueprint, setBlueprint] = useState<Blueprint | null>(null);
  const [fields, setFields] = useState<DataCollectionField[] | null>(null);
  const [criteria, setCriteria] = useState<EvaluationCriterion[] | null>(null);
  const [originalFields, setOriginalFields] = useState<DataCollectionField[] | null>(null);
  const [originalCriteria, setOriginalCriteria] = useState<EvaluationCriterion[] | null>(null);

  const [topics, setTopics] = useState<TopicsOverview | null>(null);
  const [evaluations, setEvaluations] = useState<EvaluationOverview | null>(null);
  const [topicsError, setTopicsError] = useState<string | null>(null);
  const [evaluationsError, setEvaluationsError] = useState<string | null>(null);

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [savedAt, setSavedAt] = useState<string | null>(null);

  const [newLabel, setNewLabel] = useState('');
  const [newType, setNewType] = useState('string');
  const [newCriterion, setNewCriterion] = useState('');
  const [newPass, setNewPass] = useState('');

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    setTopicsError(null);
    setEvaluationsError(null);
    try {
      const response = await fetchBlueprint();
      setData(response);
      const bp = response.blueprint ? clone(response.blueprint) : null;
      setBlueprint(bp);
      setFields(bp?.data_collection ? clone(bp.data_collection) : []);
      setOriginalFields(bp?.data_collection ? clone(bp.data_collection) : []);
      setCriteria(bp?.evaluation?.criteria ? clone(bp.evaluation.criteria) : []);
      setOriginalCriteria(bp?.evaluation?.criteria ? clone(bp.evaluation.criteria) : []);
    } catch (e) {
      setError(apiErrorMessage(e, t.common.httpError));
    } finally {
      setLoading(false);
    }
    try {
      setTopics(await fetchTopics(28));
    } catch (e) {
      setTopicsError(apiErrorMessage(e, t.common.httpError));
    }
    try {
      setEvaluations(await fetchEvaluations(28));
    } catch (e) {
      setEvaluationsError(apiErrorMessage(e, t.common.httpError));
    }
  }, [t.common.httpError]);

  useEffect(() => {
    void load();
  }, [load]);

  const dirty = useMemo(() => {
    if (!fields || !criteria || !originalFields || !originalCriteria) return false;
    return (
      JSON.stringify(fields) !== JSON.stringify(originalFields) ||
      JSON.stringify(criteria) !== JSON.stringify(originalCriteria)
    );
  }, [fields, criteria, originalFields, originalCriteria]);

  useEffect(() => {
    if (!dirty) return;
    const handler = (event: BeforeUnloadEvent) => {
      event.preventDefault();
      event.returnValue = '';
    };
    window.addEventListener('beforeunload', handler);
    return () => window.removeEventListener('beforeunload', handler);
  }, [dirty]);

  const features = data?.features;
  const planCode = data?.plan_code ?? 'starter';
  const fieldLimit = features?.data_collection_fields ?? 3;
  const evaluationAllowed = features?.evaluation !== false;
  const topicsAllowed = features?.topics !== false;

  function addPresetField(key: string) {
    if (!fields) return;
    const preset = DATA_FIELD_PRESETS.find((item) => item.key === key);
    if (!preset) return;
    if (fields.some((field) => field.key === preset.key)) {
      toast.message('Data ini sudah ada di daftar.');
      return;
    }
    if (fields.length >= fieldLimit) {
      toast.error(`Paket ${planLabel(planCode)} mendukung ${fieldLimit} data.`);
      return;
    }
    setFields([...fields, { key: preset.key, type: preset.type, description: preset.description, required: false }]);
  }

  function addCustomField() {
    if (!fields) return;
    const label = newLabel.trim();
    if (!label) {
      toast.error('Beri nama data lebih dulu.');
      return;
    }
    if (fields.length >= fieldLimit) {
      toast.error(`Paket ${planLabel(planCode)} mendukung ${fieldLimit} data.`);
      return;
    }
    const base = slug(label) || `data_${fields.length + 1}`;
    let key = base;
    let index = 2;
    while (fields.some((field) => field.key === key)) key = `${base}_${index++}`;
    setFields([...fields, { key, type: newType, description: '', required: false }]);
    setNewLabel('');
    setNewType('string');
  }

  function addCustomCriterion() {
    if (!criteria) return;
    const name = newCriterion.trim();
    if (!name) {
      toast.error('Tulis pertanyaan evaluasi lebih dulu.');
      return;
    }
    if (criteria.length >= EVALUATION_MAX_CRITERIA) {
      toast.error(`Maksimal ${EVALUATION_MAX_CRITERIA} pertanyaan evaluasi.`);
      return;
    }
    const base = slug(name) || `kriteria_${criteria.length + 1}`;
    let id = base;
    let index = 2;
    while (criteria.some((item) => item.criterion_id === id)) id = `${base}_${index++}`;
    setCriteria([...criteria, { criterion_id: id, name, description: '', pass_condition: newPass.trim() }]);
    setNewCriterion('');
    setNewPass('');
  }

  async function save() {
    if (!blueprint || !fields || !criteria || saving) return;
    if (fields.length > fieldLimit) {
      toast.error(`Kurangi data menjadi ${fieldLimit} agar sesuai paket.`);
      return;
    }
    if (criteria.length > EVALUATION_MAX_CRITERIA) {
      toast.error(`Kurangi pertanyaan evaluasi menjadi ${EVALUATION_MAX_CRITERIA}.`);
      return;
    }
    if (criteria.length > 0 && !evaluationAllowed) {
      toast.error('Evaluasi tersedia di paket Pro dan Bisnis.');
      return;
    }
    setSaving(true);
    try {
      const next: Blueprint = {
        ...blueprint,
        data_collection: fields,
        evaluation: { criteria },
      };
      const result = await saveBlueprint(next);
      const savedBp = clone(result.blueprint ?? next);
      setBlueprint(savedBp);
      setData((current) => (current ? { ...current, blueprint: savedBp } : current));
      const savedFields = savedBp.data_collection ?? fields;
      const savedCriteria = savedBp.evaluation?.criteria ?? criteria;
      setFields(clone(savedFields));
      setOriginalFields(clone(savedFields));
      setCriteria(clone(savedCriteria));
      setOriginalCriteria(clone(savedCriteria));
      setSavedAt(result.saved_at ?? new Date().toISOString());
      toast.success('Evaluasi dan data tersimpan.');
      if (result.warnings?.length) toast.message(result.warnings[0]);
    } catch (e) {
      toast.error(apiErrorMessage(e, t.common.httpError));
    } finally {
      setSaving(false);
    }
  }

  if (loading) {
    return (
      <div className="flex flex-col gap-3" aria-busy="true">
        <Skeleton className="h-8 w-64" />
        <Skeleton className="h-40 w-full" />
        <Skeleton className="h-40 w-full" />
      </div>
    );
  }
  if (error) return <ErrorState message={error} onRetry={() => void load()} />;
  if (!blueprint || !fields || !criteria) {
    return (
      <Card className="border-dashed">
        <CardContent className="flex flex-col items-start gap-2 p-4">
          <p className="text-sm font-semibold text-foreground">Pengaturan agen belum ada</p>
          <p className="max-w-prose text-sm leading-relaxed text-muted-foreground">
            Pilih template lebih dulu agar data yang dicatat dan pertanyaan evaluasi bisa disimpan.
          </p>
          <Button asChild variant="outline" size="sm"><Link href="/agents/galeri">Buka galeri template</Link></Button>
        </CardContent>
      </Card>
    );
  }

  const suggestedFields = DATA_FIELD_PRESETS.filter((preset) => !fields.some((field) => field.key === preset.key));
  const selectedPresetIds = new Set(criteria.map((item) => item.criterion_id));
  const topicsSource = sourceLabel(topics?.source);
  const sentiment = topics?.sentiment ?? { positif: 0, netral: 0, negatif: 0 };
  const sentimentTotal = sentiment.positif + sentiment.netral + sentiment.negatif;

  return (
    <div className="flex flex-col gap-4" data-testid="evaluation-topics">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <h2 className="text-lg font-semibold text-foreground">Evaluasi &amp; topik</h2>
          <p className="mt-0.5 max-w-prose text-sm leading-relaxed text-muted-foreground">
            Tentukan data yang dicatat agen dan pertanyaan yang dipakai menilai kualitas setiap panggilan.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <span className="vn-chip">{savedAt ? 'Tersimpan' : dirty ? 'Belum tersimpan' : 'Sesuai tersimpan'}</span>
          <Button variant="ghost" size="sm" onClick={() => void load()}>
            <RefreshCw className="mr-1.5 size-3.5" aria-hidden /> Muat ulang
          </Button>
        </div>
      </div>

      <Card>
        <CardContent className="flex flex-col gap-3 p-4">
          <div className="flex flex-wrap items-start justify-between gap-2">
            <div className="min-w-0">
              <h3 className="text-sm font-semibold text-foreground">Data yang dicatat</h3>
              <p className="mt-0.5 max-w-prose text-xs leading-relaxed text-muted-foreground">
                Data ini disimpan sebagai ringkasan permintaan, bukan transkrip percakapan.
              </p>
            </div>
            <span className="vn-chip">{fields.length} dari {fieldLimit}</span>
          </div>

          <div className="flex flex-wrap gap-1.5" role="group" aria-label="Preset data">
            {suggestedFields.map((preset) => (
              <button
                key={preset.key}
                type="button"
                onClick={() => addPresetField(preset.key)}
                disabled={fields.length >= fieldLimit}
                className="vn-chip disabled:opacity-60"
                title={preset.description}
              >
                <Plus className="mr-1 size-3" aria-hidden /> {preset.label}
              </button>
            ))}
            {suggestedFields.length === 0 ? (
              <p className="text-[11px] text-muted-foreground">Semua preset sudah dipakai.</p>
            ) : null}
          </div>

          {fields.length === 0 ? (
            <p className="text-xs text-muted-foreground">Belum ada data yang dicatat. Tambahkan dari preset di atas.</p>
          ) : (
            <ul className="flex flex-col divide-y divide-[hsl(var(--border))] rounded-[10px] border border-[hsl(var(--border))]">
              {fields.map((field, index) => {
                const preset = DATA_FIELD_PRESETS.find((item) => item.key === field.key);
                return (
                  <li key={field.key} className="flex flex-wrap items-center justify-between gap-2 px-3 py-2">
                    <div className="min-w-0">
                      <p className="text-sm font-medium text-foreground">{preset?.label ?? field.key}</p>
                      <p className="text-[11px] text-muted-foreground">
                        {FIELD_TYPES.find((type) => type.value === field.type)?.label ?? 'Teks singkat'}
                        {field.description ? `, ${field.description}` : ''}
                      </p>
                    </div>
                    <label className="flex items-center gap-2 text-[11px] text-muted-foreground">
                      Wajib
                      <input
                        type="checkbox"
                        className="size-4 accent-[hsl(var(--primary))]"
                        checked={field.required === true}
                        onChange={(event) => setFields(fields.map((item, position) => position === index ? { ...item, required: event.target.checked } : item))}
                        aria-label={`Wajib untuk ${preset?.label ?? field.key}`}
                      />
                    </label>
                    <Button
                      variant="ghost"
                      size="icon"
                      aria-label={`Hapus data ${preset?.label ?? field.key}`}
                      onClick={() => setFields(fields.filter((_, position) => position !== index))}
                    >
                      <Trash2 className="size-4" aria-hidden />
                    </Button>
                  </li>
                );
              })}
            </ul>
          )}

          <div className="grid gap-2 border-t border-[hsl(var(--border))] pt-3 sm:grid-cols-[minmax(0,1fr)_160px_auto]">
            <div className="space-y-1">
              <Label htmlFor="field-label">Data lain</Label>
              <Input
                id="field-label"
                value={newLabel}
                placeholder="Contoh: Nomor pesanan"
                onChange={(event) => setNewLabel(event.target.value)}
              />
            </div>
            <div className="space-y-1">
              <Label htmlFor="field-type">Jenis jawaban</Label>
              <select id="field-type" className="vn-select w-full" value={newType} onChange={(event) => setNewType(event.target.value)}>
                {FIELD_TYPES.map((type) => <option key={type.value} value={type.value}>{type.label}</option>)}
              </select>
            </div>
            <div className="flex items-end">
              <Button variant="outline" onClick={addCustomField} disabled={fields.length >= fieldLimit}>
                <Plus className="mr-1.5 size-4" aria-hidden /> Tambah
              </Button>
            </div>
          </div>
          {fields.length >= fieldLimit ? (
            <p className="text-[11px] text-muted-foreground">
              Batas paket {planLabel(planCode)} tercapai ({fieldLimit} data).{' '}
              <Link className="underline" href="/billing">Lihat paket</Link>
            </p>
          ) : null}
        </CardContent>
      </Card>

      <Card>
        <CardContent className="flex flex-col gap-3 p-4">
          <div className="flex flex-wrap items-start justify-between gap-2">
            <div className="min-w-0">
              <h3 className="text-sm font-semibold text-foreground">Pertanyaan evaluasi</h3>
              <p className="mt-0.5 max-w-prose text-xs leading-relaxed text-muted-foreground">
                Setiap panggilan dinilai dengan daftar periksa ini. Skornya muncul di tabel bawah.
              </p>
            </div>
            <span className="vn-chip">{criteria.length} dari {EVALUATION_MAX_CRITERIA}</span>
          </div>

          {!evaluationAllowed ? (
            <div className="flex flex-col items-start gap-2 rounded-[10px] border border-dashed border-[hsl(var(--border))] p-3">
              <p className="inline-flex items-center gap-2 text-sm font-medium text-foreground">
                <Lock className="size-4" aria-hidden /> Evaluasi tersedia di paket Pro dan Bisnis
              </p>
              <p className="text-xs leading-relaxed text-muted-foreground">
                Paket {planLabel(planCode)} belum menghitung skor kualitas. Data yang dicatat tetap bisa dipakai.
              </p>
              <Button variant="outline" size="sm" asChild><Link className="rounded-sm underline underline-offset-2 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[hsl(var(--ring))]" href="/billing">Lihat paket</Link></Button>
            </div>
          ) : (
            <>
              <div className="flex flex-wrap gap-1.5" role="group" aria-label="Preset pertanyaan evaluasi">
                {EVALUATION_CRITERIA_PRESETS.map((preset) => {
                  const active = selectedPresetIds.has(preset.criterion_id);
                  return (
                    <button
                      key={preset.criterion_id}
                      type="button"
                      aria-pressed={active}
                      onClick={() => {
                        if (active) {
                          setCriteria(criteria.filter((item) => item.criterion_id !== preset.criterion_id));
                        } else if (criteria.length >= EVALUATION_MAX_CRITERIA) {
                          toast.error(`Maksimal ${EVALUATION_MAX_CRITERIA} pertanyaan evaluasi.`);
                        } else {
                          setCriteria([...criteria, { ...preset }]);
                        }
                      }}
                      className={cn('vn-chip', active && 'border-[hsl(var(--primary))] text-foreground', FOCUS_RING)}
                    >
                      {active ? <Check className="mr-1 size-3" aria-hidden /> : null}
                      {preset.name}
                    </button>
                  );
                })}
              </div>

              {criteria.length > 0 ? (
                <ul className="flex flex-col divide-y divide-[hsl(var(--border))] rounded-[10px] border border-[hsl(var(--border))]">
                  {criteria.map((criterion, index) => (
                    <li key={criterion.criterion_id} className="flex flex-wrap items-start justify-between gap-2 px-3 py-2">
                      <div className="min-w-0">
                        <p className="text-sm font-medium text-foreground">{criterion.name}</p>
                        <p className="text-[11px] leading-relaxed text-muted-foreground">
                          {criterion.pass_condition ? `Lulus bila: ${criterion.pass_condition}` : 'Belum ada syarat lulus khusus.'}
                        </p>
                      </div>
                      <Button
                        variant="ghost"
                        size="icon"
                        aria-label={`Hapus pertanyaan ${criterion.name}`}
                        onClick={() => setCriteria(criteria.filter((_, position) => position !== index))}
                      >
                        <Trash2 className="size-4" aria-hidden />
                      </Button>
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="text-xs text-muted-foreground">Belum ada pertanyaan evaluasi.</p>
              )}

              <div className="grid gap-2 border-t border-[hsl(var(--border))] pt-3 sm:grid-cols-[minmax(0,1fr)_minmax(0,1fr)_auto]">
                <div className="space-y-1">
                  <Label htmlFor="criterion-name">Pertanyaan baru</Label>
                  <Input
                    id="criterion-name"
                    value={newCriterion}
                    placeholder="Contoh: Menawarkan bantuan lanjutan?"
                    onChange={(event) => setNewCriterion(event.target.value)}
                  />
                </div>
                <div className="space-y-1">
                  <Label htmlFor="criterion-pass">Syarat lulus</Label>
                  <Input
                    id="criterion-pass"
                    value={newPass}
                    placeholder="Contoh: Menawarkan langkah berikutnya"
                    onChange={(event) => setNewPass(event.target.value)}
                  />
                </div>
                <div className="flex items-end">
                  <Button variant="outline" onClick={addCustomCriterion} disabled={criteria.length >= EVALUATION_MAX_CRITERIA}>
                    <Plus className="mr-1.5 size-4" aria-hidden /> Tambah
                  </Button>
                </div>
              </div>
            </>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardContent className="flex flex-col gap-3 p-4">
          <div className="flex flex-wrap items-start justify-between gap-2">
            <div className="min-w-0">
              <h3 className="text-sm font-semibold text-foreground">Topik yang sering ditanyakan</h3>
              <p className="mt-0.5 max-w-prose text-xs leading-relaxed text-muted-foreground">
                Ringkasan 28 hari terakhir. Hanya label kategori yang disimpan, bukan isi percakapan.
              </p>
            </div>
            <div className="text-right">
              <span className="vn-chip">{topicsSource.label}</span>
              <p className="mt-1 max-w-[260px] text-[11px] leading-relaxed text-muted-foreground">{topicsSource.hint}</p>
            </div>
          </div>

          {!topicsAllowed ? (
            <div className="flex flex-col items-start gap-2 rounded-[10px] border border-dashed border-[hsl(var(--border))] p-3">
              <p className="inline-flex items-center gap-2 text-sm font-medium text-foreground">
                <Lock className="size-4" aria-hidden /> Ringkasan topik tersedia di paket Pro dan Bisnis
              </p>
              <p className="text-xs leading-relaxed text-muted-foreground">
                Paket {planLabel(planCode)} belum merangkum topik dan nada percakapan.
              </p>
              <Button variant="outline" size="sm" asChild><Link className="rounded-sm underline underline-offset-2 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[hsl(var(--ring))]" href="/billing">Lihat paket</Link></Button>
            </div>
          ) : topicsError ? (
            <ErrorState message={topicsError} onRetry={() => void load()} />
          ) : !topics || topics.topics.length === 0 ? (
            <p className="text-xs text-muted-foreground">{topics?.note || 'Belum ada topik yang bisa dirangkum.'}</p>
          ) : (
            <>
              <div className="grid gap-2 sm:grid-cols-3">
                <SentimentBar label="Positif" value={sentiment.positif} total={sentimentTotal} />
                <SentimentBar label="Netral" value={sentiment.netral} total={sentimentTotal} />
                <SentimentBar label="Negatif" value={sentiment.negatif} total={sentimentTotal} />
              </div>
              <ul className="flex flex-col divide-y divide-[hsl(var(--border))] rounded-[10px] border border-[hsl(var(--border))]">
                {topics.topics.map((topic) => (
                  <li key={topic.topic} className="flex items-center justify-between gap-2 px-3 py-2">
                    <span className="min-w-0 truncate text-sm text-foreground">{topic.topic}</span>
                    <span className="flex shrink-0 items-center gap-2 text-[11px] text-muted-foreground">
                      <span className="vn-chip">{topic.sentiment}</span>
                      <span className="tabular-nums">{topic.count} percakapan</span>
                    </span>
                  </li>
                ))}
              </ul>
              {topics.note ? <p className="text-[11px] leading-relaxed text-muted-foreground">{topics.note}</p> : null}
              <p className="text-[11px] leading-relaxed text-muted-foreground">
                {topics.conversations} percakapan diperiksa. Karena privasi v1.7 menghapus transkrip di layanan suara, ringkasan
                dapat berasal dari metadata VoiceNow. Sumbernya selalu disebut di atas.
              </p>
            </>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardContent className="flex flex-col gap-3 p-4">
          <div className="flex flex-wrap items-start justify-between gap-2">
            <div className="min-w-0">
              <h3 className="text-sm font-semibold text-foreground">Skor evaluasi</h3>
              <p className="mt-0.5 max-w-prose text-xs leading-relaxed text-muted-foreground">
                Hasil penilaian 28 hari terakhir untuk pertanyaan yang aktif.
              </p>
            </div>
            <span className="vn-chip">{evaluations?.conversations_checked ?? 0} percakapan</span>
          </div>

          {!evaluationAllowed ? (
            <p className="text-xs text-muted-foreground">Evaluasi belum termasuk paket Anda.</p>
          ) : evaluationsError ? (
            <ErrorState message={evaluationsError} onRetry={() => void load()} />
          ) : !evaluations || evaluations.criteria.length === 0 ? (
            <EmptyState
              icon={Check}
              title="Belum ada hasil evaluasi"
              description={evaluations?.note || 'Skor muncul setelah ada panggilan yang dinilai.'}
              className="border-0"
            />
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full min-w-[520px] border-collapse text-sm">
                <caption className="sr-only">Skor evaluasi per pertanyaan, 28 hari terakhir</caption>
                <thead>
                  <tr className="border-b border-[hsl(var(--border))] text-left text-xs text-muted-foreground">
                    <th scope="col" className="py-2 pr-3 font-medium">Pertanyaan</th>
                    <th scope="col" className="py-2 pr-3 font-medium">Lulus</th>
                    <th scope="col" className="py-2 pr-3 font-medium">Perlu diperbaiki</th>
                    <th scope="col" className="py-2 font-medium">Rata-rata</th>
                  </tr>
                </thead>
                <tbody>
                  {evaluations.criteria.map((row) => (
                    <tr key={row.criterion_id} className="border-b border-[hsl(var(--border))] last:border-0">
                      <th scope="row" className="py-2 pr-3 text-left font-normal text-foreground">{row.name}</th>
                      <td className="py-2 pr-3 tabular-nums">{row.pass}</td>
                      <td className="py-2 pr-3 tabular-nums">{row.fail}</td>
                      <td className="py-2 tabular-nums">{row.average_score == null ? 'Belum dinilai' : row.average_score.toFixed(1)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>
      </Card>

      <div className="sticky bottom-0 flex flex-wrap items-center justify-between gap-2 rounded-[10px] border border-[hsl(var(--border))] bg-card px-3 py-2.5">
        <div className="min-w-0">
          <p className="text-xs text-muted-foreground">
            {dirty ? 'Ada perubahan yang belum disimpan.' : savedAt ? 'Tersimpan di pengaturan agen.' : 'Belum ada perubahan.'}
          </p>
          <p className="text-[11px] text-muted-foreground">
            Terbitkan dari halaman <Link className="underline" href="/agents/alur">Alur &amp; SOP</Link> setelah meninjau.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button
            variant="outline"
            size="sm"
            onClick={() => {
              setFields(originalFields ? clone(originalFields) : []);
              setCriteria(originalCriteria ? clone(originalCriteria) : []);
              setSavedAt(null);
            }}
            disabled={!dirty || saving}
          >
            Buang perubahan
          </Button>
          <Button size="sm" onClick={() => void save()} disabled={!dirty || saving} loading={saving}>
            {saving ? null : <Loader2 className="mr-1.5 size-3.5 animate-spin motion-reduce:animate-none" aria-hidden />} Simpan evaluasi
          </Button>
        </div>
      </div>
    </div>
  );
}
