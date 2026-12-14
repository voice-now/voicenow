'use client';

import { Check } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { useT } from '@/lib/i18n/use-t';
import {
  PROVIDER_GROUPS,
  providerDestination,
  providerGroup,
  providerLogoSrc,
  type ProviderDestinationId,
  type ProviderGroupId,
} from '@/lib/model/providers';
import { cn } from '@/lib/utils';

export type ProviderStepProps = {
  groupId: ProviderGroupId;
  destinationId: ProviderDestinationId;
  model: string;
  baseUrl: string;
  apiKey: string;
  showKey: boolean;
  savedKeyForSelection: boolean;
  keyHint: string;
  operatorManaged: boolean;
  catalogState: 'idle' | 'loading' | 'ok' | 'empty' | 'error';
  fetchedModels: string[];
  testing: boolean;
  fetching: boolean;
  testState: 'idle' | 'testing' | 'ok' | 'error';
  testMessage: string;
  errorMessage: string;
  fieldError: 'key' | 'model' | 'url' | 'form' | null;
  disabled: boolean;
  onPickGroup: (id: ProviderGroupId) => void;
  onPickDestination: (id: ProviderDestinationId) => void;
  onModel: (value: string) => void;
  onBaseUrl: (value: string) => void;
  onApiKey: (value: string) => void;
  onToggleKey: () => void;
  onFetchCatalog: () => void;
  onTest: () => void;
};

/**
 * Substep 1: the nine provider tiles plus the one destination form.
 *
 * A key is component state for the single test/save request. It is never put in
 * storage, a URL or a cookie, and the Show toggle only changes the input type.
 */
