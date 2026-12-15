'use client';

import { useEffect, useRef, useState, type FormEvent } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { ChevronDown, Cloud, MessageSquare, Server } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { useT } from '@/lib/i18n/use-t';
import { modelSourceLabel, modelStateLabel, modelTone } from '@/lib/model/labels';
import {
  errorCodeFrom,
  errorField,
  isModelReady,
  savablePresets,
  saveModelSetup,
  testModelSetup,
  type ModelErrorCode,
  type ModelPreset,
  type ModelStatus,
} from '@/lib/model/setup';
import { MODEL_STATUS_QUERY_KEY, useModelStatus } from '@/lib/model/use-model-status';
import { cn } from '@/lib/utils';

const providerIcons: Record<string, typeof Server> = {
  bundled_ollama: Server,
  openai: Cloud,
  anthropic: MessageSquare,
};

type Variant = 'onboarding' | 'settings';

type Props = {
  variant: Variant;
  /** `?edit=1` opens the form even when the current model is verified. */
  forceEdit?: boolean;
  onAdvance?: () => void | Promise<void>;
  onSaved?: (status: ModelStatus) => void;
  advancing?: boolean;
};

/**
 * The one AI-model form/controller used by first-run onboarding and Settings.
 *
 * It only sends the server-defined provider id, a bounded model id and an
 * optional key. The key lives in component state for the request, is cleared
 * after a save and never touches browser storage. Readiness is the existing
 * `/models` catalog probe, not an inference test.
 */
