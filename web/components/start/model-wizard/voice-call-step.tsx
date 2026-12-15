'use client';

import { useMemo } from 'react';
import { RefreshCw } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { useT } from '@/lib/i18n/use-t';
import {
  LOCAL_CASCADE,
  NATIVE_VOICE,
  VOICE_ENGINES,
  orderVoiceCatalogModels,
  providerLogoSrc,
  voiceEngine,
  type NativeVoiceProviderId,
  type ProviderLogoId,
  type VoiceEngineId,
} from '@/lib/model/providers';
import { cn } from '@/lib/utils';
import { ModelCombobox } from './model-combobox';

export type VoiceArchitecture = 'speech_to_speech' | 'cascade';
export type VoiceCatalogState = 'idle' | 'loading' | 'ok' | 'empty' | 'error';

export type VoiceCallStepProps = {
  providerLabel: string;
  providerLogo: ProviderLogoId;
  nativeVoiceProvider: NativeVoiceProviderId | null;
  enabled: boolean;
  architecture: VoiceArchitecture;
  engineId: VoiceEngineId;
  voiceModel: string;
  voiceSpeaker: string;
  cascadeSttModel: string;
  cascadeTtsModel: string;
  voiceApiKey: string;
  voiceKeySaved: boolean;
  voiceKeyHint: string;
  storageReady: boolean;
  loading: boolean;
  errorMessage: string;
  voiceCatalogState?: VoiceCatalogState;
  fetchedVoiceModels?: readonly string[];
  voiceFetching?: boolean;
  onToggle: (enabled: boolean) => void;
  onArchitecture: (architecture: VoiceArchitecture) => void;
  onEngine: (engine: VoiceEngineId) => void;
  onVoiceModel: (value: string) => void;
  onVoiceSpeaker: (value: string) => void;
  onCascadeSttModel: (value: string) => void;
  onCascadeTtsModel: (value: string) => void;
  onVoiceKey: (value: string) => void;
  onOpenVoiceModelMenu?: () => void;
  onFetchVoiceCatalog?: () => void;
};

/**
 * Substep 2: the binary Voice Call choice and, when it is on, either the native
 * S2S/Cascade switch + model selectors (Step 1 provider speaks) or the five speech engines.
 *
 * WhatsApp voice notes remain a Settings feature. Every cloud engine asks for
 * a developer speech key (or inherits Step 1's matching vendor key on the server).
 */
