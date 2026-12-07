'use client';

import { useEffect, useRef, useState } from 'react';
import { useRouter } from 'next/navigation';
import Link from 'next/link';
import { Button } from '@/components/ui/button';
import { Check, Volume2 } from 'lucide-react';
import { StartShell } from '@/components/start/start-shell';
import { StartDraftNotice, useStartDraft } from '@/components/start/start-draft';
import { usePrelaunch } from '@/components/prelaunch-state';
import { ComingSoon } from '@/components/marketing/prelaunch';
import { getSupabase } from '@/lib/supabase';
import { apiFetchBlob } from '@/lib/api';
import { PersonaPreviewCache, playPreview, stopPreview } from '@/lib/previewAudio';
import { usePersonas, type Persona } from '@/lib/queries';
import { personaDisplay, recommendedPersonas } from '@/lib/persona-cards';
import { useT } from '@/lib/i18n/use-t';
import { cn } from '@/lib/utils';

const cache = new PersonaPreviewCache();

function previewLocale(persona: Persona, language: string) {
  if ((language === 'id' || language === 'en') && persona.languages?.some(entry => entry.locale === language)) {
    return language;
  }
  return persona.native_locale || 'id';
}

export default function StartVoicePage() {
  const { t } = useT();
  const router = useRouter();
  const prelaunch = usePrelaunch();
  const draft = useStartDraft(!prelaunch);
  const query = usePersonas();
  const personas = query.data?.personas ?? [];
  const tenant = draft.tenant;
  const [selected, setSelected] = useState('');
  const [showAll, setShowAll] = useState(false);
  const [playing, setPlaying] = useState<string | null>(null);
  const [playError, setPlayError] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const sequence = useRef(0);
  const copy = t.onboarding.start;
  const personaId = selected || String(tenant?.agent_config?.persona_id ?? '');
  const vertical = String(tenant?.vertical ?? tenant?.agent_config?.vertical ?? 'villa');
  const language = String(tenant?.agent_config?.language ?? 'id');
  const list = recommendedPersonas(personas, vertical, personaId);
  const cards = showAll ? personas : list;

  useEffect(() => () => {
    sequence.current++;
    stopPreview();
  }, []);

  async function play(persona: Persona) {
    if (playing) return;
    const locale = previewLocale(persona, language);
    const key = persona.id + ':' + locale;
    const token = ++sequence.current;
    setPlaying(key);
    setPlayError(false);
    try {
      let blob = cache.get(key);
      if (!blob) {
        blob = await apiFetchBlob('/api/personas/' + persona.id + '/preview', { params: { locale } });
        cache.set(key, blob);
      }
      if (token !== sequence.current) return;
      if (!blob.size) throw new Error('empty sample');
      await playPreview(URL.createObjectURL(blob));
    } catch {
      if (token === sequence.current) setPlayError(true);
    } finally {
      if (token === sequence.current) setPlaying(null);
    }
  }

  async function next(useSelectedVoice: boolean) {
    if (saving || !tenant?.id) return;
    const selectedVoice = useSelectedVoice ? personas.find(persona => persona.id === personaId) : undefined;
    if (useSelectedVoice && !selectedVoice) {
      setError(copy.voiceRequired);
      document.querySelector<HTMLInputElement>('input[name="start-voice"]')?.focus();
      return;
    }
    setError('');
    setSaving(true);
    try {
      const supabase = getSupabase();
      const { data: fresh, error: readError } = await supabase.from('tenants').select('agent_config,agent_config_draft').eq('id', tenant.id).single();
      if (readError) throw readError;
      const agentConfig = {
        ...(fresh?.agent_config ?? {}),
        ...(selectedVoice ? { persona_id: selectedVoice.id, voice_id: selectedVoice.voice_id } : {}),
        onboarding_step: 4,
      };
      const { error: writeError } = await supabase.from('tenants')
        .update({
          agent_config: agentConfig,
          ...(selectedVoice ? {
            agent_config_draft: {
              ...(fresh?.agent_config_draft ?? {}),
              persona_id: selectedVoice.id,
              voice_id: selectedVoice.voice_id,
            },
          } : {}),
          updated_at: new Date().toISOString(),
        }).eq('id', tenant.id);
      if (writeError) throw writeError;
      router.push('/start/preview');
    } catch {
      setError(copy.error);
    } finally {
      setSaving(false);
    }
  }

  if (prelaunch) return <ComingSoon resume />;
  return (
    <StartShell stepLabel={copy.step2} title={copy.voiceTitle} lead={copy.voiceLead} footer={<>
      <Link href="/start/template" className="inline-flex min-h-11 items-center text-sm text-muted-foreground hover:underline">{copy.back}</Link>
      <Button size="lg" loading={saving} disabled={!tenant || query.isPending || query.isError || !cards.length}
        onClick={() => void next(true)}>{saving ? copy.saving : copy.next}</Button>
    </>}>
      {!tenant ? <StartDraftNotice status={draft.status} retry={draft.retry} /> : query.isPending ? (
        <p role="status" className="text-sm text-muted-foreground">{copy.loadingVoices}</p>
      ) : query.isError || !cards.length ? (
        <div className="space-y-2 text-sm text-muted-foreground">
          <p role={query.isError ? 'alert' : 'status'}>{query.isError ? copy.voicesUnavailable : copy.voicesEmpty}</p>
          <div className="flex flex-wrap gap-2">
            <Button variant="outline" loading={query.isFetching} onClick={() => void query.refetch()}>{copy.retry}</Button>
            <Button loading={saving} onClick={() => void next(false)}>{copy.voiceLater}</Button>
          </div>
        </div>
      ) : (
        <div className="space-y-3">
          <fieldset className="grid gap-2">
            <legend className="sr-only">{copy.voiceTitle}</legend>
            {cards.map(persona => {
              const active = personaId === persona.id;
              const { short, role } = personaDisplay(persona);
              const sampleKey = persona.id + ':' + previewLocale(persona, language);
              return (
                <div key={persona.id} className={cn(
                  'flex flex-wrap items-center justify-between gap-1 rounded-[var(--radius-card)] border p-2',
                  active ? 'border-primary bg-accent' : 'border-border bg-card',
                )}>
                  <label className="vn-start-choice flex min-h-11 min-w-0 flex-1 cursor-pointer items-start gap-2 rounded-md p-2">
                    <input type="radio" name="start-voice" className="sr-only" checked={active}
                      data-testid={'start-persona-' + persona.slug}
                      onChange={() => { setSelected(persona.id); setError(''); }} />
                    <span aria-hidden className={cn('grid size-5 shrink-0 place-items-center rounded-full border',
                      active ? 'border-primary bg-primary text-primary-foreground' : 'border-border')}>
                      {active && <Check size={12} />}
                    </span>
                    <span className="min-w-0">
                      <span className="block text-sm font-medium">{short}</span>
                      <span className="block text-xs text-muted-foreground">{persona.description || role}</span>
                    </span>
                  </label>
                  <Button variant="ghost" className="min-h-11 text-primary" aria-label={copy.listen + ' ' + short}
                    loading={playing === sampleKey} disabled={Boolean(playing) && playing !== sampleKey}
                    onClick={() => void play(persona)}>
                    <Volume2 size={14} aria-hidden />
                    {copy.listen}
                  </Button>
                </div>
              );
            })}
          </fieldset>
          {personas.length > list.length && <button type="button" aria-expanded={showAll}
            onClick={() => setShowAll(value => !value)} className="min-h-11 text-sm font-medium text-primary hover:underline">
            {showAll ? copy.showFewer : copy.showAll}
          </button>}
          {playError && <p role="alert" className="text-sm text-destructive">{copy.previewFailed}</p>}
          {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
        </div>
      )}
    </StartShell>
  );
}
