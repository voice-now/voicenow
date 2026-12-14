'use client';

import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { useT } from '@/lib/i18n/use-t';
import {
  VOICE_ENGINES,
  providerLogoSrc,
  voiceEngine,
  type ProviderLogoId,
  type VoiceEngineId,
} from '@/lib/model/providers';
import { cn } from '@/lib/utils';

export type VoiceArchitecture = 'speech_to_speech' | 'cascade';

export type VoiceCallStepProps = {
  providerLabel: string;
  providerLogo: ProviderLogoId;
  nativeVoice: boolean;
  enabled: boolean;
  architecture: VoiceArchitecture;
  engineId: VoiceEngineId;
  voiceModel: string;
  voiceApiKey: string;
  storageReady: boolean;
  loading: boolean;
  errorMessage: string;
  onToggle: (enabled: boolean) => void;
  onArchitecture: (architecture: VoiceArchitecture) => void;
  onEngine: (engine: VoiceEngineId) => void;
  onVoiceModel: (value: string) => void;
  onVoiceKey: (value: string) => void;
};

/**
 * Substep 2: the binary Voice Call choice and, when it is on, either the native
 * S2S/Cascade switch (Step 1 provider already speaks) or the five speech engines.
 *
 * WhatsApp voice notes are deliberately absent: they remain a Settings feature.
 * Every cloud engine asks for a developer speech key; no consumer OAuth login is
 * offered anywhere.
 */