export function VoiceCallStep({
  providerLabel,
  providerLogo,
  nativeVoiceProvider,
  enabled,
  architecture,
  engineId,
  voiceModel,
  voiceSpeaker,
  cascadeSttModel,
  cascadeTtsModel,
  voiceApiKey,
  voiceKeySaved,
  voiceKeyHint,
  storageReady,
  loading,
  errorMessage,
  voiceCatalogState = 'idle',
  fetchedVoiceModels = [],
  voiceFetching = false,
  onToggle,
  onArchitecture,
  onEngine,
  onVoiceModel,
  onVoiceSpeaker,
  onCascadeSttModel,
  onCascadeTtsModel,
  onVoiceKey,
  onOpenVoiceModelMenu,
  onFetchVoiceCatalog,
}: VoiceCallStepProps) {
  const { t } = useT();
  const copy = t.onboarding.start;
  const wizard = copy.modelWizard;
  const nativeSpec = nativeVoiceProvider ? NATIVE_VOICE[nativeVoiceProvider] : null;
  const engine = voiceEngine(engineId);
  const engineCopy = wizard.engines[engine.id];
  const localCopy = wizard.engines.local_whisper_kokoro;
  const catalogMessage = voiceCatalogState === 'ok'
    ? wizard.provider.fetchOk.replace('{n}', String(fetchedVoiceModels.length))
    : voiceCatalogState === 'empty'
      ? wizard.provider.fetchEmpty
      : '';
  const nativeS2sModels = useMemo(
    () => (nativeSpec ? orderVoiceCatalogModels(fetchedVoiceModels, nativeSpec.models, 'realtime') : []),
    [fetchedVoiceModels, nativeSpec],
  );
  const cascadeSttModels = useMemo(() => {
    if (!nativeSpec) return [];
    if (nativeSpec.cascade.sttProviderId === 'bundled_whisper') return nativeSpec.cascade.sttModels;
    return orderVoiceCatalogModels(fetchedVoiceModels, nativeSpec.cascade.sttModels, 'stt');
  }, [fetchedVoiceModels, nativeSpec]);
  const cascadeTtsModels = useMemo(() => {
    if (!nativeSpec) return [];
    if (nativeSpec.cascade.ttsProviderId === 'bundled_kokoro') return nativeSpec.cascade.ttsModels;
    return orderVoiceCatalogModels(fetchedVoiceModels, nativeSpec.cascade.ttsModels, 'tts');
  }, [fetchedVoiceModels, nativeSpec]);
  const externalEngineModels = useMemo(() => {
    const role = engine.architecture === 'speech_to_speech' ? 'realtime' : 'tts';
    return orderVoiceCatalogModels(fetchedVoiceModels, engine.models, role);
  }, [engine.architecture, engine.models, fetchedVoiceModels]);
  const cascadeFetchOnTts = Boolean(nativeSpec && nativeSpec.cascade.ttsProviderId !== 'bundled_kokoro');
  const cascadeFetchOnStt = Boolean(nativeSpec && !cascadeFetchOnTts && nativeSpec.cascade.sttProviderId !== 'bundled_whisper');

  return (
    <section className="space-y-5" aria-label={wizard.substeps.voice}>
      <div className="space-y-1.5">
        <p className="text-[13px] font-medium">{wizard.voice.choiceLabel}</p>
        <p className="rounded-[var(--radius-control)] border border-border bg-secondary px-3 py-2 text-xs leading-relaxed text-muted-foreground" data-testid="voice-calls-unavailable">
          {wizard.voice.callsUnavailableNote}
        </p>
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
          {nativeSpec ? (
            <>
              <div className="flex items-center gap-2 rounded-[var(--radius-control)] border border-accent-border bg-accent px-3 py-2.5 text-sm">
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
                    variant={architecture === 'speech_to_speech' ? 'default' : 'outline'}
                    aria-pressed={architecture === 'speech_to_speech'}
                    className="h-10 px-4"
                    onClick={() => onArchitecture('speech_to_speech')}
                  >
                    {wizard.voice.s2s}
                  </Button>
                  <Button
                    type="button"
                    variant={architecture === 'cascade' ? 'default' : 'outline'}
                    aria-pressed={architecture === 'cascade'}
                    className="h-10 px-4"
                    onClick={() => onArchitecture('cascade')}
                  >
                    {wizard.voice.cascade}
                  </Button>
                </div>
              </div>

              <div className="min-h-[96px]">
                {architecture === 'speech_to_speech' ? (
                  <div className="grid gap-4 sm:grid-cols-2">
                    <VoiceModelField
                      id="start-voice-model"
                      label={wizard.voice.modelLabel}
                      value={voiceModel}
                      options={nativeS2sModels}
                      placeholder={nativeSpec.defaultModel}
                      searchPlaceholder={wizard.provider.modelSearchPlaceholder}
                      useCustomTemplate={wizard.provider.modelUseCustom}
                      fetchShort={wizard.provider.fetchShort}
                      fetchingLabel={wizard.provider.fetching}
                      fetching={voiceFetching}
                      catalogMessage={catalogMessage}
                      canFetch
                      onChange={onVoiceModel}
                      onOpenMenu={onOpenVoiceModelMenu}
                      onFetch={onFetchVoiceCatalog}
                    />
                    <VoiceModelField
                      id="start-voice-speaker"
                      label={wizard.voice.voiceLabel}
                      value={voiceSpeaker}
                      options={nativeSpec.voices}
                      placeholder={nativeSpec.defaultVoice}
                      searchPlaceholder={wizard.provider.modelSearchPlaceholder}
                      useCustomTemplate={wizard.provider.modelUseCustom}
                      fetchShort={wizard.provider.fetchShort}
                      fetchingLabel={wizard.provider.fetching}
                      onChange={onVoiceSpeaker}
                    />
                  </div>
                ) : (
                  <div className="grid gap-4 sm:grid-cols-2">
                    <VoiceModelField
                      id="start-voice-stt-model"
                      label={wizard.voice.sttModelLabel}
                      value={cascadeSttModel}
                      options={cascadeSttModels}
                      placeholder={nativeSpec.cascade.sttDefaultModel}
                      searchPlaceholder={wizard.provider.modelSearchPlaceholder}
                      useCustomTemplate={wizard.provider.modelUseCustom}
                      fetchShort={wizard.provider.fetchShort}
                      fetchingLabel={wizard.provider.fetching}
                      fetching={nativeSpec.cascade.sttProviderId !== 'bundled_whisper' ? voiceFetching : false}
                      catalogMessage={cascadeFetchOnStt ? catalogMessage : ''}
                      canFetch={cascadeFetchOnStt}
                      onChange={onCascadeSttModel}
                      onOpenMenu={nativeSpec.cascade.sttProviderId !== 'bundled_whisper' ? onOpenVoiceModelMenu : undefined}
                      onFetch={cascadeFetchOnStt ? onFetchVoiceCatalog : undefined}
                    />
                    <VoiceModelField
                      id="start-voice-tts-model"
                      label={wizard.voice.ttsModelLabel}
                      value={cascadeTtsModel}
                      options={cascadeTtsModels}
                      placeholder={nativeSpec.cascade.ttsDefaultModel}
                      searchPlaceholder={wizard.provider.modelSearchPlaceholder}
                      useCustomTemplate={wizard.provider.modelUseCustom}
                      fetchShort={wizard.provider.fetchShort}
                      fetchingLabel={wizard.provider.fetching}
                      fetching={cascadeFetchOnTts ? voiceFetching : false}
                      catalogMessage={cascadeFetchOnTts ? catalogMessage : ''}
                      canFetch={cascadeFetchOnTts}
                      onChange={onCascadeTtsModel}
                      onOpenMenu={cascadeFetchOnTts ? onOpenVoiceModelMenu : undefined}
                      onFetch={cascadeFetchOnTts ? onFetchVoiceCatalog : undefined}
                    />
                  </div>
                )}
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
                    <VoiceModelField
                      id="start-voice-model"
                      label={wizard.voice.modelLabel}
                      value={voiceModel}
                      options={externalEngineModels}
                      placeholder={engine.defaultModel}
                      searchPlaceholder={wizard.provider.modelSearchPlaceholder}
                      useCustomTemplate={wizard.provider.modelUseCustom}
                      fetchShort={wizard.provider.fetchShort}
                      fetchingLabel={wizard.provider.fetching}
                      fetching={voiceFetching}
                      catalogMessage={catalogMessage}
                      canFetch
                      onChange={onVoiceModel}
                      onOpenMenu={onOpenVoiceModelMenu}
                      onFetch={onFetchVoiceCatalog}
                    />
                    <div className="min-w-0 space-y-1.5">
                      <div className="flex min-h-5 items-center justify-between gap-2">
                        <Label htmlFor="start-voice-key" className="text-[13px] font-medium">{copy.voice.apiKey}</Label>
                      </div>
                      <Input
                        id="start-voice-key"
                        className="h-10 w-full min-w-0 font-mono text-[13px]"
                        type="password"
                        autoComplete="new-password"
                        spellCheck={false}
                        maxLength={512}
                        value={voiceApiKey}
                        placeholder={voiceKeySaved ? (voiceKeyHint || copy.voice.keySaved) : 'sk-... / AIza...'}
                        onChange={(event) => onVoiceKey(event.target.value)}
                      />
                      <p className="text-xs leading-relaxed text-muted-foreground">
                        {voiceKeySaved ? copy.voice.keySaved : wizard.voice.keyHint}
                      </p>
                    </div>
                  </div>
                ) : (
                  <div className="space-y-1">
                    <span className="block text-[13px] font-medium">{localCopy.name}</span>
                    <p className="font-mono text-xs text-muted-foreground">
                      {LOCAL_CASCADE.sttModel} · {LOCAL_CASCADE.ttsModel}
                    </p>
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

type VoiceModelFieldProps = {
  id: string;
  label: string;
  value: string;
  options: readonly string[];
  placeholder: string;
  searchPlaceholder: string;
  useCustomTemplate: string;
  fetchShort: string;
  fetchingLabel: string;
  fetching?: boolean;
  catalogMessage?: string;
  canFetch?: boolean;
  onChange: (value: string) => void;
  onOpenMenu?: () => void;
  onFetch?: () => void;
};

/** Combobox + optional live catalog refresh button for one speech leg. */
function VoiceModelField({
  id,
  label,
  value,
  options,
  placeholder,
  searchPlaceholder,
  useCustomTemplate,
  fetchShort,
  fetchingLabel,
  fetching = false,
  catalogMessage = '',
  canFetch = false,
  onChange,
  onOpenMenu,
  onFetch,
}: VoiceModelFieldProps) {
  return (
    <div className="min-w-0 space-y-1.5">
      <div className="flex min-h-5 flex-wrap items-center justify-between gap-2">
        <Label htmlFor={id} className="text-[13px] font-medium">{label}</Label>
        {catalogMessage ? (
          <span className="text-xs text-muted-foreground tabular-nums">{catalogMessage}</span>
        ) : null}
      </div>
      <div className="flex items-center gap-2">
        <ModelCombobox
          id={id}
          value={value}
          options={options}
          ariaLabel={label}
          placeholder={placeholder}
          searchPlaceholder={searchPlaceholder}
          useCustomTemplate={useCustomTemplate}
          fetching={fetching}
          fetchingLabel={fetchingLabel}
          onChange={onChange}
          onOpenMenu={onOpenMenu}
        />
        {canFetch ? (
          <Button
            type="button"
            variant="outline"
            className="h-10 shrink-0 px-3"
            loading={fetching}
            disabled={fetching}
            onClick={onFetch}
          >
            <RefreshCw size={14} aria-hidden />
            <span>{fetchShort}</span>
          </Button>
        ) : null}
      </div>
    </div>
  );
}