export function ModelSettingsForm({ variant, forceEdit = false, onAdvance, onSaved, advancing = false }: Props) {
  const { t, locale } = useT();
  const en = locale === 'en';
  const copy = t.onboarding.start;
  const queryClient = useQueryClient();
  const statusQuery = useModelStatus();
  const status = statusQuery.data ?? null;
  const loading = statusQuery.isPending;
  const loadFailed = statusQuery.isError;

  const [editing, setEditing] = useState(forceEdit);
  const [providerId, setProviderId] = useState('');
  const [model, setModel] = useState('');
  const [apiKey, setApiKey] = useState('');
  const [saving, setSaving] = useState(false);
  const [testing, setTesting] = useState(false);
  const [formError, setFormError] = useState<ModelErrorCode | 'unknown' | null>(null);
  const [testResult, setTestResult] = useState<{ tone: 'ok' | 'error'; text: string } | null>(null);
  const initialised = useRef(false);
  const formId = variant === 'onboarding' ? 'start-model-form' : 'settings-model-form';

  const presets = savablePresets(status);
  const operatorManaged = Boolean(status?.operator_managed);
  const verified = isModelReady(status);

  useEffect(() => {
    if (!status || initialised.current) return;
    const available = savablePresets(status);
    const preferred = available.find((preset) => preset.id === status.provider_id) ?? available[0];
    setProviderId(preferred?.id ?? '');
    setModel(status.configured_model || preferred?.default_model || '');
    initialised.current = true;
  }, [status]);

  const selected = presets.find((entry) => entry.id === providerId) ?? null;
  const selectedLabel = selected ? providerCopy(selected, copy).name : '';
  const savedKeyForSelection = Boolean(status?.key_saved && status.provider_id === selected?.id);
  const busy = saving || testing || advancing;
  const showForm = !operatorManaged
    && (variant === 'settings' || !verified || editing);
  const errorText = formError ? messageFor(formError, copy) : '';
  // The onboarding view drops the always-on model-name helper; Settings keeps
  // it. The input still points at the inline error whenever one is shown.
  const modelDescribedBy = [
    variant === 'settings' ? `${formId}-help` : null,
    formError && errorField(formError) === 'model' ? `${formId}-error` : null,
  ].filter(Boolean).join(' ') || undefined;
  const source = status ? modelSourceLabel(status.source, copy) : copy.modelSourceNone;
  const state = status ? modelStateLabel(status.state, copy) : copy.modelStateNotConfigured;
  const stateTone = modelTone(status?.state);

  function pickProvider(preset: ModelPreset) {
    const changed = preset.id !== providerId;
    setProviderId(preset.id);
    setFormError(null);
    setTestResult(null);
    if (changed || !model.trim()) {
      setModel(preset.default_model || '');
    }
  }

  function selection(): { provider_id: string; model: string; api_key?: string } | null {
    if (!selected) {
      setFormError('unknown_provider');
      return null;
    }
    if (!model.trim()) {
      setFormError('invalid_model');
      document.getElementById(`${formId}-name`)?.focus();
      return null;
    }
    if (selected.requires_key && !apiKey && !savedKeyForSelection) {
      setFormError('key_required');
      document.getElementById(`${formId}-key`)?.focus();
      return null;
    }
    return {
      provider_id: selected.id,
      model: model.trim(),
      ...(selected.requires_key && apiKey ? { api_key: apiKey } : {}),
    };
  }

  async function handleTest() {
    if (busy) return;
    setFormError(null);
    setTestResult(null);
    const body = selection();
    if (!body) return;
    setTesting(true);
    try {
      const result = await testModelSetup(body);
      if (isModelReady(result)) {
        setTestResult({ tone: 'ok', text: copy.modelTestOk });
      } else {
        setTestResult({ tone: 'error', text: messageForState(result.state, copy) });
      }
    } catch (error) {
      const code = errorCodeFrom(error);
      setFormError(code);
      setTestResult({ tone: 'error', text: `${copy.modelTestFailed} ${messageFor(code, copy)}` });
    } finally {
      setTesting(false);
    }
  }

  async function handleSave(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    setFormError(null);
    setTestResult(null);
    const body = selection();
    if (!body) return;
    setSaving(true);
    try {
      const result = await saveModelSetup(body);
      setApiKey('');
      setEditing(false);
      queryClient.setQueryData(MODEL_STATUS_QUERY_KEY, result);
      onSaved?.(result);
      if (variant === 'onboarding') await onAdvance?.();
    } catch (error) {
      const code = errorCodeFrom(error);
      setFormError(code);
      const field = errorField(code);
      if (field === 'key') document.getElementById(`${formId}-key`)?.focus();
      if (field === 'model') document.getElementById(`${formId}-name`)?.focus();
    } finally {
      setSaving(false);
    }
  }

  async function advance() {
    if (busy) return;
    await onAdvance?.();
  }

  if (loading) {
    return (
      <div className="space-y-3">
        <p role="status" className="text-sm text-muted-foreground">{copy.modelLoading}</p>
        {variant === 'onboarding' ? (
          <Button type="button" variant="outline" className="min-h-11 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 active:opacity-80 disabled:opacity-50" loading={advancing} disabled={advancing} onClick={() => void advance()}>
            {copy.modelSkip}
          </Button>
        ) : null}
      </div>
    );
  }

  if (loadFailed || !status) {
    return (
      <div className="space-y-3">
        <p role="alert" className="text-sm text-destructive">{copy.modelLoadFailed}</p>
        <div className="flex flex-wrap gap-2">
          <Button type="button" variant="outline" className="min-h-11 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 active:opacity-80 disabled:opacity-50" onClick={() => void statusQuery.refetch()}>{copy.modelRetry}</Button>
          {variant === 'onboarding' ? (
            <Button type="button" variant="outline" className="min-h-11 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 active:opacity-80 disabled:opacity-50" loading={advancing} onClick={() => void advance()}>
              {copy.modelSkip}
            </Button>
          ) : null}
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-5 [&_button:focus-visible]:outline-none [&_button:focus-visible]:ring-2 [&_button:focus-visible]:ring-ring [&_button:focus-visible]:ring-offset-2 [&_button:active]:scale-[0.99] [&_button:disabled]:opacity-60">
      <div className="rounded-[var(--radius-control)] border border-border bg-muted/40 px-3.5 py-2.5">
        <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1.5">
          <div className="flex min-w-0 flex-wrap items-baseline gap-x-2.5 gap-y-0.5">
            <p className="text-xs font-medium text-muted-foreground">
              {variant === 'settings' ? (en ? 'Current model' : 'Model saat ini') : copy.modelLabel}
            </p>
            <p className="min-w-0 break-words font-mono text-sm tabular-nums">
              {status.model || copy.modelNotSet}
            </p>
          </div>
          <span className={cn('inline-flex shrink-0 items-center rounded-full border px-2.5 py-0.5 text-xs font-medium', toneClass(stateTone))}>
            {state}
          </span>
        </div>
        {status.source !== 'none' ? (
          <p className="mt-1 break-words text-xs text-muted-foreground">
            {source}
            {status.provider_label && status.source !== 'bundled' ? ` · ${status.provider_label}` : ''}
          </p>
        ) : null}
      </div>

      {showForm ? (
        <>
          <form id={formId} className="space-y-5" noValidate onSubmit={(event) => void handleSave(event)}>
            <fieldset className="space-y-2" disabled={busy}>
              <legend className="text-sm font-medium">{copy.modelProviderLabel}</legend>
              {presets.length === 0 ? (
                <p role="alert" className="text-sm text-destructive">{copy.modelNoProviders}</p>
              ) : (
                <div className="grid gap-2.5 sm:grid-cols-3 grid-cols-2">
                  {presets.map((preset) => {
                    const Icon = providerIcons[preset.id] ?? Cloud;
                    const label = providerCopy(preset, copy);
                    return (
                      <label key={preset.id} className={cn(
                        'vn-start-choice flex min-w-0 cursor-pointer items-center gap-2 rounded-[var(--radius-control)] border px-3 py-2.5',
                        variant !== 'settings' && 'items-start p-3',
                        'has-[:focus-visible]:outline-none has-[:focus-visible]:ring-2 has-[:focus-visible]:ring-ring has-[:focus-visible]:ring-offset-2',
                        'active:scale-[0.99] has-[:disabled]:opacity-50',
                        selected?.id === preset.id ? 'border-primary bg-accent' : 'border-border bg-card hover:bg-secondary',
                      )}>
                        <input type="radio" name={`${formId}-provider`} className="sr-only"
                          checked={selected?.id === preset.id} disabled={busy}
                          onChange={() => pickProvider(preset)} />
                        <Icon size={18} aria-hidden className="mt-0.5 shrink-0 text-primary" />
                        <span className="min-w-0">
                          <span className="block text-sm font-medium">{label.name}</span>
                          {variant !== 'settings' ? (
                            <span className="block text-xs text-muted-foreground">{label.desc}</span>
                          ) : null}
                        </span>
                      </label>
                    );
                  })}
                </div>
              )}
            </fieldset>
            {variant === 'settings' && selected ? (
              <p className="text-xs text-muted-foreground">{providerCopy(selected, copy).desc}</p>
            ) : null}

            <div className={cn('grid gap-4', selected?.requires_key && 'sm:grid-cols-2')}>
              <div className="min-w-0 space-y-1.5">
                <Label htmlFor={`${formId}-name`} className="text-[13px] font-medium">
                  {variant === 'settings' ? (en ? 'Model ID' : 'ID model') : copy.modelLabel}
                </Label>
                <Input id={`${formId}-name`} className="h-11 w-full min-w-0 font-mono text-[13px] tabular-nums" required
                  maxLength={128} value={model} readOnly={busy} autoComplete="off" spellCheck={false}
                  placeholder={selected?.default_model || ''}
                  aria-invalid={formError !== null && errorField(formError) === 'model'}
                  aria-describedby={modelDescribedBy}
                  onChange={(event) => { setModel(event.target.value); setFormError(null); setTestResult(null); }} />
                {variant === 'settings' ? (
                  <p id={`${formId}-help`} className="text-xs leading-relaxed text-muted-foreground">{copy.modelHelp}</p>
                ) : null}
              </div>

              {selected?.requires_key ? (
                <div className="min-w-0 space-y-1.5">
                  <Label htmlFor={`${formId}-key`} className="text-[13px] font-medium">
                    {copy.modelKeyLabel.replace('{provider}', selectedLabel)}
                  </Label>
                  <Input id={`${formId}-key`} className="h-11 w-full min-w-0 font-mono text-[13px]" type="password"
                    autoComplete="new-password" spellCheck={false} maxLength={512}
                    value={apiKey} readOnly={busy}
                    placeholder={savedKeyForSelection ? (status.key_hint || copy.modelKeySaved) : ''}
                    aria-invalid={formError !== null && errorField(formError) === 'key'}
                    aria-describedby={formError !== null && errorField(formError) === 'key'
                      ? `${formId}-key-help ${formId}-error`
                      : `${formId}-key-help`}
                    onChange={(event) => { setApiKey(event.target.value); setFormError(null); setTestResult(null); }} />
                  <p id={`${formId}-key-help`} className="text-xs leading-relaxed text-muted-foreground">
                    {savedKeyForSelection ? copy.modelKeySaved : copy.modelKeyHelp}
                  </p>
                </div>
              ) : null}
            </div>

            {selected?.requires_key ? (
              <p className="text-xs leading-relaxed text-muted-foreground">
                {copy.modelRemoteDisclosure.replace('{provider}', selectedLabel)}
              </p>
            ) : null}

            {variant === 'settings' ? (
              <details className="group text-xs leading-relaxed text-muted-foreground">
                <summary className="inline-flex cursor-pointer list-none items-center gap-1.5 rounded-md text-xs font-medium text-muted-foreground hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2">
                  <ChevronDown size={13} aria-hidden className="transition-transform group-open:rotate-180 motion-reduce:transition-none" />
                  {en ? 'How checking works' : 'Cara pemeriksaan'}
                </summary>
                <div className="mt-2 space-y-1">
                <p className="text-xs leading-relaxed text-muted-foreground">{copy.modelChecked}</p>
                <p className="text-xs leading-relaxed text-muted-foreground">{copy.modelSources}</p>
                </div>
              </details>
            ) : null}
            {testResult ? (
              <p role="status" className={cn('text-sm', testResult.tone === 'ok' ? 'text-[hsl(var(--success))]' : 'text-destructive')}>
                {testResult.text}
              </p>
            ) : null}
            {errorText ? <p id={`${formId}-error`} role="alert" className="text-sm text-destructive">{errorText}</p> : null}
          </form>

          <div className="flex flex-col gap-2 sm:flex-row sm:flex-wrap sm:items-center">
            <Button type="button" variant="outline" className="min-h-11 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 active:opacity-80 disabled:opacity-50" loading={testing}
              disabled={busy || !selected || !model.trim()} onClick={() => void handleTest()}>
              {testing ? copy.modelTesting : copy.modelTest}
            </Button>
            <Button type="submit" form={formId} className="min-h-11 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 active:opacity-80 disabled:opacity-50" loading={saving} disabled={busy || !selected || !model.trim()}>
              {saving ? copy.modelSaving : (variant === 'settings' ? copy.modelSaveSettings : copy.modelSave)}
            </Button>
            {variant === 'onboarding' ? (
              <Button type="button" variant="outline" className="min-h-11 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 active:opacity-80 disabled:opacity-50" disabled={busy} onClick={() => void advance()}>
                {copy.modelSkip}
              </Button>
            ) : null}
            {variant === 'onboarding' && verified && editing ? (
              <Button type="button" variant="ghost" className="min-h-11 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 active:opacity-80 disabled:opacity-50" disabled={busy} onClick={() => setEditing(false)}>
                {copy.modelCancel}
              </Button>
            ) : null}
          </div>
        </>
      ) : (
        <div className="space-y-3">
          {operatorManaged ? (
            <span className="inline-flex items-center rounded-full border border-border bg-muted px-2.5 py-0.5 text-xs font-medium text-muted-foreground">
              {copy.modelReadOnly}
            </span>
          ) : null}
          {variant === 'onboarding' && operatorManaged ? (
            <p className="text-sm leading-relaxed text-muted-foreground">{copy.modelManagedLead}</p>
          ) : null}
          {operatorManaged && variant === 'settings' ? (
            <p className="text-sm leading-relaxed text-muted-foreground">{copy.modelManagedSettingsLead}</p>
          ) : null}
          {variant === 'onboarding' ? (
            <div className="flex flex-col gap-2 sm:flex-row sm:flex-wrap sm:items-center">
              <Button className="min-h-11 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 active:opacity-80 disabled:opacity-50" loading={advancing} disabled={advancing} onClick={() => void advance()}>
                {operatorManaged ? copy.modelManagedContinue : copy.modelContinue}
              </Button>
              {!operatorManaged && verified ? (
                <Button type="button" variant="outline" className="min-h-11 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 active:opacity-80 disabled:opacity-50" disabled={busy} onClick={() => setEditing(true)}>
                  {copy.modelChange}
                </Button>
              ) : null}
            </div>
          ) : null}
        </div>
      )}
    </div>
  );
}

type StartCopy = ReturnType<typeof useT>['t']['onboarding']['start'];

function providerCopy(preset: ModelPreset, copy: StartCopy): { name: string; desc: string } {
  if (preset.id === 'bundled_ollama') return copy.modelProviders.bundled;
  if (preset.id === 'openai') return copy.modelProviders.openai;
  if (preset.id === 'anthropic') return copy.modelProviders.anthropic;
  if (preset.id === 'gemini') return copy.modelProviders.gemini;
  if (preset.id === 'opencode_go') return copy.modelProviders.opencode_go;
  if (preset.id === 'kimi_coding') return copy.modelProviders.kimi_coding;
  if (preset.id === 'kimi_api') return copy.modelProviders.kimi_api;
  if (preset.id === 'minimax') return copy.modelProviders.minimax;
  if (preset.id === 'qwen') return copy.modelProviders.qwen;
  if (preset.id === 'deepseek') return copy.modelProviders.deepseek;
  if (preset.id === 'custom_openai') return copy.modelProviders.custom_openai;
  if (preset.id === 'custom_anthropic') return copy.modelProviders.custom_anthropic;
  // A destination this build does not know yet still renders its server label.
  return { name: preset.label, desc: '' };
}

function messageForState(state: ModelStatus['state'], copy: StartCopy): string {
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

function messageFor(code: ModelErrorCode | 'unknown', copy: StartCopy): string {
  switch (code) {
    case 'invalid_key':
    case 'invalid_key_format':
      return copy.modelErrorInvalidKey;
    case 'key_required':
      return copy.modelErrorKeyRequired;
    case 'invalid_model':
    case 'model_missing':
      return copy.modelErrorModel;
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

function toneClass(tone: 'success' | 'warning' | 'danger' | 'neutral'): string {
  switch (tone) {
    case 'success':
      return 'border-[hsl(var(--success-border))] bg-[hsl(var(--success-soft))] text-[hsl(var(--success))]';
    case 'warning':
      return 'border-[hsl(var(--warning)/0.45)] bg-[hsl(var(--warning-soft))] text-[hsl(var(--warning))]';
    case 'danger':
      return 'border-destructive/40 bg-destructive/5 text-destructive';
    default:
      return 'border-border bg-muted text-muted-foreground';
  }
}
