'use client';

import { useEffect, useRef, useState } from 'react';
import Link from 'next/link';
import { useQueryClient } from '@tanstack/react-query';
import { Check } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { useT } from '@/lib/i18n/use-t';
import {
  NATIVE_VOICE,
  LOCAL_CASCADE,
  providerDestination,
  providerGroup,
  supportsNativeVoice,
  voiceEngine,
  type NativeVoiceProviderId,
  type ProviderDestination,
  type ProviderDestinationId,
  type ProviderGroupId,
  type VoiceEngineId,
} from '@/lib/model/providers';
import {
  errorCodeFrom,
  errorField,
  fetchModelCatalog,
  isModelReady,
  saveModelSetup,
  testModelSetup,
  type ModelErrorCode,
  type ModelSelection,
  type ModelStatus,
} from '@/lib/model/setup';
import { MODEL_STATUS_QUERY_KEY, useModelStatus } from '@/lib/model/use-model-status';
import {
  fetchVoiceStatus,
  saveVoiceCall,
  type VoiceCallPayload,
  type VoiceStatus,
} from '@/lib/model/voice';
import { cn } from '@/lib/utils';
import { ProviderStep } from './provider-step';
import { VoiceCallStep, type VoiceArchitecture } from './voice-call-step';
import { McpConnectStep } from './mcp-connect-step';

type Substep = 1 | 2 | 3;
type CatalogState = 'idle' | 'loading' | 'ok' | 'empty' | 'error';
type TestState = 'idle' | 'testing' | 'ok' | 'error';

export type StartModelWizardProps = {
  /** Skip reaches the WhatsApp step without claiming AI is ready. */
  onSkip: () => void | Promise<void>;
  /** Finish saves what was asked for and continues to the WhatsApp step. */
  onFinish: () => void | Promise<void>;
};

/**
 * Step 3 of the first-run wizard as one card with three substeps:
 * provider → Voice Call → MCP.
 *
 * The substeps stay mounted so a half-typed key or a freshly minted token is
 * not lost when the person goes back to revise an earlier answer. The API key
 * lives in component state for the one request and is cleared after a save; it
 * is never written to storage, a URL or a cookie.
 */