export function VoiceCallStep({
  providerLabel,
  providerLogo,
  nativeVoice,
  enabled,
  architecture,
  engineId,
  voiceModel,
  voiceApiKey,
  storageReady,
  loading,
  errorMessage,
  onToggle,
  onArchitecture,
  onEngine,
  onVoiceModel,
  onVoiceKey,
}: VoiceCallStepProps) {
  const { t } = useT();
  const copy = t.onboarding.start;
  const wizard = copy.modelWizard;
  const engine = voiceEngine(engineId);
  const engineCopy = wizard.engines[engine.id];
  const localCopy = wizard.engines.local_whisper_kokoro;

  return (
    <section className="space-y-5" aria-label={wizard.substeps.voice}>
      <div className="space-y-1.5">
        <p className="text-[13px] font-medium">{wizard.voice.choiceLabel}</p>
        <div className="grid gap-2 sm:grid-cols-2">
          <button
            type="button"
            aria-pressed={!enabled}
            onClick={() => onToggle(false)}
            className={cn(
              'min-h-11 min-w-0 rounded-[var(--radius-control)] border p-3 text-left transition-colors',
              'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2',
              'active:scale-[0.99]',
              !enabled ? 'border-primary bg-accent' : 'border-border bg-card hover:bg-secondary',
            )}
          >
            <span className="block text-sm font-semibold">{wizard.voice.offTitle}</span>
            <span className="mt-0.5 block text-xs text-muted-foreground">{wizard.voice.offDesc}</span>
          </button>
          <button
            type="button"
            aria-pressed={enabled}
            onClick={() => onToggle(true)}
            className={cn(
              'min-h-11 min-w-0 rounded-[var(--radius-control)] border p-3 text-left transition-colors',
              'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2',
              'active:scale-[0.99]',
              enabled ? 'border-primary bg-accent' : 'border-border bg-card hover:bg-secondary',
            )}
          >
            <span className="block text-sm font-semibold">{wizard.voice.onTitle}</span>
            <span className="mt-0.5 block text-xs text-muted-foreground">{wizard.voice.onDesc}</span>
          </button>
        </div>
      </div>

      {enabled ? (
        <div className="space-y-4 border-t border-border pt-5">
          {nativeVoice ? (
            <>
              <div className="flex items-center gap-2 rounded-[var(--radius-control)] border border-success bg-success-soft px-3 py-2.5 text-sm">
                <img
                  src={providerLogoSrc(providerLogo)}
                  alt=""
                  aria-hidden="true"
                  width={18}
                  height={18}
                  className="h-[18px] w-[18px] shrink-0 object-contain"
                />
                <span className="min-w-0">{wizard.voice.reuse.replace('{provider}', providerLabel)}</span>
              </div>

              <div className="space-y-1.5">
                <p className="text-[13px] font-medium">{copy.voice.architecture}</p>
                <div className="flex flex-wrap gap-2">
                  <Button
                    type="button"
                    size="sm"
                    variant={architecture === 'speech_to_speech' ? 'default' : 'outline'}
                    aria-pressed={architecture === 'speech_to_speech'}
                    className="min-h-11"
                    onClick={() => onArchitecture('speech_to_speech')}
                  >
                    {wizard.voice.s2s}
                  </Button>
                  <Button
                    type="button"
                    size="sm"
                    variant={architecture === 'cascade' ? 'default' : 'outline'}
                    aria-pressed={architecture === 'cascade'}
                    className="min-h-11"
                    onClick={() => onArchitecture('cascade')}
                  >
                    {wizard.voice.cascade}
                  </Button>
                </div>
                <p className="min-h-4 text-xs leading-relaxed text-muted-foreground">
                  {architecture === 'cascade' ? `${localCopy.name} · ${localCopy.sub}` : null}
                </p>
              </div>
            </>
          ) : (
            <>
              <div className="flex gap-3 border-l-2 border-warning bg-warning-soft p-3">
                <img
                  src={providerLogoSrc(providerLogo)}
                  alt=""
                  aria-hidden="true"
                  width={18}
                  height={18}
                  className="mt-0.5 h-[18px] w-[18px] shrink-0 object-contain"
                />
                <p className="min-w-0 text-sm leading-relaxed">{wizard.voice.textOnly.replace('{provider}', providerLabel)}</p>
              </div>

              <div className="space-y-1.5">
                <p className="text-[13px] font-medium">{wizard.voice.engineLabel}</p>
                <div role="group" aria-label={wizard.voice.engineLabel} className="grid grid-cols-2 gap-2 sm:grid-cols-3">
                  {VOICE_ENGINES.map((entry) => {
                    const meta = wizard.engines[entry.id];
                    const active = entry.id === engine.id;
                    return (
                      <button
                        key={entry.id}
                        type="button"
                        aria-pressed={active}
                        onClick={() => onEngine(entry.id)}
                        className={cn(
                          'flex min-h-11 min-w-0 items-center gap-3 rounded-[var(--radius-control)] border p-3 text-left transition-colors',
                          'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2',
                          'active:scale-[0.99]',
                          active ? 'border-primary bg-accent' : 'border-border bg-card hover:bg-secondary',
                        )}
                      >
                        <img
                          src={providerLogoSrc(entry.logo)}
                          alt=""
                          aria-hidden="true"
                          width={20}
                          height={20}
                          className="h-5 w-5 shrink-0 object-contain"
                        />
                        <span className="min-w-0">
                          <span className="block truncate text-[13px] font-semibold">{meta.name}</span>
                          <span className="block truncate text-xs text-muted-foreground">{meta.sub}</span>
                        </span>
                      </button>
                    );
                  })}
                </div>
              </div>

              <div className="min-h-[96px]">
                {engine.requiresKey ? (
                  <div className="grid gap-4 sm:grid-cols-2">
                    <div className="min-w-0 space-y-1.5">
                      <Label htmlFor="start-voice-model" className="text-[13px] font-medium">{copy.voice.model}</Label>
                      <Input
                        id="start-voice-model"
                        className="h-11 w-full min-w-0 font-mono text-[13px]"
                        value={voiceModel}
                        autoComplete="off"
                        spellCheck={false}
                        maxLength={128}
                        placeholder={engineCopy.sub}
                        onChange={(event) => onVoiceModel(event.target.value)}
                      />
                    </div>
                    <div className="min-w-0 space-y-1.5">
                      <Label htmlFor="start-voice-key" className="text-[13px] font-medium">{copy.voice.apiKey}</Label>
                      <Input
                        id="start-voice-key"
                        className="h-11 w-full min-w-0 font-mono text-[13px]"
                        type="password"
                        autoComplete="new-password"
                        spellCheck={false}
                        maxLength={512}
                        value={voiceApiKey}
                        placeholder="sk-... / AIza..."
                        onChange={(event) => onVoiceKey(event.target.value)}
                      />
                      <p className="text-xs leading-relaxed text-muted-foreground">{wizard.voice.keyHint}</p>
                    </div>
                  </div>
                ) : (
                  <div className="space-y-1">
                    <span className="block text-[13px] font-medium">{localCopy.name}</span>
                    <p className="text-xs leading-relaxed text-muted-foreground">{localCopy.sub}</p>
                  </div>
                )}
              </div>
            </>
          )}

          <div className="min-h-5 space-y-1">
            {!storageReady ? (
              <p role="status" className="border-l-2 border-warning bg-warning-soft p-3 text-sm leading-relaxed">
                {copy.voice.storageMissing}
              </p>
            ) : null}
            {loading ? <p role="status" className="text-xs text-muted-foreground">{copy.voice.loading}</p> : null}
            {errorMessage ? <p role="alert" className="text-sm text-destructive">{errorMessage}</p> : null}
          </div>
        </div>
      ) : null}
    </section>
  );
}
