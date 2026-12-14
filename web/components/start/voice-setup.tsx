'use client';

import { useEffect, useState, type FormEvent } from 'react';
import { ChevronDown } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select';
import { Switch } from '@/components/ui/switch';
import { useT } from '@/lib/i18n/use-t';
import {
  fetchVoiceStatus,
  findSpeechPreset,
  isCallTransportReady,
  saveVoiceCall,
  saveVoiceNote,
  voiceNoteState,
  voicePresetLabel,
  withVoicePresetFallback,
  type VoiceCallPayload,
  type VoiceNotePayload,
  type VoiceStatus,
} from '@/lib/model/voice';
import { cn } from '@/lib/utils';

type LlmMode = 'use_chat_model' | 'custom';
type Architecture = 'cascade' | 'speech_to_speech';

/** DESIGN.md §5 clean underline trigger, shared by both voice sub-tabs. */
const TAB_TRIGGER_CLASS = [
  'inline-flex items-center gap-2 whitespace-nowrap border-b-2 px-3 py-2.5 text-sm font-medium transition-colors',
  'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2',
  'active:opacity-80 disabled:pointer-events-none disabled:opacity-50',
].join(' ');

type NotesForm = {
  enabled: boolean;
  stt: string;
  sttModel: string;
  sttKey: string;
  tts: string;
  ttsModel: string;
  ttsVoice: string;
  ttsKey: string;
  llmMode: LlmMode;
  llmProvider: string;
  llmModel: string;
  llmKey: string;
};

type CallsForm = {
  whatsapp: boolean;
  web: boolean;
  architecture: Architecture;
  realtimeProvider: string;
  realtimeModel: string;
  realtimeVoice: string;
  realtimeKey: string;
  llmMode: LlmMode;
  llmProvider: string;
  llmModel: string;
  llmKey: string;
  stt: string;
  sttModel: string;
  sttKey: string;
  tts: string;
  ttsModel: string;
  ttsVoice: string;
  ttsKey: string;
};

function firstPreset(presets: VoiceStatus['presets']['stt']): string {
  return presets[0]?.id ?? '';
}

function defaultsFor(status: VoiceStatus): NotesForm {
  const stt = findSpeechPreset(status.presets.stt, status.voice_note.stt.provider_id) ?? status.presets.stt[0];
  const tts = findSpeechPreset(status.presets.tts, status.voice_note.tts.provider_id) ?? status.presets.tts[0];
  return {
    enabled: status.voice_note.active || status.voice_note.configured,
    stt: stt?.id ?? '',
    sttModel: status.voice_note.stt.model || stt?.default_model || '',
    sttKey: '',
    tts: tts?.id ?? '',
    ttsModel: status.voice_note.tts.model || tts?.default_model || '',
    ttsVoice: status.voice_note.tts.voice || tts?.default_voice || '',
    ttsKey: '',
    llmMode: status.voice_note.llm_mode === 'custom' ? 'custom' : 'use_chat_model',
    llmProvider: status.voice_note.llm_provider_id || firstPreset(status.presets.llm),
    llmModel: status.voice_note.llm_model || status.presets.llm[0]?.default_model || '',
    llmKey: '',
  };
}

function callDefaultsFor(status: VoiceStatus): CallsForm {
  const realtime = findSpeechPreset(status.presets.realtime, status.voice_call.realtime.provider_id)
    ?? status.presets.realtime[0];
  const stt = findSpeechPreset(status.presets.stt, status.voice_call.cascade.stt_provider_id)
    ?? status.presets.stt[0];
  const tts = findSpeechPreset(status.presets.tts, status.voice_call.cascade.tts_provider_id)
    ?? status.presets.tts[0];
  return {
    whatsapp: status.voice_call.whatsapp_call_enabled,
    web: status.voice_call.voice_call_enabled,
    architecture: status.voice_call.architecture === 'speech_to_speech' ? 'speech_to_speech' : 'cascade',
    realtimeProvider: realtime?.id ?? '',
    realtimeModel: status.voice_call.realtime.model || realtime?.default_model || '',
    realtimeVoice: status.voice_call.realtime.voice || realtime?.default_voice || '',
    realtimeKey: '',
    llmMode: status.voice_call.cascade.llm_mode === 'custom' ? 'custom' : 'use_chat_model',
    llmProvider: status.voice_call.cascade.llm_provider_id || firstPreset(status.presets.llm),
    llmModel: status.voice_call.cascade.llm_model || status.presets.llm[0]?.default_model || '',
    llmKey: '',
    stt: stt?.id ?? '',
    sttModel: status.voice_call.cascade.stt_model || stt?.default_model || '',
    sttKey: '',
    tts: tts?.id ?? '',
    ttsModel: status.voice_call.cascade.tts_model || tts?.default_model || '',
    ttsVoice: status.voice_call.cascade.tts_voice || tts?.default_voice || '',
    ttsKey: '',
  };
}

