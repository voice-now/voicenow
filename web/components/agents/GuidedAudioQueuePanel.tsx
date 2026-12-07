'use client';

import { useCallback, useEffect, useMemo, useState } from 'react';
import Link from 'next/link';
import { toast } from 'sonner';
import { AlertTriangle, Check, Clock3, Loader2, Lock, Music2, RefreshCw, Volume2 } from 'lucide-react';

import { Button } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';
import { ErrorState } from '@/components/ui/error-state';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Progress } from '@/components/ui/progress';
import { Skeleton } from '@/components/ui/skeleton';
import { Switch } from '@/components/ui/switch';
import { fetchBlueprint, fetchLlmPresets, saveBlueprint } from '@/lib/elevenagents-api';
import type { Blueprint, BlueprintResponse, LlmPreset } from '@/lib/elevenagents-api';
import {
  LLM_PRESET_COPY,
  planLabel,
  QUEUE_HOLD_AUDIO_COPY,
  TTS_STYLE_PRESETS,
  TURN_STYLE_COPY,
} from '@/lib/agent-features';
import { apiErrorMessage } from '@/lib/i18n/errors';
import { useT } from '@/lib/i18n/use-t';
import { usePersonas } from '@/lib/queries';
import { cn } from '@/lib/utils';

/**
 * Suara & Antrean (fitur 2): suara kurasi, tiga preset gaya bicara, penyesuaian
 * halus dalam bahasa manusia, profil otak agen, dan antrean panggilan.
 *
 * Seluruh nilai disimpan ke blueprint agen (`PUT /api/agents/me/blueprint`) —
 * satu sumber kebenaran dengan panel lain. Tidak ada istilah teknis, nama model,
 * atau angka mentah di layar; slider selalu punya label, satuan, dan penjelasan.
 */

const VOICE_LIMIT = 12;

const FOCUS_RING = 'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[hsl(var(--ring))] focus-visible:ring-offset-2';

function clone<T>(value: T): T {
  return JSON.parse(JSON.stringify(value)) as T;
}

function waitLabel(seconds: number): string {
  if (seconds < 60) return `${seconds} detik`;
  const minutes = Math.round(seconds / 60);
  return `${minutes} menit`;
}

function speedLabel(value: number): string {
  if (value < 0.9) return 'Lebih lambat dari biasanya';
  if (value > 1.05) return 'Lebih cepat dari biasanya';
  return 'Normal';
}

function stabilityLabel(value: number): string {
  if (value < 0.35) return 'Lebih ekspresif';
  if (value > 0.7) return 'Lebih stabil dan datar';
  return 'Seimbang';
}

function SectionCard({
  title,
  description,
  children,
  aside,
}: {
  title: string;
  description?: string;
  children: React.ReactNode;
  aside?: React.ReactNode;
}) {
  return (
    <Card>
      <CardContent className="flex flex-col gap-3 p-4">
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div className="min-w-0">
            <h3 className="text-sm font-semibold text-foreground">{title}</h3>
            {description ? <p className="mt-0.5 max-w-prose text-xs leading-relaxed text-muted-foreground">{description}</p> : null}
          </div>
          {aside}
        </div>
        {children}
      </CardContent>
    </Card>
  );
}

function RangeRow({
  id,
  label,
  hint,
  value,
  min,
  max,
  step,
  valueText,
  onChange,
}: {
  id: string;
  label: string;
  hint: string;
  value: number;
  min: number;
  max: number;
  step: number;
  valueText: string;
  onChange: (next: number) => void;
}) {
  return (
    <div className="space-y-1.5">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <Label htmlFor={id}>{label}</Label>
        <span className="text-xs tabular-nums text-muted-foreground">{valueText}</span>
      </div>
      <input
        id={id}
        type="range"
        min={min}
        max={max}
        step={step}
        value={value}
        onChange={(event) => onChange(Number(event.target.value))}
        className="h-9 w-full cursor-pointer accent-[hsl(var(--primary))]"
      />
      <p className="text-[11px] leading-relaxed text-muted-foreground">{hint}</p>
    </div>
  );
}