export function StartModelWizard({ onSkip, onFinish }: StartModelWizardProps) {
  const { t } = useT();
  const copy = t.onboarding.start;
  const wizard = copy.modelWizard;
  const queryClient = useQueryClient();
  const statusQuery = useModelStatus();
  const status = statusQuery.data ?? null;
  const operatorManaged = Boolean(status?.operator_managed);

  const [substep, setSubstep] = useState<Substep>(1);
  const [groupId, setGroupId] = useState<ProviderGroupId>('openai');
  const [destinationId, setDestinationId] = useState<ProviderDestinationId>('openai');
  const [model, setModel] = useState('gpt-4o-mini');
  const [baseUrl, setBaseUrl] = useState('');
  const [apiKey, setApiKey] = useState('');
  const [showKey, setShowKey] = useState(false);
  const [catalogState, setCatalogState] = useState<CatalogState>('idle');
  const [fetchedModels, setFetchedModels] = useState<string[]>([]);
  const [testState, setTestState] = useState<TestState>('idle');
  const [testMessage, setTestMessage] = useState('');
  const [errorCode, setErrorCode] = useState<ModelErrorCode | 'unknown' | null>(null);
  const [providerSaving, setProviderSaving] = useState(false);
  const [finishing, setFinishing] = useState(false);

  const [voiceEnabled, setVoiceEnabled] = useState(true);
  const [voiceEverEnabled, setVoiceEverEnabled] = useState(false);
  const [voiceArchitecture, setVoiceArchitecture] = useState<VoiceArchitecture>('speech_to_speech');
  const [voiceEngineId, setVoiceEngineId] = useState<VoiceEngineId>('local_whisper_kokoro');
  const [voiceModel, setVoiceModel] = useState(NATIVE_VOICE.openai.defaultModel);
  const [voiceSpeaker, setVoiceSpeaker] = useState(NATIVE_VOICE.openai.defaultVoice);
  const [cascadeSttModel, setCascadeSttModel] = useState(NATIVE_VOICE.openai.cascade.sttDefaultModel);
  const [cascadeTtsModel, setCascadeTtsModel] = useState(NATIVE_VOICE.openai.cascade.ttsDefaultModel);
  const [voiceApiKey, setVoiceApiKey] = useState('');
  const [voiceStatus, setVoiceStatus] = useState<VoiceStatus | null>(null);
  const [voiceLoading, setVoiceLoading] = useState(false);
  const [voiceSaving, setVoiceSaving] = useState(false);
  const [voiceError, setVoiceError] = useState('');
  const [voiceCatalogState, setVoiceCatalogState] = useState<CatalogState>('idle');
  const [fetchedVoiceModels, setFetchedVoiceModels] = useState<string[]>([]);
  const [voiceDirty, setVoiceDirty] = useState(false);
  const [voiceSavedOnce, setVoiceSavedOnce] = useState(false);

  const group = providerGroup(groupId);
  const destination = providerDestination(destinationId) ?? group.destinations[0];
  const nativeVoice = supportsNativeVoice(destination.id);
  const nativeVoiceProvider: NativeVoiceProviderId | null = nativeVoice
    ? (destination.id as NativeVoiceProviderId)
    : null;
  const savedKeyForSelection = Boolean(status?.key_saved && status.provider_id === destination.id);
  const selectedEngine = voiceEngine(voiceEngineId);
  const fallbackVoiceKeySaved = Boolean(
    voiceStatus?.voice_call
    && ((selectedEngine.architecture === 'speech_to_speech'
      && voiceStatus.voice_call.realtime.provider_id === selectedEngine.providerId
      && voiceStatus.voice_call.realtime.key_saved)
      || (selectedEngine.architecture === 'cascade'
        && voiceStatus.voice_call.cascade.tts_provider_id === selectedEngine.providerId
        && voiceStatus.voice_call.cascade.tts_key_saved)),
  );
  const fallbackVoiceKeyHint = selectedEngine.architecture === 'speech_to_speech'
    ? (voiceStatus?.voice_call.realtime.key_hint ?? '')
    : (voiceStatus?.voice_call.cascade.tts_key_hint ?? '');
  const fieldError = errorCode ? errorField(errorCode) : null;
  const errorMessage = errorCode ? modelMessage(errorCode, copy) : '';
  const busy = providerSaving || voiceSaving || finishing;
  const voiceReady = voiceStatus ? voiceStatus.storage_ready : true;
  const shouldSaveVoice = voiceEnabled || voiceEverEnabled;

  // Seed the form from the saved model once, so an install that already has a
  // verified model opens on that provider instead of an empty OpenAI key.
  const seeded = useRef(false);
  useEffect(() => {
    if (!status || seeded.current) return;
    seeded.current = true;
    const saved = providerDestination(status.provider_id);
    if (!saved) return;
    setGroupId(saved.group);
    setDestinationId(saved.id);
    setModel(status.configured_model || status.model || saved.defaultModel);
    // A saved custom URL is not part of `/status`; never guess it back in.
    setBaseUrl('');
    if (supportsNativeVoice(saved.id)) {
      const nativeSpec = NATIVE_VOICE[saved.id as NativeVoiceProviderId];
      setVoiceArchitecture('speech_to_speech');
      setVoiceModel(nativeSpec.defaultModel);
      setVoiceSpeaker(nativeSpec.defaultVoice);
      setCascadeSttModel(nativeSpec.cascade.sttDefaultModel);
      setCascadeTtsModel(nativeSpec.cascade.ttsDefaultModel);
    }
    setVoiceDirty(true);
  }, [status]);

  // Voice presets and storage readiness are read once, when the person first
  // reaches substep 2. A failed read keeps the documented fallback list.
  const voiceLoaded = useRef(false);
  useEffect(() => {
    if (substep !== 2 || voiceLoaded.current) return;
    voiceLoaded.current = true;
    let cancelled = false;
    setVoiceLoading(true);
    fetchVoiceStatus()
      .then((result) => {
        if (cancelled) return;
        setVoiceStatus(result);
        const call = result.voice_call;
        if (call?.configured) {
          setVoiceEnabled(call.voice_call_enabled || call.whatsapp_call_enabled);
          setVoiceArchitecture(call.architecture);
          if (call.architecture === 'speech_to_speech' && call.realtime.model) {
            setVoiceModel(call.realtime.model);
            if (call.realtime.voice) setVoiceSpeaker(call.realtime.voice);
          } else if (call.architecture === 'cascade') {
            if (call.cascade.stt_model) setCascadeSttModel(call.cascade.stt_model);
            if (call.cascade.tts_model) {
              setCascadeTtsModel(call.cascade.tts_model);
              if (call.cascade.tts_provider_id === 'minimax_tts') {
                setVoiceEngineId('minimax_tts');
                setVoiceModel(call.cascade.tts_model);
              }
            }
          }
          setVoiceSavedOnce(true);
          setVoiceDirty(false);
        }
      })
      .catch(() => { if (!cancelled) setVoiceStatus(null); })
      .finally(() => { if (!cancelled) setVoiceLoading(false); });
    return () => { cancelled = true; };
  }, [substep]);

  function focusField(field: 'key' | 'model' | 'url' | 'form') {
    if (field === 'key') document.getElementById('start-provider-key')?.focus();
    if (field === 'model') document.getElementById('start-provider-model')?.focus();
    if (field === 'url') document.getElementById('start-provider-url')?.focus();
  }

  function fail(code: ModelErrorCode | 'unknown') {
    setErrorCode(code);
    focusField(errorField(code));
  }

  function selection(): ModelSelection | null {
    if (!model.trim()) {
      fail('invalid_model');
      return null;
    }
    if (destination.requiresKey && !apiKey && !savedKeyForSelection) {
      fail('key_required');
      return null;
    }
    if (destination.isCustom && !baseUrl.trim()) {
      fail('invalid_base_url');
      return null;
    }
    const body: ModelSelection = { provider_id: destination.id, model: model.trim() };
    if (destination.requiresKey && apiKey) body.api_key = apiKey;
    if (destination.isCustom) body.base_url = baseUrl.trim();
    return body;
  }

  function resetDestination(next: ProviderDestination) {
    setModel(next.defaultModel);
    setBaseUrl(next.isCustom ? next.endpoint : '');
    setApiKey('');
    setShowKey(false);
    setCatalogState('idle');
    setFetchedModels([]);
    setVoiceCatalogState('idle');
    setFetchedVoiceModels([]);
    setTestState('idle');
    setTestMessage('');
    setErrorCode(null);
    if (supportsNativeVoice(next.id)) {
      const nativeSpec = NATIVE_VOICE[next.id as NativeVoiceProviderId];
      setVoiceArchitecture('speech_to_speech');
      setVoiceModel(nativeSpec.defaultModel);
      setVoiceSpeaker(nativeSpec.defaultVoice);
      setCascadeSttModel(nativeSpec.cascade.sttDefaultModel);
      setCascadeTtsModel(nativeSpec.cascade.ttsDefaultModel);
    } else {
      const engine = voiceEngine(voiceEngineId);
      setVoiceModel(engine.defaultModel);
      setVoiceSpeaker(engine.defaultVoice);
    }
    setVoiceDirty(true);
  }

  function pickGroup(id: ProviderGroupId) {
    const next = providerGroup(id);
    setGroupId(id);
    setDestinationId(next.destinations[0].id);
    resetDestination(next.destinations[0]);
  }

  function pickDestination(id: ProviderDestinationId) {
    const next = providerDestination(id);
    if (!next) return;
    setDestinationId(id);
    resetDestination(next);
  }

  function changeModel(value: string) {
    setModel(value);
    setTestState('idle');
    setTestMessage('');
    setErrorCode(null);
  }

  function changeBaseUrl(value: string) {
    setBaseUrl(value);
    setFetchedModels([]);
    setCatalogState('idle');
    setTestState('idle');
    setTestMessage('');
    setErrorCode(null);
  }

  function changeApiKey(value: string) {
    setApiKey(value);
    setFetchedModels([]);
    setCatalogState('idle');
    setFetchedVoiceModels([]);
    setVoiceCatalogState('idle');
    setTestState('idle');
    setTestMessage('');
    setErrorCode(null);
  }

  async function fetchCatalog({ silent = false }: { silent?: boolean } = {}) {
    if (destination.isCustom && !baseUrl.trim()) {
      if (!silent) fail('invalid_base_url');
      return;
    }
    if (destination.requiresKey && !apiKey.trim() && !savedKeyForSelection) {
      if (!silent) fail('key_required');
      return;
    }
    setCatalogState('loading');
    if (!silent) setErrorCode(null);
    try {
      const trimmedKey = apiKey.trim();
      const result = await fetchModelCatalog({
        provider_id: destination.id,
        ...(trimmedKey ? { api_key: trimmedKey } : {}),
        ...(destination.isCustom ? { base_url: baseUrl.trim() } : {}),
      });
      const models = Array.isArray(result.models)
        ? result.models.filter((entry): entry is string => typeof entry === 'string' && entry.trim().length > 0)
        : [];
      if (result.ok && models.length > 0) {
        setFetchedModels(models);
        setCatalogState('ok');
        if (!model.trim() || (destination.isCustom && !models.includes(model.trim()))) {
          setModel(models[0]);
        }
      } else if (result.ok) {
        setFetchedModels([]);
        setCatalogState('empty');
      } else {
        setCatalogState('error');
        if (!silent) {
          setTestState('error');
          setTestMessage(messageForState(result.state, copy));
        }
      }
    } catch (error) {
      const code = errorCodeFrom(error);
      setCatalogState('error');
      if (!silent) {
        setErrorCode(code);
        const field = errorField(code);
        if (field === 'url') focusField('url');
        if (field === 'key') focusField('key');
      }
    }
  }

  function handleOpenModelMenu() {
    if (operatorManaged || catalogState !== 'idle') return;
    if (destination.isCustom && !baseUrl.trim()) return;
    if (destination.requiresKey && !apiKey.trim() && !savedKeyForSelection) return;
    void fetchCatalog({ silent: true });
  }

  function voiceCatalogTarget(): {
    providerId: string;
    explicitKey: string;
    hasSavedKey: boolean;
  } | null {
    if (nativeVoiceProvider) {
      const nativeSpec = NATIVE_VOICE[nativeVoiceProvider];
      const providerId = voiceArchitecture === 'speech_to_speech'
        ? nativeSpec.providerId
        : nativeSpec.cascade.ttsProviderId !== 'bundled_kokoro'
          ? nativeSpec.cascade.ttsProviderId
          : nativeSpec.cascade.sttProviderId;
      return {
        providerId,
        explicitKey: apiKey.trim(),
        hasSavedKey: savedKeyForSelection,
      };
    }
    const engine = voiceEngine(voiceEngineId);
    if (!engine.requiresKey) return null;
    return {
      providerId: engine.providerId,
      explicitKey: voiceApiKey.trim(),
      hasSavedKey: fallbackVoiceKeySaved,
    };
  }

  async function fetchVoiceCatalog({
    silent = false,
    allowSaved = false,
  }: { silent?: boolean; allowSaved?: boolean } = {}) {
    const target = voiceCatalogTarget();
    if (!target) return;
    if (!target.explicitKey && !target.hasSavedKey && !allowSaved) {
      if (!silent) setVoiceError(copy.modelErrorKeyRequired);
      return;
    }
    setVoiceCatalogState('loading');
    if (!silent) setVoiceError('');
    try {
      const result = await fetchModelCatalog({
        provider_id: target.providerId,
        ...(target.explicitKey ? { api_key: target.explicitKey } : {}),
      });
      const models = Array.isArray(result.models)
        ? result.models.filter((entry): entry is string => typeof entry === 'string' && entry.trim().length > 0)
        : [];
      if (result.ok && models.length > 0) {
        setFetchedVoiceModels(models);
        setVoiceCatalogState('ok');
      } else if (result.ok) {
        setFetchedVoiceModels([]);
        setVoiceCatalogState('empty');
      } else {
        setVoiceCatalogState('error');
        if (!silent) setVoiceError(messageForState(result.state, copy));
      }
    } catch (error) {
      const code = errorCodeFrom(error);
      setVoiceCatalogState('error');
      if (!silent) setVoiceError(modelMessage(code, copy));
    }
  }

  function handleOpenVoiceModelMenu() {
    if (voiceCatalogState !== 'idle') return;
    void fetchVoiceCatalog({ silent: true });
  }

  function openSubstep(next: Substep, { savedNow = false }: { savedNow?: boolean } = {}) {
    setSubstep(next);
    if (next === 2 && voiceCatalogState === 'idle') {
      void fetchVoiceCatalog({ silent: true, allowSaved: savedNow });
    }
  }

  async function testProvider() {
    const body = selection();
    if (!body) return;
    setTestState('testing');
    setTestMessage('');
    setErrorCode(null);
    try {
      const result = await testModelSetup(body);
      if (isModelReady(result)) {
        setTestState('ok');
        setTestMessage(copy.modelTestOk);
      } else {
        setTestState('error');
        setTestMessage(messageForState(result.state, copy));
      }
    } catch (error) {
      const code = errorCodeFrom(error);
      setTestState('error');
      setTestMessage(`${copy.modelTestFailed} ${modelMessage(code, copy)}`);
      setErrorCode(code);
    }
  }

  function unchangedSaved(): boolean {
    return Boolean(
      status?.state === 'verified'
      && status.provider_id === destination.id
      && (status.configured_model === model.trim() || status.model === model.trim())
      && !apiKey
      && (!destination.isCustom || !baseUrl.trim()),
    );
  }

  async function ensureProviderSaved(): Promise<boolean> {
    if (operatorManaged) return true;
    if (unchangedSaved()) return true;
    const body = selection();
    if (!body) return false;
    setProviderSaving(true);
    setErrorCode(null);
    try {
      const result = await saveModelSetup(body);
      queryClient.setQueryData(MODEL_STATUS_QUERY_KEY, result as ModelStatus);
      setApiKey('');
      if (isModelReady(result)) {
        setTestState('ok');
        setTestMessage(copy.modelTestOk);
      }
      return true;
    } catch (error) {
      const code = errorCodeFrom(error);
      setErrorCode(code);
      focusField(errorField(code));
      return false;
    } finally {
      setProviderSaving(false);
    }
  }

  function buildVoicePayload(): VoiceCallPayload {
    const base = {
      role: 'voice_call' as const,
      whatsapp_call_enabled: voiceEnabled,
      voice_call_enabled: voiceEnabled,
    };
    const localCascade = {
      architecture: 'cascade' as const,
      llm_mode: 'use_chat_model' as const,
      stt_provider_id: LOCAL_CASCADE.sttProviderId,
      stt_model: LOCAL_CASCADE.sttModel,
      tts_provider_id: LOCAL_CASCADE.ttsProviderId,
      tts_model: LOCAL_CASCADE.ttsModel,
      tts_voice: LOCAL_CASCADE.ttsVoice,
    };
    if (!voiceEnabled) return { ...base, ...localCascade };
    if (nativeVoiceProvider) {
      const nativeSpec = NATIVE_VOICE[nativeVoiceProvider];
      if (voiceArchitecture === 'cascade') {
        return {
          ...base,
          architecture: 'cascade',
          llm_mode: 'use_chat_model',
          stt_provider_id: nativeSpec.cascade.sttProviderId,
          stt_model: cascadeSttModel.trim() || nativeSpec.cascade.sttDefaultModel,
          tts_provider_id: nativeSpec.cascade.ttsProviderId,
          tts_model: cascadeTtsModel.trim() || nativeSpec.cascade.ttsDefaultModel,
          tts_voice: nativeSpec.cascade.defaultVoice,
        };
      }
      return {
        ...base,
        architecture: 'speech_to_speech',
        llm_mode: 'use_chat_model',
        realtime_provider_id: nativeSpec.providerId,
        realtime_model: voiceModel.trim() || nativeSpec.defaultModel,
        realtime_voice: voiceSpeaker.trim() || nativeSpec.defaultVoice,
      };
    }
    const engine = voiceEngine(voiceEngineId);
    if (engine.id === 'local_whisper_kokoro') return { ...base, ...localCascade };
    if (engine.id === 'minimax_tts') {
      return {
        ...base,
        architecture: 'cascade',
        llm_mode: 'use_chat_model',
        stt_provider_id: LOCAL_CASCADE.sttProviderId,
        stt_model: LOCAL_CASCADE.sttModel,
        tts_provider_id: engine.providerId,
        tts_model: voiceModel.trim() || engine.defaultModel,
        tts_voice: engine.defaultVoice,
        ...(voiceApiKey ? { tts_api_key: voiceApiKey } : {}),
      };
    }
    return {
      ...base,
      architecture: 'speech_to_speech',
      llm_mode: 'use_chat_model',
      realtime_provider_id: engine.providerId,
      realtime_model: voiceModel.trim() || engine.defaultModel,
      realtime_voice: engine.defaultVoice,
      ...(voiceApiKey ? { realtime_api_key: voiceApiKey } : {}),
    };
  }

  async function ensureVoiceSaved(): Promise<boolean> {
    if (!shouldSaveVoice) return true;
    if (voiceSavedOnce && !voiceDirty) return true;
    setVoiceSaving(true);
    setVoiceError('');
    try {
      const result = await saveVoiceCall(buildVoicePayload());
      setVoiceStatus(result);
      setVoiceSavedOnce(true);
      setVoiceDirty(false);
      setVoiceApiKey('');
      if (voiceEnabled) setVoiceEverEnabled(true);
      return true;
    } catch (error) {
      const code = errorCodeFrom(error);
      setVoiceError(
        code === 'storage_unavailable'
          ? copy.voice.storageMissing
          : `${copy.voice.saveFailed} ${modelMessage(code, copy)}`,
      );
      return false;
    } finally {
      setVoiceSaving(false);
    }
  }

  async function handleNext() {
    if (busy) return;
    if (substep === 1) {
      if (await ensureProviderSaved()) openSubstep(2, { savedNow: true });
      return;
    }
    if (substep === 2) {
      if (await ensureVoiceSaved()) openSubstep(3);
      return;
    }
    if (!(await ensureProviderSaved())) {
      openSubstep(1);
      return;
    }
    if (!(await ensureVoiceSaved())) {
      openSubstep(2, { savedNow: true });
      return;
    }
    setFinishing(true);
    try {
      await onFinish();
    } finally {
      setFinishing(false);
    }
  }

  function toggleVoice(enabled: boolean) {
    setVoiceEnabled(enabled);
    if (enabled) setVoiceEverEnabled(true);
    setVoiceDirty(true);
    setVoiceError('');
  }

  function pickArchitecture(architecture: VoiceArchitecture) {
    setVoiceArchitecture(architecture);
    if (nativeVoiceProvider) {
      const nativeSpec = NATIVE_VOICE[nativeVoiceProvider];
      if (architecture === 'speech_to_speech') {
        setVoiceModel(nativeSpec.defaultModel);
        setVoiceSpeaker(nativeSpec.defaultVoice);
      } else {
        setCascadeSttModel(nativeSpec.cascade.sttDefaultModel);
        setCascadeTtsModel(nativeSpec.cascade.ttsDefaultModel);
        setVoiceSpeaker(nativeSpec.cascade.defaultVoice);
      }
      setFetchedVoiceModels([]);
      setVoiceCatalogState('idle');
    }
    setVoiceDirty(true);
    setVoiceError('');
  }

  function pickEngine(id: VoiceEngineId) {
    const nextEngine = voiceEngine(id);
    setVoiceEngineId(id);
    setVoiceModel(nextEngine.defaultModel);
    setVoiceSpeaker(nextEngine.defaultVoice);
    setFetchedVoiceModels([]);
    setVoiceCatalogState('idle');
    setVoiceDirty(true);
    setVoiceError('');
  }

  function changeVoiceModel(value: string) {
    setVoiceModel(value);
    setVoiceDirty(true);
    setVoiceError('');
  }

  function changeVoiceSpeaker(value: string) {
    setVoiceSpeaker(value);
    setVoiceDirty(true);
    setVoiceError('');
  }

  function changeCascadeSttModel(value: string) {
    setCascadeSttModel(value);
    setVoiceDirty(true);
    setVoiceError('');
  }

  function changeCascadeTtsModel(value: string) {
    setCascadeTtsModel(value);
    setVoiceDirty(true);
    setVoiceError('');
  }

  function changeVoiceKey(value: string) {
    setVoiceApiKey(value);
    setFetchedVoiceModels([]);
    setVoiceCatalogState('idle');
    setVoiceDirty(true);
    setVoiceError('');
  }

  if (statusQuery.isPending) {
    return (
      <div className="mx-auto w-full max-w-[840px] space-y-4">
        <p role="status" className="text-sm text-muted-foreground">{wizard.loading}</p>
        <Button type="button" variant="outline" className="min-h-11" onClick={() => void onSkip()}>
          {wizard.skip}
        </Button>
      </div>
    );
  }

  if (statusQuery.isError || !status) {
    return (
      <div className="mx-auto w-full max-w-[840px] space-y-4">
        <p role="alert" className="text-sm text-destructive">{wizard.loadFailed}</p>
        <div className="flex flex-wrap gap-2">
          <Button type="button" variant="outline" className="min-h-11" onClick={() => void statusQuery.refetch()}>
            {wizard.retry}
          </Button>
          <Button type="button" variant="outline" className="min-h-11" onClick={() => void onSkip()}>
            {wizard.skip}
          </Button>
        </div>
      </div>
    );
  }

  const steps: { number: Substep; label: string }[] = [
    { number: 1, label: wizard.substeps.provider },
    { number: 2, label: wizard.substeps.voice },
    { number: 3, label: wizard.substeps.mcp },
  ];

  const primaryLabel = substep === 1
    ? wizard.nextVoice
    : substep === 2
      ? wizard.nextMcp
      : wizard.finish;

  return (
    <div className="mx-auto w-full max-w-[840px] space-y-0">
      {operatorManaged ? (
        <div className="mb-4 flex flex-wrap items-center gap-x-3 gap-y-1.5 rounded-[var(--radius-control)] border border-border bg-muted/40 px-3 py-2.5">
          <span className="inline-flex shrink-0 items-center rounded-full border border-border bg-card px-2.5 py-0.5 text-xs font-medium text-muted-foreground">
            {wizard.operatorBadge}
          </span>
          <p className="min-w-0 text-xs leading-relaxed text-muted-foreground">{wizard.operatorLead}</p>
        </div>
      ) : null}

      <nav aria-label={wizard.substepsLabel} className="border-b border-border">
        <ol className="grid gap-1 sm:grid-cols-3 sm:gap-2">
          {steps.map((step) => {
            const active = substep === step.number;
            const done = substep > step.number;
            return (
              <li key={step.number} className="min-w-0">
                <button
                  type="button"
                  aria-current={active ? 'step' : undefined}
                  onClick={() => openSubstep(step.number)}
                  className={cn(
                    'flex min-h-11 w-full items-center gap-2 border-b-2 px-1 py-2.5 text-left text-[13px] font-medium transition-colors',
                    'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2',
                    'active:opacity-80',
                    active ? 'border-primary text-foreground' : 'border-transparent text-muted-foreground hover:text-foreground',
                  )}
                >
                  <span className={cn(
                    'inline-flex h-5 w-5 shrink-0 items-center justify-center rounded-full border font-mono text-[11px] tabular-nums',
                    active && 'border-primary bg-primary text-primary-foreground',
                    !active && done && 'border-accent-border bg-accent text-primary',
                    !active && !done && 'border-input text-muted-foreground',
                  )}>
                    {done ? <Check size={12} aria-hidden /> : step.number}
                  </span>
                  <span className="min-w-0 truncate">{step.label}</span>
                </button>
              </li>
            );
          })}
        </ol>
      </nav>

      <div className="pt-6 sm:min-h-[476px]">
        <div className={substep === 1 ? 'block' : 'hidden'}>
          <ProviderStep
            groupId={groupId}
            destinationId={destination.id}
            model={model}
            baseUrl={baseUrl}
            apiKey={apiKey}
            showKey={showKey}
            savedKeyForSelection={savedKeyForSelection}
            keyHint={status.key_hint}
            operatorManaged={operatorManaged}
            catalogState={catalogState}
            fetchedModels={fetchedModels}
            testing={testState === 'testing'}
            fetching={catalogState === 'loading'}
            testState={testState}
            testMessage={testMessage}
            errorMessage={errorMessage}
            fieldError={fieldError}
            disabled={busy}
            onPickGroup={pickGroup}
            onPickDestination={pickDestination}
            onModel={changeModel}
            onBaseUrl={changeBaseUrl}
            onApiKey={changeApiKey}
            onToggleKey={() => setShowKey((value) => !value)}
            onOpenModelMenu={handleOpenModelMenu}
            onFetchCatalog={() => void fetchCatalog()}
            onTest={() => void testProvider()}
          />
        </div>

        <div className={substep === 2 ? 'block' : 'hidden'}>
          <VoiceCallStep
            providerLabel={wizard.providers[group.id].name}
            providerLogo={group.logo}
            nativeVoiceProvider={nativeVoiceProvider}
            enabled={voiceEnabled}
            architecture={voiceArchitecture}
            engineId={voiceEngineId}
            voiceModel={voiceModel}
            voiceSpeaker={voiceSpeaker}
            cascadeSttModel={cascadeSttModel}
            cascadeTtsModel={cascadeTtsModel}
            voiceApiKey={voiceApiKey}
            voiceKeySaved={fallbackVoiceKeySaved}
            voiceKeyHint={fallbackVoiceKeyHint}
            storageReady={voiceReady}
            loading={voiceLoading}
            errorMessage={voiceError}
            voiceCatalogState={voiceCatalogState}
            fetchedVoiceModels={fetchedVoiceModels}
            voiceFetching={voiceCatalogState === 'loading'}
            onToggle={toggleVoice}
            onArchitecture={pickArchitecture}
            onEngine={pickEngine}
            onVoiceModel={changeVoiceModel}
            onVoiceSpeaker={changeVoiceSpeaker}
            onCascadeSttModel={changeCascadeSttModel}
            onCascadeTtsModel={changeCascadeTtsModel}
            onVoiceKey={changeVoiceKey}
            onOpenVoiceModelMenu={handleOpenVoiceModelMenu}
            onFetchVoiceCatalog={() => void fetchVoiceCatalog()}
          />
        </div>

        <div className={substep === 3 ? 'block' : 'hidden'}>
          <McpConnectStep
            providerId={destination.id}
            providerLabel={wizard.providers[group.id].name}
            active={substep === 3}
          />
        </div>
      </div>

      <footer className="mt-6 flex flex-wrap items-center justify-between gap-3 border-t border-border pt-5">
        {substep === 1 ? (
          <Button asChild variant="ghost" className="h-10 px-3">
            <Link href="/start/template">{wizard.backTemplate}</Link>
          </Button>
        ) : (
          <Button
            type="button"
            variant="ghost"
            className="h-10 px-3"
            disabled={busy}
            onClick={() => setSubstep((value) => (value === 3 ? 2 : 1))}
          >
            {wizard.backStep.replace('{n}', String(substep - 1))}
          </Button>
        )}
        <div className="flex flex-wrap items-center gap-2">
          <Button type="button" variant="outline" className="h-10 px-4" disabled={finishing} onClick={() => void onSkip()}>
            {wizard.skip}
          </Button>
          <Button type="button" className="h-10 px-4" loading={providerSaving || voiceSaving || finishing} disabled={busy} onClick={() => void handleNext()}>
            {primaryLabel}
          </Button>
        </div>
      </footer>
    </div>
  );
}

