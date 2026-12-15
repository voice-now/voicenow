'use client';

import { useCallback, useEffect, useMemo, useState } from 'react';
import Link from 'next/link';
import { toast } from 'sonner';
import { AlertTriangle, Check, Clock3, Loader2, Settings2, RefreshCw, Volume2 } from 'lucide-react';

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
  QUEUE_HOLD_AUDIO_COPY,
  TTS_STYLE_PRESETS,
  TURN_STYLE_COPY,
} from '@/lib/agent-features';
import { apiErrorMessage } from '@/lib/i18n/errors';
import { useT } from '@/lib/i18n/use-t';
import { cn } from '@/lib/utils';

/**
 * Suara & Antrean (fitur 2): suara kurasi, tiga preset gaya bicara, penyesuaian
 * halus dalam bahasa manusia, profil penalaran agen, dan antrean panggilan.
 *
 * Seluruh nilai disimpan ke blueprint agen (`PUT /api/agents/me/blueprint`) —
 * satu sumber kebenaran dengan panel lain. Penyedia LLM, model, dan kredensial
 * suara diatur terpusat di `/settings#set-model`, bukan di panel ini.
 */

const FOCUS_RING = 'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[hsl(var(--ring))] focus-visible:ring-offset-2';

const PRESET_FALLBACK: LlmPreset[] = [
  { code: 'hemat', label: 'Fast & efficient', description: 'Quick replies for most conversations.', available: true, note: '' },
  { code: 'seimbang', label: 'Balanced', description: 'Balance reply speed and detail.', available: true, note: '' },
  { code: 'mendalam', label: 'Deep reasoning', description: 'For complex questions and complaints.', available: true, note: '' },
];

const PRESET_COPY: Record<string, { label: string; description: string }> = {
  hemat: PRESET_FALLBACK[0],
  seimbang: PRESET_FALLBACK[1],
  mendalam: PRESET_FALLBACK[2],
};

function clone<T>(value: T): T {
  return JSON.parse(JSON.stringify(value)) as T;
}

function waitLabel(seconds: number): string {
  if (seconds < 60) return `${seconds} sec`;
  const minutes = Math.round(seconds / 60);
  return `${minutes} min`;
}

function speedLabel(value: number): string {
  if (value < 0.9) return 'Slower than usual';
  if (value > 1.05) return 'Faster than usual';
  return 'Normal';
}

