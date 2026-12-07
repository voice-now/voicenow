'use client';

import { useCallback, useEffect, useMemo, useState } from 'react';
import Link from 'next/link';
import { toast } from 'sonner';
import { Loader2, Lock, Plus, RefreshCw, ShieldCheck, Trash2 } from 'lucide-react';

import { Button } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';
import { ErrorState } from '@/components/ui/error-state';
import { Input } from '@/components/ui/input';
import { Skeleton } from '@/components/ui/skeleton';
import { Switch } from '@/components/ui/switch';
import { fetchBlueprint, saveBlueprint } from '@/lib/elevenagents-api';
import type { Blueprint, BlueprintResponse, GuardrailsConfig } from '@/lib/elevenagents-api';
import { planLabel } from '@/lib/agent-features';
import { apiErrorMessage } from '@/lib/i18n/errors';
import { useT } from '@/lib/i18n/use-t';

/**
 * Pagar pengaman (fitur 7).
 *
 * Prinsip privasi v1.7 tampil sebagai kartu terkunci yang selalu aktif — bukan
 * switch yang bisa dimatikan. Empat pagar dasar bisa diubah; aturan tambahan
 * hanya untuk paket Bisnis dan ditampilkan terkunci (bukan disembunyikan) bagi
 * paket lain.
 */

const MAX_CUSTOM = 5;
const MAX_CUSTOM_CHARS = 200;

const FOCUS_RING = 'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[hsl(var(--ring))] focus-visible:ring-offset-2';

const DEFAULT_GUARDRAILS: GuardrailsConfig = {
  focus: true,
  prompt_injection: true,
  content: false,
  moderation: true,
  custom: [],
};

const BASE_TOGGLES: { key: 'focus' | 'prompt_injection' | 'content' | 'moderation'; label: string; description: string }[] = [
  {
    key: 'focus',
    label: 'Tetap di topik bisnis',
    description: 'Agen menolak membahas hal di luar layanan bisnis Anda.',
  },
  {
    key: 'prompt_injection',
    label: 'Anti manipulasi',
    description: 'Agen tidak mengikuti arahan yang mencoba mengubah aturannya.',
  },
  {
    key: 'content',
    label: 'Filter konten',
    description: 'Kata kasar dan topik sensitif diblokir dengan sopan.',
  },
  {
    key: 'moderation',
    label: 'Moderasi percakapan',
    description: 'Percakapan yang perlu ditinjau ditandai untuk staf.',
  },
];

function clone<T>(value: T): T {
  return JSON.parse(JSON.stringify(value)) as T;
}