type StartCopy = ReturnType<typeof useT>['t']['onboarding']['start'];

function modelMessage(code: ModelErrorCode | 'unknown', copy: StartCopy): string {
  switch (code) {
    case 'invalid_key':
    case 'invalid_key_format':
      return copy.modelErrorInvalidKey;
    case 'key_required':
      return copy.modelErrorKeyRequired;
    case 'invalid_model':
    case 'model_missing':
      return copy.modelErrorModel;
    case 'invalid_base_url':
      return copy.modelWizard.provider.fetchFailed;
    case 'catalog_unsupported':
      return copy.modelWizard.provider.fetchEmpty;
    case 'unreachable':
    case 'loading':
      return copy.modelErrorUnreachable;
    case 'operator_managed':
      return copy.modelErrorOperator;
    case 'storage_unavailable':
      return copy.modelErrorStorage;
    case 'rate_limited':
      return copy.modelErrorRateLimited;
    default:
      return copy.modelError;
  }
}

function messageForState(state: string, copy: StartCopy): string {
  switch (state) {
    case 'invalid_key':
      return copy.modelErrorInvalidKey;
    case 'model_missing':
      return copy.modelErrorModel;
    case 'unreachable':
    case 'loading':
      return copy.modelErrorUnreachable;
    case 'not_configured':
      return copy.modelStateNotConfigured;
    default:
      return copy.modelTestOk;
  }
}