function pillTone(tone: 'success' | 'warning' | 'neutral'): string {
  if (tone === 'success') {
    return 'border-[hsl(var(--success-border))] bg-[hsl(var(--success-soft))] text-[hsl(var(--success))]';
  }
  if (tone === 'warning') {
    return 'border-[hsl(var(--warning)/0.45)] bg-[hsl(var(--warning-soft))] text-[hsl(var(--warning))]';
  }
  return 'border-border bg-muted text-muted-foreground';
}

/**
 * Stage 3 voice credentials: WhatsApp voice notes and voice calls.
 *
 * The section is interactive but honest: it saves encrypted credentials through
 * `/api/model/voice/*`, shows whether each role is configured, and states that
 * live call media stays off while the server reports `transport_ready: false`.
 * Keys live in component state for the one request only; nothing is written to
 * localStorage, sessionStorage, a URL or a cookie.
 *
 * The section is fail-open: when the status read is unavailable it renders the
 * documented bundled presets and a retry, so the step never disappears.
 */
export function VoiceSetup({ defaultOpen = false }: { defaultOpen?: boolean } = {}) {
  const { t } = useT();
  const copy = t.onboarding.start.voice;
  const initial = withVoicePresetFallback(null);
  const [status, setStatus] = useState<VoiceStatus>(initial);
  const [loading, setLoading] = useState(true);
  const [loadFailed, setLoadFailed] = useState(false);
  const [notes, setNotes] = useState<NotesForm>(() => defaultsFor(initial));
  const [calls, setCalls] = useState<CallsForm>(() => callDefaultsFor(initial));
  const [savingNotes, setSavingNotes] = useState(false);
  const [savingCalls, setSavingCalls] = useState(false);
  const [notesSaved, setNotesSaved] = useState(false);
  const [callsSaved, setCallsSaved] = useState(false);
  const [notesError, setNotesError] = useState('');
  const [callsError, setCallsError] = useState('');
  // Both credential forms stay mounted; a switch only hides the inactive one so
  // a half-typed key or an unsaved provider choice is never thrown away.
  const [activeTab, setActiveTab] = useState<'notes' | 'calls'>('notes');

  async function load() {
    setLoading(true);
    setLoadFailed(false);
    try {
      const next = withVoicePresetFallback(await fetchVoiceStatus());
      setStatus(next);
      setNotes(defaultsFor(next));
      setCalls(callDefaultsFor(next));
    } catch {
      setLoadFailed(true);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    let cancelled = false;
    void (async () => {
      try {
        const next = withVoicePresetFallback(await fetchVoiceStatus());
        if (cancelled) return;
        setStatus(next);
        setNotes(defaultsFor(next));
        setCalls(callDefaultsFor(next));
      } catch {
        if (!cancelled) setLoadFailed(true);
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => { cancelled = true; };
  }, []);

  const sttPreset = findSpeechPreset(status.presets.stt, notes.stt);
  const ttsPreset = findSpeechPreset(status.presets.tts, notes.tts);
  const realtimePreset = findSpeechPreset(status.presets.realtime, calls.realtimeProvider);
  const callSttPreset = findSpeechPreset(status.presets.stt, calls.stt);
  const callTtsPreset = findSpeechPreset(status.presets.tts, calls.tts);
  const notesState = voiceNoteState(status.voice_note);
  const transportReady = isCallTransportReady(status.voice_call);
  const callsConfigured = status.voice_call.configured;

  function pickStt(id: string) {
    const preset = findSpeechPreset(status.presets.stt, id);
    setNotes((previous) => ({
      ...previous,
      stt: id,
      sttModel: preset?.default_model || previous.sttModel,
      sttKey: '',
    }));
    setNotesSaved(false);
  }

  function pickTts(id: string) {
    const preset = findSpeechPreset(status.presets.tts, id);
    setNotes((previous) => ({
      ...previous,
      tts: id,
      ttsModel: preset?.default_model || previous.ttsModel,
      ttsVoice: preset?.default_voice || previous.ttsVoice,
      ttsKey: '',
    }));
    setNotesSaved(false);
  }

  function pickRealtime(id: string) {
    const preset = findSpeechPreset(status.presets.realtime, id);
    setCalls((previous) => ({
      ...previous,
      realtimeProvider: id,
      realtimeModel: preset?.default_model || previous.realtimeModel,
      realtimeVoice: preset?.default_voice || previous.realtimeVoice,
      realtimeKey: '',
    }));
    setCallsSaved(false);
  }

  function pickCallStt(id: string) {
    const preset = findSpeechPreset(status.presets.stt, id);
    setCalls((previous) => ({
      ...previous,
      stt: id,
      sttModel: preset?.default_model || previous.sttModel,
      sttKey: '',
    }));
    setCallsSaved(false);
  }

  function pickCallTts(id: string) {
    const preset = findSpeechPreset(status.presets.tts, id);
    setCalls((previous) => ({
      ...previous,
      tts: id,
      ttsModel: preset?.default_model || previous.ttsModel,
      ttsVoice: preset?.default_voice || previous.ttsVoice,
      ttsKey: '',
    }));
    setCallsSaved(false);
  }

  async function submitNotes(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (savingNotes) return;
    setNotesError('');
    setNotesSaved(false);
    const payload: VoiceNotePayload = {
      role: 'voice_note',
      voice_note_enabled: notes.enabled,
      stt_provider_id: notes.stt,
      stt_model: notes.sttModel.trim(),
      ...(notes.sttKey ? { stt_api_key: notes.sttKey } : {}),
      tts_provider_id: notes.tts,
      tts_model: notes.ttsModel.trim(),
      ...(notes.ttsVoice.trim() ? { tts_voice: notes.ttsVoice.trim() } : {}),
      ...(notes.ttsKey ? { tts_api_key: notes.ttsKey } : {}),
      llm_mode: notes.llmMode,
      ...(notes.llmMode === 'custom' ? {
        llm_provider_id: notes.llmProvider,
        llm_model: notes.llmModel.trim(),
        ...(notes.llmKey ? { llm_api_key: notes.llmKey } : {}),
      } : {}),
    };
    setSavingNotes(true);
    try {
      const next = withVoicePresetFallback(await saveVoiceNote(payload));
      setStatus(next);
      setNotes(defaultsFor(next));
      setCalls(callDefaultsFor(next));
      setNotesSaved(true);
    } catch {
      setNotesError(copy.saveFailed);
    } finally {
      setSavingNotes(false);
    }
  }

  async function submitCalls(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (savingCalls) return;
    setCallsError('');
    setCallsSaved(false);
    const realtime = calls.architecture === 'speech_to_speech';
    const payload: VoiceCallPayload = {
      role: 'voice_call',
      architecture: calls.architecture,
      whatsapp_call_enabled: calls.whatsapp,
      voice_call_enabled: calls.web,
      ...(realtime ? {
        realtime_provider_id: calls.realtimeProvider,
        realtime_model: calls.realtimeModel.trim(),
        ...(calls.realtimeVoice.trim() ? { realtime_voice: calls.realtimeVoice.trim() } : {}),
        ...(calls.realtimeKey ? { realtime_api_key: calls.realtimeKey } : {}),
      } : {
        llm_mode: calls.llmMode,
        ...(calls.llmMode === 'custom' ? {
          llm_provider_id: calls.llmProvider,
          llm_model: calls.llmModel.trim(),
          ...(calls.llmKey ? { llm_api_key: calls.llmKey } : {}),
        } : {}),
        stt_provider_id: calls.stt,
        stt_model: calls.sttModel.trim(),
        ...(calls.sttKey ? { stt_api_key: calls.sttKey } : {}),
        tts_provider_id: calls.tts,
        tts_model: calls.ttsModel.trim(),
        ...(calls.ttsVoice.trim() ? { tts_voice: calls.ttsVoice.trim() } : {}),
        ...(calls.ttsKey ? { tts_api_key: calls.ttsKey } : {}),
      }),
    };
    setSavingCalls(true);
    try {
      const next = withVoicePresetFallback(await saveVoiceCall(payload));
      setStatus(next);
      setNotes(defaultsFor(next));
      setCalls(callDefaultsFor(next));
      setCallsSaved(true);
    } catch {
      setCallsError(copy.saveFailed);
    } finally {
      setSavingCalls(false);
    }
  }

  const saveDisabled = !status.storage_ready;

  return (
    <details open={defaultOpen || undefined} data-testid="voice-setup" className={cn('group', !defaultOpen && 'border-t border-border pt-4')}>
      {defaultOpen ? (
        <summary className="ml-auto flex w-fit min-h-11 list-none cursor-pointer items-center justify-end gap-1.5 rounded-[var(--radius-control)] text-muted-foreground hover:text-foreground active:opacity-80 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 [&::-webkit-details-marker]:hidden">
          <span className="sr-only">{copy.title}</span>
          <ChevronDown size={16} aria-hidden className="transition-transform group-open:rotate-180 motion-reduce:transition-none" />
        </summary>
      ) : (
        <summary className="inline-flex min-h-11 cursor-pointer items-center gap-1.5 text-sm font-medium text-primary hover:underline active:opacity-80 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary">
          <span id="voice-setup-title">{copy.title}</span>
          <ChevronDown size={14} aria-hidden className="transition-transform group-open:rotate-180 motion-reduce:transition-none" />
        </summary>
      )}

      <div className={defaultOpen ? 'space-y-4' : 'mt-3 space-y-5'}>
        {loading ? <p role="status" className="text-sm text-muted-foreground">{copy.loading}</p> : null}
        {loadFailed ? (
          <div className="space-y-2">
            <p role="alert" className="text-sm text-muted-foreground">{copy.loadFailed}</p>
            <Button type="button" variant="outline" className="min-h-11 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 active:opacity-80 disabled:opacity-50" onClick={() => void load()}>
              {copy.retry}
            </Button>
          </div>
        ) : null}
        {!status.storage_ready ? (
          <p role="status" className={cn('rounded-[var(--radius-control)] border px-3 py-2 text-sm', pillTone('warning'))}>
            {copy.storageMissing}
          </p>
        ) : null}

        <div role="tablist" aria-label={copy.title} className="flex items-center gap-2 overflow-x-auto border-b border-border">
          <button
            type="button"
            role="tab"
            id="voice-tab-notes"
            aria-selected={activeTab === 'notes'}
            aria-controls="voice-panel-notes"
            onClick={() => setActiveTab('notes')}
            className={cn(
              TAB_TRIGGER_CLASS,
              activeTab === 'notes'
                ? 'border-primary text-foreground'
                : 'border-transparent text-muted-foreground hover:text-foreground',
            )}
          >
            <span>{copy.notesTitle}</span>
            <span className={cn('inline-flex items-center rounded-full border px-2 py-0.5 text-xs font-medium', pillTone(
              notesState === 'active' ? 'success' : 'neutral',
            ))}>
              {notesState === 'active' ? copy.active : notesState === 'ready' ? copy.ready : copy.off}
            </span>
          </button>
          <button
            type="button"
            role="tab"
            id="voice-tab-calls"
            aria-selected={activeTab === 'calls'}
            aria-controls="voice-panel-calls"
            onClick={() => setActiveTab('calls')}
            className={cn(
              TAB_TRIGGER_CLASS,
              activeTab === 'calls'
                ? 'border-primary text-foreground'
                : 'border-transparent text-muted-foreground hover:text-foreground',
            )}
          >
            <span>{copy.callsTitle}</span>
            <span className={cn('inline-flex items-center rounded-full border px-2 py-0.5 text-xs font-medium', pillTone(
              transportReady ? 'success' : 'neutral',
            ))}>
              {transportReady ? copy.ready : copy.off}
            </span>
          </button>
        </div>

        <form
          role="tabpanel"
          id="voice-panel-notes"
          aria-labelledby="voice-tab-notes"
          className={cn('space-y-4 pt-4', activeTab !== 'notes' && 'hidden')}
          noValidate
          onSubmit={(event) => void submitNotes(event)}
        >
          <div className="flex items-center justify-between gap-3">
            <Label htmlFor="voice-notes-enabled" className="text-sm font-medium">{copy.notesToggle}</Label>
            <Switch
              id="voice-notes-enabled"
              checked={notes.enabled}
              disabled={savingNotes}
              onCheckedChange={(checked) => { setNotes((previous) => ({ ...previous, enabled: checked })); setNotesSaved(false); }}
            />
          </div>

          <div className="grid gap-5 md:grid-cols-2">
            <div className="min-w-0 space-y-2.5">
              <Label htmlFor="voice-notes-stt" className="text-[13px] font-medium">{copy.stt}</Label>
              <Select value={notes.stt} onValueChange={pickStt} disabled={savingNotes}>
                <SelectTrigger id="voice-notes-stt" className="h-11 w-full min-w-0">
                  <SelectValue placeholder={copy.select} />
                </SelectTrigger>
                <SelectContent>
                  {status.presets.stt.map((preset) => (
                    <SelectItem key={preset.id} value={preset.id}>{voicePresetLabel(preset.id)}</SelectItem>
                  ))}
                </SelectContent>
              </Select>
              <Input
                aria-label={`${copy.stt} ${copy.model}`}
                className="h-11 w-full min-w-0 font-mono text-[13px]"
                value={notes.sttModel}
                maxLength={128}
                spellCheck={false}
                autoComplete="off"
                onChange={(event) => { setNotes((previous) => ({ ...previous, sttModel: event.target.value })); setNotesSaved(false); }}
              />
              {sttPreset?.requires_key ? (
                <Input
                  aria-label={`${copy.stt} ${copy.apiKey}`}
                  className="h-11 w-full min-w-0 font-mono text-[13px]"
                  type="password"
                  autoComplete="new-password"
                  spellCheck={false}
                  maxLength={512}
                  value={notes.sttKey}
                  placeholder={status.voice_note.stt.key_saved ? copy.keySaved : ''}
                  onChange={(event) => { setNotes((previous) => ({ ...previous, sttKey: event.target.value })); setNotesSaved(false); }}
                />
              ) : null}
            </div>

            <div className="min-w-0 space-y-2.5">
              <Label htmlFor="voice-notes-tts" className="text-[13px] font-medium">{copy.tts}</Label>
              <Select value={notes.tts} onValueChange={pickTts} disabled={savingNotes}>
                <SelectTrigger id="voice-notes-tts" className="h-11 w-full min-w-0">
                  <SelectValue placeholder={copy.select} />
                </SelectTrigger>
                <SelectContent>
                  {status.presets.tts.map((preset) => (
                    <SelectItem key={preset.id} value={preset.id}>{voicePresetLabel(preset.id)}</SelectItem>
                  ))}
                </SelectContent>
              </Select>
              <Input
                aria-label={`${copy.tts} ${copy.model}`}
                className="h-11 w-full min-w-0 font-mono text-[13px]"
                value={notes.ttsModel}
                maxLength={128}
                spellCheck={false}
                autoComplete="off"
                onChange={(event) => { setNotes((previous) => ({ ...previous, ttsModel: event.target.value })); setNotesSaved(false); }}
              />
              <Input
                aria-label={`${copy.tts} ${copy.voiceLabel}`}
                className="h-11 w-full min-w-0"
                value={notes.ttsVoice}
                maxLength={64}
                spellCheck={false}
                autoComplete="off"
                onChange={(event) => { setNotes((previous) => ({ ...previous, ttsVoice: event.target.value })); setNotesSaved(false); }}
              />
              {ttsPreset?.requires_key ? (
                <Input
                  aria-label={`${copy.tts} ${copy.apiKey}`}
                  className="h-11 w-full min-w-0 font-mono text-[13px]"
                  type="password"
                  autoComplete="new-password"
                  spellCheck={false}
                  maxLength={512}
                  value={notes.ttsKey}
                  placeholder={status.voice_note.tts.key_saved ? copy.keySaved : ''}
                  onChange={(event) => { setNotes((previous) => ({ ...previous, ttsKey: event.target.value })); setNotesSaved(false); }}
                />
              ) : null}
            </div>
          </div>

          <div className="space-y-1.5">
            <Label htmlFor="voice-notes-llm" className="text-sm font-medium">{copy.llm}</Label>
            <Select
              value={notes.llmMode}
              onValueChange={(value) => { setNotes((previous) => ({ ...previous, llmMode: value as LlmMode })); setNotesSaved(false); }}
              disabled={savingNotes}
            >
              <SelectTrigger id="voice-notes-llm" className="h-11">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="use_chat_model">{copy.chatModel}</SelectItem>
                <SelectItem value="custom">{copy.custom}</SelectItem>
              </SelectContent>
            </Select>
            {notes.llmMode === 'custom' ? (
              <div className="grid gap-2 sm:grid-cols-2">
                <Select
                  value={notes.llmProvider}
                  onValueChange={(value) => {
                    const preset = findSpeechPreset(status.presets.llm, value);
                    setNotes((previous) => ({
                      ...previous,
                      llmProvider: value,
                      llmModel: preset?.default_model || previous.llmModel,
                      llmKey: '',
                    }));
                    setNotesSaved(false);
                  }}
                  disabled={savingNotes}
                >
                  <SelectTrigger aria-label={copy.provider} className="h-11">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    {status.presets.llm.map((preset) => (
                      <SelectItem key={preset.id} value={preset.id}>{voicePresetLabel(preset.id)}</SelectItem>
                    ))}
                  </SelectContent>
                </Select>
                <Input
                  aria-label={copy.model}
                  className="h-11 font-mono text-[13px]"
                  value={notes.llmModel}
                  maxLength={128}
                  spellCheck={false}
                  autoComplete="off"
                  onChange={(event) => { setNotes((previous) => ({ ...previous, llmModel: event.target.value })); setNotesSaved(false); }}
                />
                <Input
                  aria-label={copy.apiKey}
                  className="h-11 font-mono text-[13px] sm:col-span-2"
                  type="password"
                  autoComplete="new-password"
                  spellCheck={false}
                  maxLength={512}
                  value={notes.llmKey}
                  placeholder={status.voice_note.llm_key_saved ? copy.keySaved : ''}
                  onChange={(event) => { setNotes((previous) => ({ ...previous, llmKey: event.target.value })); setNotesSaved(false); }}
                />
              </div>
            ) : null}
          </div>

          {notesError ? <p role="alert" className="text-sm text-destructive">{notesError}</p> : null}
          {notesSaved ? <p role="status" className="text-sm text-[hsl(var(--success))]">{copy.saved}</p> : null}
          <Button type="submit" variant="outline" className="min-h-11 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 active:opacity-80 disabled:opacity-50" loading={savingNotes} disabled={savingNotes || saveDisabled || !notes.stt || !notes.tts}>
            {savingNotes ? copy.saving : copy.saveNotes}
          </Button>
        </form>

        <form
          role="tabpanel"
          id="voice-panel-calls"
          aria-labelledby="voice-tab-calls"
          className={cn('space-y-4 pt-4', activeTab !== 'calls' && 'hidden')}
          noValidate
          onSubmit={(event) => void submitCalls(event)}
        >
          <div className="grid gap-2 sm:grid-cols-2">
            <div className="flex items-center justify-between gap-3">
              <Label htmlFor="voice-call-wa" className="text-sm">{copy.whatsappCall}</Label>
              <Switch
                id="voice-call-wa"
                checked={calls.whatsapp}
                disabled={savingCalls}
                onCheckedChange={(checked) => { setCalls((previous) => ({ ...previous, whatsapp: checked })); setCallsSaved(false); }}
              />
            </div>
            <div className="flex items-center justify-between gap-3">
              <Label htmlFor="voice-call-web" className="text-sm">{copy.webCall}</Label>
              <Switch
                id="voice-call-web"
                checked={calls.web}
                disabled={savingCalls}
                onCheckedChange={(checked) => { setCalls((previous) => ({ ...previous, web: checked })); setCallsSaved(false); }}
              />
            </div>
          </div>

          <fieldset className="space-y-2" disabled={savingCalls}>
            <legend className="text-sm font-medium">{copy.architecture}</legend>
            <div className="grid gap-2.5 sm:grid-cols-2">
              <label className={cn(
                'vn-start-choice flex min-w-0 cursor-pointer items-start gap-2 rounded-[var(--radius-control)] border p-3',
                'has-[:focus-visible]:outline-none has-[:focus-visible]:ring-2 has-[:focus-visible]:ring-ring has-[:focus-visible]:ring-offset-2',
                'active:scale-[0.99] has-[:disabled]:opacity-50',
                calls.architecture === 'cascade' ? 'border-primary bg-accent' : 'border-border bg-card hover:bg-secondary',
              )}>
                <input
                  type="radio"
                  name="voice-architecture"
                  className="sr-only"
                  checked={calls.architecture === 'cascade'}
                  onChange={() => { setCalls((previous) => ({ ...previous, architecture: 'cascade' })); setCallsSaved(false); }}
                />
                <span className="min-w-0 text-sm font-medium">{copy.cascade}</span>
              </label>
              <label className={cn(
                'vn-start-choice flex min-w-0 cursor-pointer items-start gap-2 rounded-[var(--radius-control)] border p-3',
                'has-[:focus-visible]:outline-none has-[:focus-visible]:ring-2 has-[:focus-visible]:ring-ring has-[:focus-visible]:ring-offset-2',
                'active:scale-[0.99] has-[:disabled]:opacity-50',
                calls.architecture === 'speech_to_speech' ? 'border-primary bg-accent' : 'border-border bg-card hover:bg-secondary',
              )}>
                <input
                  type="radio"
                  name="voice-architecture"
                  className="sr-only"
                  checked={calls.architecture === 'speech_to_speech'}
                  onChange={() => { setCalls((previous) => ({ ...previous, architecture: 'speech_to_speech' })); setCallsSaved(false); }}
                />
                <span className="min-w-0 text-sm font-medium">{copy.speechToSpeech}</span>
              </label>
            </div>
          </fieldset>

          {calls.architecture === 'speech_to_speech' ? (
            <div className="grid gap-4 sm:grid-cols-2">
              <div className="space-y-1.5">
                <Label htmlFor="voice-call-realtime" className="text-sm font-medium">{copy.provider}</Label>
                <Select value={calls.realtimeProvider} onValueChange={pickRealtime} disabled={savingCalls}>
                  <SelectTrigger id="voice-call-realtime" className="h-11">
                    <SelectValue placeholder={copy.select} />
                  </SelectTrigger>
                  <SelectContent>
                    {status.presets.realtime.map((preset) => (
                      <SelectItem key={preset.id} value={preset.id}>{voicePresetLabel(preset.id)}</SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="voice-call-realtime-model" className="text-sm font-medium">{copy.model}</Label>
                <Input
                  id="voice-call-realtime-model"
                  className="h-11 font-mono text-[13px]"
                  value={calls.realtimeModel}
                  maxLength={128}
                  spellCheck={false}
                  autoComplete="off"
                  onChange={(event) => { setCalls((previous) => ({ ...previous, realtimeModel: event.target.value })); setCallsSaved(false); }}
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="voice-call-realtime-voice" className="text-sm font-medium">{copy.voiceLabel}</Label>
                <Input
                  id="voice-call-realtime-voice"
                  className="h-11"
                  value={calls.realtimeVoice}
                  maxLength={64}
                  spellCheck={false}
                  autoComplete="off"
                  onChange={(event) => { setCalls((previous) => ({ ...previous, realtimeVoice: event.target.value })); setCallsSaved(false); }}
                />
              </div>
              {realtimePreset?.requires_key ? (
                <div className="space-y-1.5">
                  <Label htmlFor="voice-call-realtime-key" className="text-sm font-medium">{copy.apiKey}</Label>
                  <Input
                    id="voice-call-realtime-key"
                    className="h-11 font-mono text-[13px]"
                    type="password"
                    autoComplete="new-password"
                    spellCheck={false}
                    maxLength={512}
                    value={calls.realtimeKey}
                    placeholder={status.voice_call.realtime.key_saved ? copy.keySaved : ''}
                    onChange={(event) => { setCalls((previous) => ({ ...previous, realtimeKey: event.target.value })); setCallsSaved(false); }}
                  />
                </div>
              ) : null}
            </div>
          ) : (
            <div className="space-y-4">
              <div className="space-y-1.5">
                <Label htmlFor="voice-call-llm" className="text-sm font-medium">{copy.llm}</Label>
                <Select
                  value={calls.llmMode}
                  onValueChange={(value) => { setCalls((previous) => ({ ...previous, llmMode: value as LlmMode })); setCallsSaved(false); }}
                  disabled={savingCalls}
                >
                  <SelectTrigger id="voice-call-llm" className="h-11">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="use_chat_model">{copy.chatModel}</SelectItem>
                    <SelectItem value="custom">{copy.custom}</SelectItem>
                  </SelectContent>
                </Select>
                {calls.llmMode === 'custom' ? (
                  <div className="grid gap-2 sm:grid-cols-2">
                    <Select
                      value={calls.llmProvider}
                      onValueChange={(value) => {
                        const preset = findSpeechPreset(status.presets.llm, value);
                        setCalls((previous) => ({
                          ...previous,
                          llmProvider: value,
                          llmModel: preset?.default_model || previous.llmModel,
                          llmKey: '',
                        }));
                        setCallsSaved(false);
                      }}
                      disabled={savingCalls}
                    >
                      <SelectTrigger aria-label={copy.provider} className="h-11">
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent>
                        {status.presets.llm.map((preset) => (
                          <SelectItem key={preset.id} value={preset.id}>{voicePresetLabel(preset.id)}</SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                    <Input
                      aria-label={copy.model}
                      className="h-11 font-mono text-[13px]"
                      value={calls.llmModel}
                      maxLength={128}
                      spellCheck={false}
                      autoComplete="off"
                      onChange={(event) => { setCalls((previous) => ({ ...previous, llmModel: event.target.value })); setCallsSaved(false); }}
                    />
                    <Input
                      aria-label={copy.apiKey}
                      className="h-11 font-mono text-[13px] sm:col-span-2"
                      type="password"
                      autoComplete="new-password"
                      spellCheck={false}
                      maxLength={512}
                      value={calls.llmKey}
                      placeholder={status.voice_call.cascade.llm_key_saved ? copy.keySaved : ''}
                      onChange={(event) => { setCalls((previous) => ({ ...previous, llmKey: event.target.value })); setCallsSaved(false); }}
                    />
                  </div>
                ) : null}
              </div>

              <div className="grid gap-5 md:grid-cols-2">
                <div className="min-w-0 space-y-2.5">
                  <Label htmlFor="voice-call-stt" className="text-[13px] font-medium">{copy.stt}</Label>
                  <Select value={calls.stt} onValueChange={pickCallStt} disabled={savingCalls}>
                    <SelectTrigger id="voice-call-stt" className="h-11 w-full min-w-0">
                      <SelectValue placeholder={copy.select} />
                    </SelectTrigger>
                    <SelectContent>
                      {status.presets.stt.map((preset) => (
                        <SelectItem key={preset.id} value={preset.id}>{voicePresetLabel(preset.id)}</SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                  <Input
                    aria-label={`${copy.stt} ${copy.model}`}
                    className="h-11 w-full min-w-0 font-mono text-[13px]"
                    value={calls.sttModel}
                    maxLength={128}
                    spellCheck={false}
                    autoComplete="off"
                    onChange={(event) => { setCalls((previous) => ({ ...previous, sttModel: event.target.value })); setCallsSaved(false); }}
                  />
                  {callSttPreset?.requires_key ? (
                    <Input
                      aria-label={`${copy.stt} ${copy.apiKey}`}
                      className="h-11 w-full min-w-0 font-mono text-[13px]"
                      type="password"
                      autoComplete="new-password"
                      spellCheck={false}
                      maxLength={512}
                      value={calls.sttKey}
                      placeholder={status.voice_call.cascade.stt_key_saved ? copy.keySaved : ''}
                      onChange={(event) => { setCalls((previous) => ({ ...previous, sttKey: event.target.value })); setCallsSaved(false); }}
                    />
                  ) : null}
                </div>

                <div className="min-w-0 space-y-2.5">
                  <Label htmlFor="voice-call-tts" className="text-[13px] font-medium">{copy.tts}</Label>
                  <Select value={calls.tts} onValueChange={pickCallTts} disabled={savingCalls}>
                    <SelectTrigger id="voice-call-tts" className="h-11 w-full min-w-0">
                      <SelectValue placeholder={copy.select} />
                    </SelectTrigger>
                    <SelectContent>
                      {status.presets.tts.map((preset) => (
                        <SelectItem key={preset.id} value={preset.id}>{voicePresetLabel(preset.id)}</SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                  <Input
                    aria-label={`${copy.tts} ${copy.model}`}
                    className="h-11 w-full min-w-0 font-mono text-[13px]"
                    value={calls.ttsModel}
                    maxLength={128}
                    spellCheck={false}
                    autoComplete="off"
                    onChange={(event) => { setCalls((previous) => ({ ...previous, ttsModel: event.target.value })); setCallsSaved(false); }}
                  />
                  <Input
                    aria-label={`${copy.tts} ${copy.voiceLabel}`}
                    className="h-11 w-full min-w-0"
                    value={calls.ttsVoice}
                    maxLength={64}
                    spellCheck={false}
                    autoComplete="off"
                    onChange={(event) => { setCalls((previous) => ({ ...previous, ttsVoice: event.target.value })); setCallsSaved(false); }}
                  />
                  {callTtsPreset?.requires_key ? (
                    <Input
                      aria-label={`${copy.tts} ${copy.apiKey}`}
                      className="h-11 w-full min-w-0 font-mono text-[13px]"
                      type="password"
                      autoComplete="new-password"
                      spellCheck={false}
                      maxLength={512}
                      value={calls.ttsKey}
                      placeholder={status.voice_call.cascade.tts_key_saved ? copy.keySaved : ''}
                      onChange={(event) => { setCalls((previous) => ({ ...previous, ttsKey: event.target.value })); setCallsSaved(false); }}
                    />
                  ) : null}
                </div>
              </div>
            </div>
          )}

          {!transportReady ? (
            <p
              role="status"
              data-testid="voice-call-transport"
              className={cn('rounded-[var(--radius-card)] border px-3 py-2 text-sm', pillTone(callsConfigured ? 'warning' : 'neutral'))}
            >
              {callsConfigured ? copy.transportPending : copy.transportOff}
            </p>
          ) : (
            <p role="status" className="text-sm text-[hsl(var(--success))]">{copy.transportReady}</p>
          )}
          {callsConfigured && !transportReady && status.voice_call.blocker ? (
            <p className="break-words font-mono text-xs text-muted-foreground">{status.voice_call.blocker}</p>
          ) : null}

          {callsError ? <p role="alert" className="text-sm text-destructive">{callsError}</p> : null}
          {callsSaved ? <p role="status" className="text-sm text-[hsl(var(--success))]">{copy.saved}</p> : null}
          <Button type="submit" variant="outline" className="min-h-11 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 active:opacity-80 disabled:opacity-50" loading={savingCalls} disabled={savingCalls || saveDisabled}>
            {savingCalls ? copy.saving : copy.saveCalls}
          </Button>
        </form>
      </div>
    </details>
  );
}