function stabilityLabel(value: number): string {
  if (value < 0.35) return 'More expressive';
  if (value > 0.7) return 'More even';
  return 'Balanced';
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

  const published = data?.published ?? null;

  const audio = bp?.audio;
  const voiceName = audio?.voice_name === 'Suara kurasi'
    ? 'Curated voice'
    : audio?.voice_name || audio?.voice_id;
  const turn = bp?.turn ?? { style: 'normal', turn_timeout_s: 7, noisy_environment_detection: false, soft_timeout_enabled: true };
  const queue = bp?.queue ?? { enabled: false, wait_timeout_seconds: 60, hold_audio: 'none', hold_audio_url: '' };
  const presetCode = bp?.llm_preset ?? 'hemat';
  const presetOptions = useMemo(() => {
    const byCode = new Map(PRESET_FALLBACK.map((preset) => [preset.code, preset]));
    for (const preset of presets) {
      if (preset?.code) byCode.set(preset.code, preset);
    }
    return Array.from(byCode.values());
  }, [presets]);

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
      toast.error('Choose a voice before saving.');
      return;
    }
    if (queueInvalid) {
      toast.error('Enter an HTTPS hold audio URL without spaces.');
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
      toast.success('Voice settings saved.');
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
          <p className="text-sm font-semibold text-foreground">Agent settings unavailable</p>
          <p className="max-w-prose text-sm leading-relaxed text-muted-foreground">
            Apply a template to set up the agent.
          </p>
          <Button asChild variant="outline" size="sm"><Link href="/agents/galeri">Browse templates</Link></Button>
        </CardContent>
      </Card>
    );
  }

  return (
    <div className="flex flex-col gap-4" data-testid="guided-audio-queue">
      <div className="flex flex-wrap items-center justify-end gap-2">
        <span className="vn-chip">
          {savedAt ? 'Saved' : dirty ? 'Unsaved' : published ? 'Matches published settings' : 'Draft'}
        </span>
        <Button variant="ghost" size="sm" onClick={() => void load()}>
          <RefreshCw className="mr-1.5 size-3.5" aria-hidden /> Reload
        </Button>
      </div>

      <SectionCard
        title="Agent voice"
       
        aside={<span className="vn-chip">{voiceName || 'No voice selected'}</span>}
      >
        <div className="flex flex-wrap items-center gap-2 text-sm text-muted-foreground" data-testid="voice-catalog-deployment">
          <Volume2 className="size-4" aria-hidden />
          {audio?.voice_id ? `Configured voice: ${voiceName}.` : 'Select a voice through the configured provider.'}
        </div>
        {voiceMissing ? <p className="text-[11px] text-destructive">Choose a voice before saving.</p> : null}
      </SectionCard>

      <SectionCard title="Speaking style">
        <div className="grid gap-2 sm:grid-cols-3" role="group" aria-label="Speaking style">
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
        title="Voice adjustments"
       
        aside={
          <Button variant="ghost" size="sm" onClick={() => applyPreset(audio?.style ?? 'ramah')}>
            Reset to preset
          </Button>
        }
      >
        <div className="grid gap-4 sm:grid-cols-2">
          <RangeRow
            id="audio-speed"
            label="Speaking speed"
            hint="Adjust how quickly the agent speaks."
            value={audio?.speed ?? 1}
            min={0.7}
            max={1.2}
            step={0.05}
            valueText={speedLabel(audio?.speed ?? 1)}
            onChange={(value) => patch((next) => { next.audio = { ...(next.audio ?? { voice_id: '' }), speed: value }; })}
          />
          <RangeRow
            id="audio-stability"
            label="Tone stability"
            hint="Use a lower value for a more expressive voice."
            value={audio?.stability ?? 0.45}
            min={0}
            max={1}
            step={0.05}
            valueText={stabilityLabel(audio?.stability ?? 0.45)}
            onChange={(value) => patch((next) => { next.audio = { ...(next.audio ?? { voice_id: '' }), stability: value }; })}
          />
        </div>
      </SectionCard>

      <SectionCard title="Turn-taking">
        <div className="flex flex-wrap gap-2" role="group" aria-label="Turn-taking style">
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
          label="Delay before replying"
          hint="A longer delay gives the customer more time to speak."
          value={turn.turn_timeout_s}
          min={3}
          max={15}
          step={1}
          valueText={`${turn.turn_timeout_s} sec`}
          onChange={(value) => patch((next) => { next.turn = { ...(next.turn ?? turn), turn_timeout_s: value }; })}
        />
        <div className="flex flex-col gap-2 border-t border-[hsl(var(--border))] pt-3">
          <label className="flex items-center justify-between gap-3 text-sm">
            <span>
              Check in after silence
              <span className="block text-[11px] text-muted-foreground">Ask once whether the customer is still there.</span>
            </span>
            <Switch
              checked={turn.soft_timeout_enabled}
              onCheckedChange={(checked) => patch((next) => { next.turn = { ...(next.turn ?? turn), soft_timeout_enabled: checked }; })}
            />
          </label>
          <label className="flex items-start justify-between gap-3 text-sm">
            <span>
              Adjust for background noise
              <span className="block text-[11px] text-muted-foreground">
                Allow more time for speech in noisy environments.
              </span>
            </span>
            <Switch
              checked={turn.noisy_environment_detection}
              onCheckedChange={(checked) => patch((next) => { next.turn = { ...(next.turn ?? turn), noisy_environment_detection: checked }; })}
            />
          </label>
        </div>
      </SectionCard>

      <SectionCard
        title="Reasoning profile"
       
        aside={
          <Button asChild variant="outline" size="sm">
            <Link href="/settings#set-model">
              <Settings2 className="mr-1.5 size-3.5" aria-hidden /> Model &amp; voice settings
            </Link>
          </Button>
        }
      >
        <div className="grid gap-2 sm:grid-cols-3" role="group" aria-label="Reasoning profile">
          {presetOptions.map((preset) => {
            const active = presetCode === preset.code;
            const copy = PRESET_COPY[preset.code];
            const label = copy?.label ?? preset.label ?? preset.code;
            const description = copy?.description ?? preset.description ?? '';
            return (
              <div
                key={preset.code}
                className={cn(
                  'flex flex-col gap-1 rounded-[10px] border px-3 py-2.5',
                  active ? 'border-[hsl(var(--primary))] bg-[hsl(var(--accent))]' : 'border-[hsl(var(--border))]',
                )}
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="text-sm font-semibold text-foreground">{label}</span>
                  {active ? <Check className="size-4 text-[hsl(var(--primary))]" aria-hidden /> : null}
                </div>
                <p className="text-[11px] leading-relaxed text-muted-foreground">{description}</p>
                <div className="mt-1">
                  <Button
                    variant={active ? 'outline' : 'secondary'}
                    size="sm"
                    aria-pressed={active}
                    onClick={() => patch((next) => { next.llm_preset = preset.code; })}
                  >
                    {active ? 'Selected' : 'Use this profile'}
                  </Button>
                </div>
              </div>
            );
          })}
        </div>
      </SectionCard>

      <SectionCard
        title="Call queue"
       
      >
          <div className="flex flex-col gap-4">
            <label className="flex items-center justify-between gap-3 text-sm">
              <span>
                Enable call queue
                <span className="block text-[11px] text-muted-foreground">Play a short message before placing callers on hold.</span>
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
                      <Clock3 className="size-3.5" aria-hidden /> Maximum wait
                    </p>
                    <span className="text-xs tabular-nums text-muted-foreground">{waitLabel(queue.wait_timeout_seconds)}</span>
                  </div>
                  <Progress
                    className="mt-2"
                    ariaLabel="Maximum wait"
                    value={((queue.wait_timeout_seconds - 15) / (300 - 15)) * 100}
                  />
                  <RangeRow
                    id="queue-wait"
                    label="Wait limit"
                    hint="After this limit, play a message offering a staff callback."
                    value={queue.wait_timeout_seconds}
                    min={15}
                    max={300}
                    step={15}
                    valueText={waitLabel(queue.wait_timeout_seconds)}
                    onChange={(value) => patch((next) => { next.queue = { ...(next.queue ?? queue), wait_timeout_seconds: value }; })}
                  />
                </div>

                <div className="space-y-1.5">
                  <Label htmlFor="queue-hold">Hold audio</Label>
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
                      >
                        {item.label}
                      </option>
                    ))}
                  </select>
                </div>

                {queue.hold_audio === 'custom' ? (
                  <div className="space-y-1.5">
                    <Label htmlFor="queue-hold-url">Hold audio URL</Label>
                    <Input
                      id="queue-hold-url"
                      value={queue.hold_audio_url}
                      placeholder="https://"
                      inputMode="url"
                      aria-invalid={!customHoldUrlOk || undefined}
                      onChange={(event) => patch((next) => { next.queue = { ...(next.queue ?? queue), hold_audio_url: event.target.value }; })}
                    />
                    <p className={cn('text-[11px]', customHoldUrlOk ? 'text-muted-foreground' : 'text-destructive')}>
                      Enter a publicly accessible HTTPS URL for the audio file.
                    </p>
                  </div>
                ) : null}
              </>
            ) : (
              <p className="inline-flex items-start gap-1.5 text-[11px] leading-relaxed text-muted-foreground">
                <AlertTriangle className="mt-0.5 size-3 shrink-0" aria-hidden />
                The queue is disabled.
              </p>
            )}
          </div>
      </SectionCard>

      <div className="sticky bottom-0 flex flex-wrap items-center justify-between gap-2 rounded-[10px] border border-[hsl(var(--border))] bg-card px-3 py-2.5">
        <div className="min-w-0">
          <p className="text-xs text-muted-foreground">
            {dirty ? 'Unsaved changes.' : savedAt ? 'Saved to agent settings.' : 'No changes.'}
          </p>
          <p className="text-[11px] text-muted-foreground">
            Review and publish from <Link className="underline" href="/agents/alur">Flow &amp; SOP</Link>.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button
            variant="outline"
            size="sm"
            onClick={() => { setBp(original ? clone(original) : null); setSavedAt(null); }}
            disabled={!dirty || saving}
          >
            Discard changes
          </Button>
          <Button size="sm" onClick={() => void save()} disabled={!dirty || saving || voiceMissing} loading={saving}>
            {saving ? null : <Loader2 className="mr-1.5 size-3.5 animate-spin motion-reduce:animate-none" aria-hidden />} Save voice settings
          </Button>
        </div>
      </div>
    </div>
  );
}