export function ProviderStep({
  groupId,
  destinationId,
  model,
  baseUrl,
  apiKey,
  showKey,
  savedKeyForSelection,
  keyHint,
  operatorManaged,
  catalogState,
  fetchedModels,
  testing,
  fetching,
  testState,
  testMessage,
  errorMessage,
  fieldError,
  disabled,
  onPickGroup,
  onPickDestination,
  onModel,
  onBaseUrl,
  onApiKey,
  onToggleKey,
  onFetchCatalog,
  onTest,
}: ProviderStepProps) {
  const { t } = useT();
  const copy = t.onboarding.start;
  const wizard = copy.modelWizard;
  const group = providerGroup(groupId);
  const destination = providerDestination(destinationId) ?? group.destinations[0];
  const groupCopy = wizard.providers[group.id];
  const locked = disabled || operatorManaged;
  const catalogMessage = catalogState === 'ok'
    ? wizard.provider.fetchOk.replace('{n}', String(fetchedModels.length))
    : catalogState === 'empty'
      ? wizard.provider.fetchEmpty
      : '';

  return (
    <section className="space-y-5" aria-label={wizard.provider.groupLabel}>
      <div role="group" aria-label={wizard.provider.groupLabel} className="grid grid-cols-2 gap-2 sm:grid-cols-3">
        {PROVIDER_GROUPS.map((entry) => {
          const meta = wizard.providers[entry.id];
          const active = entry.id === groupId;
          return (
            <button
              key={entry.id}
              type="button"
              aria-pressed={active}
              disabled={locked}
              onClick={() => onPickGroup(entry.id)}
              className={cn(
                'flex min-h-11 min-w-0 items-center gap-3 rounded-[var(--radius-control)] border p-3 text-left transition-colors',
                'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2',
                'active:scale-[0.99] disabled:pointer-events-none disabled:opacity-60',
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

      <div className="space-y-4 border-t border-border pt-5">
        <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1.5">
          <span className="inline-flex min-w-0 items-center gap-2 text-sm font-semibold">
            <img
              src={providerLogoSrc(group.logo)}
              alt=""
              aria-hidden="true"
              width={18}
              height={18}
              className="h-[18px] w-[18px] shrink-0 object-contain"
            />
            <span className="truncate">{groupCopy.name}</span>
          </span>
          <span className="min-w-0 break-all font-mono text-xs text-muted-foreground">{group.consoleLabel}</span>
        </div>

        {group.destinations.length > 1 ? (
          <div role="group" aria-label={groupCopy.name} className="flex flex-wrap gap-2">
            {group.destinations.map((entry) => (
              <Button
                key={entry.id}
                type="button"
                size="sm"
                variant={entry.id === destination.id ? 'default' : 'outline'}
                aria-pressed={entry.id === destination.id}
                disabled={locked}
                className="min-h-11"
                onClick={() => onPickDestination(entry.id)}
              >
                {wizard.destinations[entry.id]}
              </Button>
            ))}
          </div>
        ) : null}

        <div className="grid gap-4 sm:grid-cols-2">
          {destination.isCustom ? (
            <div className="min-w-0 space-y-1.5 sm:col-span-2">
              <Label htmlFor="start-provider-url" className="text-[13px] font-medium">
                {wizard.provider.baseUrlLabel}
              </Label>
              <div className="flex flex-col gap-2 sm:flex-row">
                <Input
                  id="start-provider-url"
                  className="h-11 min-w-0 flex-1 font-mono text-[13px]"
                  value={baseUrl}
                  disabled={locked}
                  spellCheck={false}
                  autoComplete="off"
                  placeholder={destination.endpoint}
                  aria-invalid={fieldError === 'url'}
                  aria-describedby={catalogMessage ? 'start-provider-catalog' : undefined}
                  onChange={(event) => onBaseUrl(event.target.value)}
                />
                <Button
                  type="button"
                  variant="outline"
                  className="min-h-11 shrink-0"
                  loading={fetching}
                  disabled={locked || fetching}
                  onClick={onFetchCatalog}
                >
                  {fetching ? wizard.provider.fetching : wizard.provider.fetch}
                </Button>
              </div>
              {catalogMessage ? (
                <p id="start-provider-catalog" className="text-xs leading-relaxed text-muted-foreground">{catalogMessage}</p>
              ) : null}
            </div>
          ) : null}

          <div className="min-w-0 space-y-1.5">
            <Label htmlFor="start-provider-model" className="text-[13px] font-medium">{copy.modelLabel}</Label>
            {destination.isCustom && fetchedModels.length > 0 ? (
              <select
                aria-label={copy.modelLabel}
                className="h-11 w-full min-w-0 rounded-md border border-input bg-background px-3 font-mono text-[13px] tabular-nums focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2"
                value={model}
                disabled={locked}
                onChange={(event) => onModel(event.target.value)}
              >
                {fetchedModels.map((option) => (
                  <option key={option} value={option}>{option}</option>
                ))}
                {model && !fetchedModels.includes(model) ? <option value={model}>{model}</option> : null}
              </select>
            ) : null}
            <Input
              id="start-provider-model"
              list="start-provider-models"
              className="h-11 w-full min-w-0 font-mono text-[13px] tabular-nums"
              value={model}
              disabled={locked}
              autoComplete="off"
              spellCheck={false}
              maxLength={128}
              placeholder={wizard.provider.modelPlaceholder}
              aria-invalid={fieldError === 'model'}
              onChange={(event) => onModel(event.target.value)}
            />
            <datalist id="start-provider-models">
              {destination.models.map((option) => <option key={option} value={option} />)}
            </datalist>
            {!destination.isCustom ? (
              <p className="break-all font-mono text-xs leading-relaxed text-muted-foreground">{destination.endpoint}</p>
            ) : null}
          </div>

          {destination.requiresKey ? (
            <div className="min-w-0 space-y-1.5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <Label htmlFor="start-provider-key" className="text-[13px] font-medium">
                  {copy.modelKeyLabel.replace('{provider}', wizard.destinations[destination.id])}
                </Label>
                <span className={cn(
                  'inline-flex items-center gap-1 text-xs',
                  testState === 'ok' ? 'text-success' : 'text-muted-foreground',
                )}>
                  <Check size={12} aria-hidden />
                  {testState === 'ok' ? wizard.provider.verified : wizard.provider.notVerified}
                </span>
              </div>
              <div className="flex flex-col gap-2 sm:flex-row">
                <Input
                  id="start-provider-key"
                  className="h-11 min-w-0 flex-1 font-mono text-[13px]"
                  type={showKey ? 'text' : 'password'}
                  autoComplete="new-password"
                  spellCheck={false}
                  maxLength={512}
                  value={apiKey}
                  disabled={locked}
                  aria-invalid={fieldError === 'key'}
                  placeholder={savedKeyForSelection ? (keyHint || copy.modelKeySaved) : destination.keyPlaceholder}
                  onChange={(event) => onApiKey(event.target.value)}
                />
                <div className="flex shrink-0 gap-2">
                  <Button
                    type="button"
                    variant="outline"
                    className="min-h-11"
                    disabled={locked}
                    onClick={onToggleKey}
                  >
                    {showKey ? wizard.provider.hide : wizard.provider.show}
                  </Button>
                  <Button
                    type="button"
                    variant="outline"
                    className="min-h-11"
                    loading={testing}
                    disabled={locked || testing}
                    onClick={onTest}
                  >
                    {testing ? copy.modelTesting : copy.modelTest}
                  </Button>
                </div>
              </div>
              <p className="text-xs leading-relaxed text-muted-foreground">
                {savedKeyForSelection ? copy.modelKeySaved : copy.modelKeyHelp}
              </p>
            </div>
          ) : destination.isLocal ? (
            <div className="min-w-0 space-y-1.5">
              <span className="inline-flex items-center gap-1 text-xs font-medium text-success">
                <Check size={12} aria-hidden />
                {wizard.provider.localTitle}
              </span>
              <p className="text-xs leading-relaxed text-muted-foreground">{wizard.provider.localLead}</p>
              <Button
                type="button"
                variant="outline"
                className="min-h-11"
                loading={testing}
                disabled={locked || testing}
                onClick={onTest}
              >
                {testing ? copy.modelTesting : copy.modelTest}
              </Button>
            </div>
          ) : (
            <div className="min-w-0 space-y-1.5">
              <Label htmlFor="start-provider-key" className="text-[13px] font-medium">
                {copy.modelKeyLabel.replace('{provider}', wizard.destinations[destination.id])}
              </Label>
              <div className="flex flex-col gap-2 sm:flex-row">
                <Input
                  id="start-provider-key"
                  className="h-11 min-w-0 flex-1 font-mono text-[13px]"
                  type={showKey ? 'text' : 'password'}
                  autoComplete="new-password"
                  spellCheck={false}
                  maxLength={512}
                  value={apiKey}
                  disabled={locked}
                  aria-invalid={fieldError === 'key'}
                  placeholder={savedKeyForSelection ? (keyHint || copy.modelKeySaved) : destination.keyPlaceholder}
                  onChange={(event) => onApiKey(event.target.value)}
                />
                <div className="flex shrink-0 gap-2">
                  <Button type="button" variant="outline" className="min-h-11" disabled={locked} onClick={onToggleKey}>
                    {showKey ? wizard.provider.hide : wizard.provider.show}
                  </Button>
                  <Button
                    type="button"
                    variant="outline"
                    className="min-h-11"
                    loading={testing}
                    disabled={locked || testing}
                    onClick={onTest}
                  >
                    {testing ? copy.modelTesting : copy.modelTest}
                  </Button>
                </div>
              </div>
              <p className="text-xs leading-relaxed text-muted-foreground">
                {savedKeyForSelection ? copy.modelKeySaved : copy.modelKeyHelp}
              </p>
            </div>
          )}
        </div>

        {testMessage ? (
          <p role="status" className={cn('text-sm', testState === 'ok' ? 'text-success' : 'text-destructive')}>
            {testMessage}
          </p>
        ) : null}
        {errorMessage ? <p role="alert" className="text-sm text-destructive">{errorMessage}</p> : null}
      </div>
    </section>
  );
}