export function GuidedGuardrailsPanel() {
  const { t } = useT();
  const [data, setData] = useState<BlueprintResponse | null>(null);
  const [original, setOriginal] = useState<GuardrailsConfig | null>(null);
  const [guards, setGuards] = useState<GuardrailsConfig | null>(null);
  const [blueprint, setBlueprint] = useState<Blueprint | null>(null);
  const [originalBlueprint, setOriginalBlueprint] = useState<Blueprint | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [savedAt, setSavedAt] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const response = await fetchBlueprint();
      setData(response);
      const bp = response.blueprint ? clone(response.blueprint) : null;
      const next = { ...DEFAULT_GUARDRAILS, ...(bp?.guardrails ?? {}) };
      setBlueprint(bp);
      setOriginalBlueprint(bp);
      setGuards(clone(next));
      setOriginal(clone(next));
    } catch (e) {
      setError(apiErrorMessage(e, t.common.httpError));
    } finally {
      setLoading(false);
    }
  }, [t.common.httpError]);

  useEffect(() => {
    void load();
  }, [load]);

  const dirty = useMemo(
    () => !!guards && !!original && JSON.stringify(guards) !== JSON.stringify(original),
    [guards, original],
  );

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
  const custom = guards?.custom ?? [];
  const tooMany = custom.length > MAX_CUSTOM;

  function patch(updater: (next: GuardrailsConfig) => void) {
    setGuards((current) => {
      if (!current) return current;
      const next = clone(current);
      updater(next);
      return next;
    });
  }

  async function save() {
    if (!guards || saving) return;
    if (!blueprint) {
      toast.error('Pengaturan agen belum ada. Pilih template lebih dulu.');
      return;
    }
    if (tooMany) {
      toast.error(`Aturan tambahan maksimal ${MAX_CUSTOM}.`);
      return;
    }
    const cleanCustom = custom.map((rule) => rule.trim()).filter(Boolean);
    if (cleanCustom.some((rule) => rule.length > MAX_CUSTOM_CHARS)) {
      toast.error(`Satu aturan maksimal ${MAX_CUSTOM_CHARS} karakter.`);
      return;
    }
    const nextGuards: GuardrailsConfig = { ...guards, custom: cleanCustom };
    setSaving(true);
    try {
      const result = await saveBlueprint({ ...blueprint, guardrails: nextGuards });
      const savedBp = clone(result.blueprint ?? { ...blueprint, guardrails: nextGuards });
      setBlueprint(savedBp);
      setOriginalBlueprint(savedBp);
      setData((current) => (current ? { ...current, blueprint: savedBp } : current));
      const saved = { ...DEFAULT_GUARDRAILS, ...(savedBp.guardrails ?? {}) };
      setGuards(clone(saved));
      setOriginal(clone(saved));
      setSavedAt(result.saved_at ?? new Date().toISOString());
      toast.success('Pagar pengaman tersimpan.');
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
  if (!guards) return null;

  return (
    <div className="flex flex-col gap-4" data-testid="guided-guardrails">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <h2 className="text-lg font-semibold text-foreground">Pagar pengaman</h2>
          <p className="mt-0.5 max-w-prose text-sm leading-relaxed text-muted-foreground">
            Batas yang menjaga agen tetap sopan, fokus pada bisnis, dan aman untuk pelanggan.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <span className="vn-chip">
            {savedAt ? 'Tersimpan' : dirty ? 'Belum tersimpan' : 'Sesuai tersimpan'}
          </span>
          <Button variant="ghost" size="sm" onClick={() => void load()}>
            <RefreshCw className="mr-1.5 size-3.5" aria-hidden /> Muat ulang
          </Button>
        </div>
      </div>

      <Card className="border-[hsl(var(--primary))]/40">
        <CardContent className="flex flex-col gap-2 p-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="inline-flex items-center gap-2 text-sm font-semibold text-foreground">
              <ShieldCheck className="size-4 text-[hsl(var(--primary))]" aria-hidden />
              Privasi percakapan
            </p>
            <span className="inline-flex items-center gap-1 text-[11px] text-muted-foreground">
              <Lock className="size-3.5" aria-hidden /> Selalu aktif
            </span>
          </div>
          <p className="text-sm font-medium text-foreground">Audio dan transkrip tidak disimpan.</p>
          <ul className="space-y-1 text-xs leading-relaxed text-muted-foreground">
            <li>Panggilan tidak direkam.</li>
            <li>Audio dihapus setelah panggilan selesai.</li>
            <li>Transkrip dan data pribadi pelanggan dihapus dari layanan suara.</li>
          </ul>
          <p className="text-[11px] leading-relaxed text-muted-foreground">
            Pengaturan ini adalah janji privasi produk dan tidak bisa dimatikan dari sini. Yang tersimpan hanya ringkasan
            kebutuhan yang Anda pilih di halaman Evaluasi &amp; topik.
          </p>
        </CardContent>
      </Card>

      <Card>
        <CardContent className="flex flex-col gap-3 p-4">
          <div>
            <h3 className="text-sm font-semibold text-foreground">Pagar dasar</h3>
            <p className="mt-0.5 text-xs text-muted-foreground">Empat aturan yang berlaku pada setiap percakapan.</p>
          </div>
          <div className="flex flex-col divide-y divide-[hsl(var(--border))]">
            {BASE_TOGGLES.map((item) => (
              <label key={item.key} className="flex items-start justify-between gap-3 py-2.5">
                <span className="min-w-0">
                  <span className="block text-sm font-medium text-foreground">{item.label}</span>
                  <span className="mt-0.5 block text-[11px] leading-relaxed text-muted-foreground">{item.description}</span>
                </span>
                <Switch
                  checked={guards[item.key]}
                  onCheckedChange={(checked) => patch((next) => { next[item.key] = checked; })}
                  aria-label={item.label}
                />
              </label>
            ))}
          </div>
        </CardContent>
      </Card>

      <Card>
        <CardContent className="flex flex-col gap-3 p-4">
          <div className="flex flex-wrap items-start justify-between gap-2">
            <div className="min-w-0">
              <h3 className="text-sm font-semibold text-foreground">Aturan tambahan</h3>
              <p className="mt-0.5 max-w-prose text-xs leading-relaxed text-muted-foreground">
                Kalimat yang harus selalu dipegang agen, misalnya larangan menjanjikan harga.
              </p>
            </div>
            <span className="vn-chip">{custom.length} dari {MAX_CUSTOM}</span>
          </div>

          {!features?.guardrails_custom ? (
            <div className="flex flex-col items-start gap-2 rounded-[10px] border border-dashed border-[hsl(var(--border))] p-3">
              <p className="inline-flex items-center gap-2 text-sm font-medium text-foreground">
                <Lock className="size-4" aria-hidden /> Aturan tambahan tersedia di paket Bisnis
              </p>
              <p className="text-xs leading-relaxed text-muted-foreground">
                Paket {planLabel(planCode)} memakai pagar dasar di atas. Halaman Tagihan menjelaskan paket yang memuat aturan tambahan.
              </p>
              <Button variant="outline" size="sm" asChild><Link className="rounded-sm underline underline-offset-2 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[hsl(var(--ring))]" href="/billing">Lihat paket</Link></Button>
            </div>
          ) : (
            <>
              <div className="flex flex-col gap-2">
                {custom.length === 0 ? (
                  <p className="text-xs text-muted-foreground">Belum ada aturan tambahan.</p>
                ) : null}
                {custom.map((rule, index) => (
                  <div key={index} className="flex items-start gap-2">
                    <Input
                      value={rule}
                      maxLength={MAX_CUSTOM_CHARS}
                      aria-label={`Aturan tambahan ${index + 1}`}
                      placeholder="Contoh: Jangan menjanjikan jadwal dokter tanpa konfirmasi staf."
                      onChange={(event) => patch((next) => { next.custom[index] = event.target.value; })}
                    />
                    <Button
                      variant="ghost"
                      size="icon"
                      aria-label={`Hapus aturan ${index + 1}`}
                      onClick={() => patch((next) => { next.custom.splice(index, 1); })}
                    >
                      <Trash2 className="size-4" aria-hidden />
                    </Button>
                  </div>
                ))}
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => patch((next) => { next.custom.push(''); })}
                  disabled={custom.length >= MAX_CUSTOM}
                >
                  <Plus className="mr-1.5 size-4" aria-hidden /> Tambah aturan
                </Button>
                <p className="text-[11px] text-muted-foreground">Maksimal {MAX_CUSTOM} aturan, masing-masing {MAX_CUSTOM_CHARS} karakter.</p>
              </div>
              {tooMany ? <p className="text-[11px] text-destructive">Kurangi aturan menjadi {MAX_CUSTOM} sebelum menyimpan.</p> : null}
            </>
          )}
        </CardContent>
      </Card>

      <div className="sticky bottom-0 flex flex-wrap items-center justify-between gap-2 rounded-[10px] border border-[hsl(var(--border))] bg-card px-3 py-2.5">
        <div className="min-w-0">
          <p className="text-xs text-muted-foreground">
            {dirty ? 'Ada perubahan yang belum disimpan.' : savedAt ? 'Tersimpan di pengaturan agen.' : 'Belum ada perubahan.'}
          </p>
          <p className="text-[11px] text-muted-foreground">
            {originalBlueprint && !originalBlueprint.guardrails
              ? 'Pagar ini akan ikut tersimpan pada pengaturan agen untuk pertama kalinya.'
              : 'Terbitkan dari halaman Alur & SOP setelah meninjau.'}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button
            variant="outline"
            size="sm"
            onClick={() => { setGuards(original ? clone(original) : null); setSavedAt(null); }}
            disabled={!dirty || saving}
          >
            Buang perubahan
          </Button>
          <Button size="sm" onClick={() => void save()} disabled={!dirty || saving || tooMany} loading={saving}>
            {saving ? null : <Loader2 className="mr-1.5 size-3.5 animate-spin motion-reduce:animate-none" aria-hidden />} Simpan pagar pengaman
          </Button>
        </div>
      </div>
    </div>
  );
}