export function GuidedAudioQueuePanel() {
  const { t } = useT();
  const personasQ = usePersonas();

  const [data, setData] = useState<BlueprintResponse | null>(null);
  const [original, setOriginal] = useState<Blueprint | null>(null);
  const [bp, setBp] = useState<Blueprint | null>(null);
  const [presets, setPresets] = useState<LlmPreset[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [savedAt, setSavedAt] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [blueprintData, presetData] = await Promise.all([
        fetchBlueprint(),
        fetchLlmPresets().catch(() => null),
      ]);
      setData(blueprintData);
      setPresets(presetData?.presets ?? []);
      const next = blueprintData.blueprint ? clone(blueprintData.blueprint) : null;
      setBp(next);
      setOriginal(next ? clone(next) : null);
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
    () => !!bp && !!original && JSON.stringify(bp) !== JSON.stringify(original),
    [bp, original],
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

  const personas = (personasQ.data?.personas ?? [])
    .filter((persona) => persona.is_active && persona.scope !== 'demo')
    .slice(0, VOICE_LIMIT);
  const features = data?.features;
  const planCode = data?.plan_code ?? 'starter';
  const published = data?.published ?? null;

  const audio = bp?.audio;
  const turn = bp?.turn ?? { style: 'normal', turn_timeout_s: 7, noisy_environment_detection: false, soft_timeout_enabled: true };
  const queue = bp?.queue ?? { enabled: false, wait_timeout_seconds: 60, hold_audio: 'none', hold_audio_url: '' };
  const presetCode = bp?.llm_preset ?? 'hemat';

  const customHoldUrlOk = /^https:\/\/[^\s]+$/i.test(queue.hold_audio_url ?? '');
  const queueInvalid = queue.enabled && queue.hold_audio === 'custom' && !customHoldUrlOk;
  const voiceMissing = !audio?.voice_id;

  function patch(updater: (next: Blueprint) => void) {
    setBp((current) => {
      if (!current) return current;
      const next = clone(current);
      updater(next);
      return next;
    });
  }

  function applyPreset(code: string) {
    const preset = TTS_STYLE_PRESETS.find((item) => item.code === code);
    if (!preset) return;
    patch((next) => {
      next.audio = { ...(next.audio ?? { voice_id: '' }), style: preset.code, speed: null, stability: null };
    });
  }

  async function save() {
    if (!bp || saving) return;
    if (voiceMissing) {
      toast.error('Pilih satu suara dulu sebelum menyimpan.');
      return;
    }
    if (queueInvalid) {
      toast.error('Alamat musik tunggu harus diawali https:// dan tanpa spasi.');
      return;
    }
    setSaving(true);
    try {
      const result = await saveBlueprint(bp);
      const saved = clone(result.blueprint ?? bp);
      setBp(saved);
      setOriginal(clone(saved));
      setData((current) => (current ? { ...current, blueprint: saved } : current));
      setSavedAt(result.saved_at ?? new Date().toISOString());
      toast.success('Pengaturan suara tersimpan.');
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
        <Skeleton className="h-48 w-full" />
        <Skeleton className="h-48 w-full" />
      </div>
    );
  }
  if (error) return <ErrorState message={error} onRetry={() => void load()} />;

  if (!bp) {
    return (
      <Card className="border-dashed">
        <CardContent className="flex flex-col items-start gap-2 p-4">
          <p className="text-sm font-semibold text-foreground">Pengaturan agen belum ada</p>
          <p className="max-w-prose text-sm leading-relaxed text-muted-foreground">
            Pilih template lebih dulu agar suara, gaya bicara, dan antrean bisa disimpan.
          </p>
          <Button asChild variant="outline" size="sm"><Link href="/agents/galeri">Buka galeri template</Link></Button>
        </CardContent>
      </Card>
    );
  }

  return (
    <div className="flex flex-col gap-4" data-testid="guided-audio-queue">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <h2 className="text-lg font-semibold text-foreground">Suara & antrean</h2>
          <p className="mt-0.5 max-w-prose text-sm leading-relaxed text-muted-foreground">
            Pilih bagaimana agen terdengar dan apa yang terjadi saat banyak pelanggan menelepon bersamaan.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <span className="vn-chip">
            {savedAt ? 'Tersimpan' : dirty ? 'Belum tersimpan' : published ? 'Sesuai terbitan' : 'Draf'}
          </span>
          <Button variant="ghost" size="sm" onClick={() => void load()}>
            <RefreshCw className="mr-1.5 size-3.5" aria-hidden /> Muat ulang
          </Button>
        </div>
      </div>

      <SectionCard
        title="Suara agen"
        description="Suara kurasi Indonesia. Dengarkan contohnya di halaman Atur agen bila tersedia."
        aside={<span className="vn-chip">{audio?.voice_name || personas.find((persona) => persona.voice_id === audio?.voice_id)?.name || 'Belum dipilih'}</span>}
      >
        {personasQ.isLoading ? (
          <div className="grid gap-2 sm:grid-cols-2" aria-busy="true">
            <Skeleton className="h-16 w-full" />
            <Skeleton className="h-16 w-full" />
          </div>
        ) : personas.length === 0 ? (
          <div className="flex flex-wrap items-center gap-2 text-sm text-muted-foreground">
            <Volume2 className="size-4" aria-hidden />
            Katalog suara belum termuat.
            <Button variant="outline" size="sm" onClick={() => void personasQ.refetch()}>Coba lagi</Button>
          </div>
        ) : (
          <div className="grid max-h-64 gap-2 overflow-y-auto sm:grid-cols-2" role="group" aria-label="Pilihan suara agen">
            {personas.map((persona) => {
              const active = audio?.voice_id === persona.voice_id;
              return (
                <button
                  key={persona.id}
                  type="button"
                  aria-pressed={active}
                  onClick={() => patch((next) => { next.audio = { ...(next.audio ?? { voice_id: '' }), voice_id: persona.voice_id, voice_name: persona.name }; })}
                  className={cn(
                    'flex min-h-16 flex-col gap-0.5 rounded-[10px] border px-3 py-2 text-left transition-colors',
                    active
                      ? 'border-[hsl(var(--primary))] bg-[hsl(var(--accent))]'
                      : 'border-[hsl(var(--border))] hover:border-[hsl(var(--primary))]/40 hover:bg-[hsl(var(--secondary))]',
                    FOCUS_RING,
                  )}
                >
                  <span className="flex items-center justify-between gap-2">
                    <span className="truncate text-sm font-semibold text-foreground">{persona.name}</span>
                    {active ? <Check className="size-4 shrink-0 text-[hsl(var(--primary))]" aria-hidden /> : null}
                  </span>
                  <span className="text-[11px] text-muted-foreground">
                    {persona.voice_label || persona.description || 'Aksen Indonesia'}
                  </span>
                </button>
              );
            })}
          </div>
        )}
        {voiceMissing ? <p className="text-[11px] text-destructive">Pilih satu suara sebelum menyimpan.</p> : null}
      </SectionCard>

      <SectionCard title="Gaya bicara" description="Pilih satu gaya dasar; penyesuaian halus ada di bawahnya.">
        <div className="grid gap-2 sm:grid-cols-3" role="group" aria-label="Gaya bicara">
          {TTS_STYLE_PRESETS.map((style) => {
            const active = audio?.style === style.code;
            return (
              <button
                key={style.code}
                type="button"
                aria-pressed={active}
                onClick={() => applyPreset(style.code)}
                className={cn(
                  'flex min-h-20 flex-col gap-1 rounded-[10px] border px-3 py-2.5 text-left transition-colors',
                  active
                    ? 'border-[hsl(var(--primary))] bg-[hsl(var(--accent))]'
                    : 'border-[hsl(var(--border))] hover:border-[hsl(var(--primary))]/40 hover:bg-[hsl(var(--secondary))]',
                  FOCUS_RING,
                )}
              >
                <span className="flex items-center justify-between gap-2">
                  <span className="text-sm font-semibold text-foreground">{style.label}</span>
                  {active ? <Check className="size-4 shrink-0 text-[hsl(var(--primary))]" aria-hidden /> : null}
                </span>
                <span className="text-[11px] leading-relaxed text-muted-foreground">{style.description}</span>
              </button>
            );
          })}
        </div>
      </SectionCard>

      <SectionCard
        title="Penyesuaian halus"
        description="Nilai mengikuti gaya yang dipilih sampai Anda mengubahnya sendiri."
        aside={
          <Button variant="ghost" size="sm" onClick={() => applyPreset(audio?.style ?? 'ramah')}>
            Kembalikan ke gaya
          </Button>
        }
      >
        <div className="grid gap-4 sm:grid-cols-2">
          <RangeRow
            id="audio-speed"
            label="Kecepatan bicara"
            hint="Lebih lambat memudahkan pelanggan lanjut usia; lebih cepat terasa sigap."
            value={audio?.speed ?? 1}
            min={0.7}
            max={1.2}
            step={0.05}
            valueText={speedLabel(audio?.speed ?? 1)}
            onChange={(value) => patch((next) => { next.audio = { ...(next.audio ?? { voice_id: '' }), speed: value }; })}
          />
          <RangeRow
            id="audio-stability"
            label="Ketenangan nada"
            hint="Nada stabil terdengar tenang; nada ekspresif terdengar lebih hidup."
            value={audio?.stability ?? 0.45}
            min={0}
            max={1}
            step={0.05}
            valueText={stabilityLabel(audio?.stability ?? 0.45)}
            onChange={(value) => patch((next) => { next.audio = { ...(next.audio ?? { voice_id: '' }), stability: value }; })}
          />
        </div>
      </SectionCard>

      <SectionCard title="Giliran bicara" description="Seberapa cepat agen menjawab dan bagaimana ia menangani pelanggan yang diam.">
        <div className="flex flex-wrap gap-2" role="group" aria-label="Gaya giliran bicara">
          {TURN_STYLE_COPY.map((style) => {
            const active = turn.style === style.code;
            return (
              <button
                key={style.code}
                type="button"
                aria-pressed={active}
                onClick={() => patch((next) => { next.turn = { ...(next.turn ?? turn), style: style.code }; })}
                className={cn(
                  'min-h-9 rounded-[10px] border px-3 text-xs font-medium',
                  active
                    ? 'border-[hsl(var(--primary))] bg-[hsl(var(--accent))] text-[hsl(var(--accent-foreground))]'
                    : 'border-[hsl(var(--border))] text-muted-foreground hover:bg-[hsl(var(--secondary))]',
                  FOCUS_RING,
                )}
                title={style.description}
              >
                {style.label}
              </button>
            );
          })}
        </div>
        <RangeRow
          id="turn-timeout"
          label="Jeda sebelum agen menjawab"
          hint="Jeda lebih panjang memberi pelanggan waktu berpikir tanpa terasa menggantung."
          value={turn.turn_timeout_s}
          min={3}
          max={15}
          step={1}
          valueText={`${turn.turn_timeout_s} detik`}
          onChange={(value) => patch((next) => { next.turn = { ...(next.turn ?? turn), turn_timeout_s: value }; })}
        />
        <div className="flex flex-col gap-2 border-t border-[hsl(var(--border))] pt-3">
          <label className="flex items-center justify-between gap-3 text-sm">
            <span>
              Isyarat sopan saat pelanggan diam
              <span className="block text-[11px] text-muted-foreground">Agen menanyakan sekali apakah pelanggan masih di sana.</span>
            </span>
            <Switch
              checked={turn.soft_timeout_enabled}
              onCheckedChange={(checked) => patch((next) => { next.turn = { ...(next.turn ?? turn), soft_timeout_enabled: checked }; })}
            />
          </label>
          <label className="flex items-start justify-between gap-3 text-sm">
            <span>
              Sesuaikan dengan suara sekitar
              <span className="block text-[11px] text-muted-foreground">
                {features?.audio_advanced
                  ? 'Agen lebih sabar mendengar bila sekitar ramai.'
                  : `Tersedia di paket Pro dan Bisnis. Paket ${planLabel(planCode)} belum mencakup.`}
              </span>
            </span>
            <Switch
              checked={turn.noisy_environment_detection}
              disabled={!features?.audio_advanced}
              onCheckedChange={(checked) => patch((next) => { next.turn = { ...(next.turn ?? turn), noisy_environment_detection: checked }; })}
            />
          </label>
        </div>
      </SectionCard>

      <SectionCard title="Profil otak agen" description="Cara agen berpikir. Biaya mengikuti profil yang dipakai.">
        <div className="grid gap-2 sm:grid-cols-2" role="group" aria-label="Profil otak agen">
          {(presets.length ? presets : Object.entries(LLM_PRESET_COPY).map(([code, copy]) => ({ code, label: copy.label, description: copy.description, available: true, note: '' }))).map((preset) => {
            const active = presetCode === preset.code;
            const copy = LLM_PRESET_COPY[preset.code];
            return (
              <div
                key={preset.code}
                className={cn(
                  'flex flex-col gap-1 rounded-[10px] border px-3 py-2.5',
                  active ? 'border-[hsl(var(--primary))] bg-[hsl(var(--accent))]' : 'border-[hsl(var(--border))]',
                  !preset.available && 'opacity-80',
                )}
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="text-sm font-semibold text-foreground">{preset.label || copy?.label}</span>
                  {active ? <Check className="size-4 text-[hsl(var(--primary))]" aria-hidden /> : null}
                  {!preset.available ? <Lock className="size-3.5 text-muted-foreground" aria-hidden /> : null}
                </div>
                <p className="text-[11px] leading-relaxed text-muted-foreground">{preset.description || copy?.description}</p>
                {!preset.available ? (
                  <p className="text-[11px] text-muted-foreground">
                    Paket {planLabel(planCode)} belum mencakup profil ini.{' '}
                    <Link className="underline" href="/billing">Lihat paket</Link>
                  </p>
                ) : (
                  <div className="mt-1">
                    <Button
                      variant={active ? 'outline' : 'secondary'}
                      size="sm"
                      aria-pressed={active}
                      onClick={() => patch((next) => { next.llm_preset = preset.code; })}
                    >
                      {active ? 'Dipakai' : 'Pakai profil ini'}
                    </Button>
                  </div>
                )}
                {preset.note ? <p className="text-[11px] text-muted-foreground">{preset.note}</p> : null}
              </div>
            );
          })}
        </div>
      </SectionCard>

      <SectionCard
        title="Antrean panggilan"
        description="Saat semua saluran sedang dipakai, penelepon menunggu alih-alih langsung ditutup."
        aside={<span className="vn-chip">{features?.queue ? `${features.queue_slots} penelepon bisa menunggu` : 'Belum tersedia di paket Anda'}</span>}
      >
        {!features?.queue ? (
          <div className="flex flex-col items-start gap-2 rounded-[10px] border border-dashed border-[hsl(var(--border))] p-3">
            <p className="inline-flex items-center gap-2 text-sm font-medium">
              <Lock className="size-4" aria-hidden /> Antrean tersedia untuk paket Pro dan Bisnis
            </p>
            <p className="text-xs leading-relaxed text-muted-foreground">
              Paket {planLabel(planCode)} melayani panggilan tanpa antrean. Halaman Tagihan menjelaskan paket yang memuat antrean.
            </p>
            <Button variant="outline" size="sm" asChild><Link className="rounded-sm underline underline-offset-2 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[hsl(var(--ring))]" href="/billing">Lihat paket</Link></Button>
          </div>
        ) : (
          <div className="flex flex-col gap-4">
            <label className="flex items-center justify-between gap-3 text-sm">
              <span>
                Aktifkan antrean
                <span className="block text-[11px] text-muted-foreground">Penelepon mendengar info singkat lalu menunggu.</span>
              </span>
              <Switch
                checked={queue.enabled}
                onCheckedChange={(checked) => patch((next) => { next.queue = { ...(next.queue ?? queue), enabled: checked }; })}
              />
            </label>

            {queue.enabled ? (
              <>
                <div className="rounded-[10px] border border-[hsl(var(--border))] p-3">
                  <div className="flex items-center justify-between gap-2">
                    <p className="inline-flex items-center gap-2 text-xs font-medium text-foreground">
                      <Clock3 className="size-3.5" aria-hidden /> Perkiraan tunggu paling lama
                    </p>
                    <span className="text-xs tabular-nums text-muted-foreground">{waitLabel(queue.wait_timeout_seconds)}</span>
                  </div>
                  <Progress
                    className="mt-2"
                    ariaLabel="Perkiraan tunggu paling lama"
                    value={((queue.wait_timeout_seconds - 15) / (300 - 15)) * 100}
                  />
                  <RangeRow
                    id="queue-wait"
                    label="Batas menunggu"
                    hint="Setelah batas ini, penelepon diberi tahu bahwa staf akan menghubungi kembali."
                    value={queue.wait_timeout_seconds}
                    min={15}
                    max={300}
                    step={15}
                    valueText={waitLabel(queue.wait_timeout_seconds)}
                    onChange={(value) => patch((next) => { next.queue = { ...(next.queue ?? queue), wait_timeout_seconds: value }; })}
                  />
                </div>

                <div className="space-y-1.5">
                  <Label htmlFor="queue-hold">Suara saat menunggu</Label>
                  <select
                    id="queue-hold"
                    className="vn-select w-full"
                    value={queue.hold_audio}
                    onChange={(event) => patch((next) => { next.queue = { ...(next.queue ?? queue), hold_audio: event.target.value }; })}
                  >
                    {QUEUE_HOLD_AUDIO_COPY.map((item) => (
                      <option
                        key={item.code}
                        value={item.code}
                        disabled={item.code === 'custom' && !features?.queue_custom_hold_audio}
                      >
                        {item.label}
                        {item.code === 'custom' && !features?.queue_custom_hold_audio ? ' (paket Bisnis)' : ''}
                      </option>
                    ))}
                  </select>
                  {!features?.queue_custom_hold_audio ? (
                    <p className="inline-flex items-start gap-1.5 text-[11px] leading-relaxed text-muted-foreground">
                      <Lock className="mt-0.5 size-3 shrink-0" aria-hidden />
                      Musik tunggu milik sendiri tersedia di paket Bisnis. Bawaan VoiceNow bisa dipakai sekarang.
                    </p>
                  ) : null}
                </div>

                {queue.hold_audio === 'custom' ? (
                  <div className="space-y-1.5">
                    <Label htmlFor="queue-hold-url">Alamat musik tunggu</Label>
                    <Input
                      id="queue-hold-url"
                      value={queue.hold_audio_url}
                      placeholder="https://"
                      inputMode="url"
                      aria-invalid={!customHoldUrlOk || undefined}
                      onChange={(event) => patch((next) => { next.queue = { ...(next.queue ?? queue), hold_audio_url: event.target.value }; })}
                    />
                    <p className={cn('text-[11px]', customHoldUrlOk ? 'text-muted-foreground' : 'text-destructive')}>
                      Alamat harus diawali https:// dan bisa diakses publik. Berkas audio tidak diunggah lewat halaman ini.
                    </p>
                  </div>
                ) : null}
              </>
            ) : (
              <p className="inline-flex items-start gap-1.5 text-[11px] leading-relaxed text-muted-foreground">
                <AlertTriangle className="mt-0.5 size-3 shrink-0" aria-hidden />
                Saat antrean mati, penelepon yang datang di luar kapasitas akan mendengar pesan sibuk.
              </p>
            )}
          </div>
        )}
      </SectionCard>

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
            onClick={() => { setBp(original ? clone(original) : null); setSavedAt(null); }}
            disabled={!dirty || saving}
          >
            Buang perubahan
          </Button>
          <Button size="sm" onClick={() => void save()} disabled={!dirty || saving || voiceMissing} loading={saving}>
            {saving ? null : <Loader2 className="mr-1.5 size-3.5 animate-spin motion-reduce:animate-none" aria-hidden />} Simpan pengaturan suara
          </Button>
        </div>
      </div>
    </div>
  );
}
