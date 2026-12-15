'use client';

import { useQuery } from '@tanstack/react-query';
import {
  CheckCircle2,
  ChevronDown,
  CircleSlash,
  Cpu,
  Mic2,
  Phone,
  PhoneOff,
  Sparkles,
  Volume2,
} from 'lucide-react';
import { apiFetch } from '@/lib/api';
import { Badge } from '@/components/ui/badge';
import { Skeleton } from '@/components/ui/skeleton';
import { useT } from '@/lib/i18n/use-t';

type ProviderLeg = {
  configured?: boolean;
  adapter?: string | null;
  capabilities?: Record<string, boolean>;
};

type ProviderPath = {
  adapter_configured?: boolean;
  legs?: Partial<Record<LegKey, ProviderLeg>>;
  missing_legs?: string[];
  calls_supported?: boolean;
  available_for_live_calls?: boolean;
  tested?: boolean;
  blocker?: string | null;
};

type ProviderEntry = {
  configured?: boolean;
  provider?: string;
  capabilities?: Record<string, unknown>;
  reason?: string;
};

type ProviderStatus = {
  llm?: ProviderEntry;
  stt?: ProviderEntry;
  tts?: ProviderEntry;
  realtime?: ProviderEntry;
  env_hints?: Record<string, string[]>;
  chat?: {
    adapter_configured?: boolean;
    legs?: { llm?: ProviderLeg };
    catalog_state?: string;
    inference_state?: string;
    tested?: boolean;
  };
  voice_calls?: {
    transport?: {
      entry?: string;
      media_bridge?: string;
      proven?: boolean;
      ready?: boolean;
      blocker?: string | null;
    };
    realtime?: ProviderPath;
    cascade?: ProviderPath;
  };
};

type LegKey = 'llm' | 'stt' | 'tts' | 'realtime';

const LEG_ICONS = {
  llm: Cpu,
  stt: Mic2,
  tts: Volume2,
  realtime: Sparkles,
} as const;

function legLabel(kind: LegKey, labels: Record<LegKey, string>): string {
  return labels[kind];
}

function StateBadge({ configured, label }: { configured: boolean; label: string }) {
  return configured ? (
    <Badge variant="secondary" className="gap-1">
      <CheckCircle2 className="size-3" aria-hidden />
      {label}
    </Badge>
  ) : (
    <Badge variant="outline" className="gap-1 text-muted-foreground">
      <CircleSlash className="size-3" aria-hidden />
      {label}
    </Badge>
  );
}

function LegRow({
  kind,
  leg,
  labels,
  hints,
  setHint,
  configuredLabel,
  notConfiguredLabel,
}: {
  kind: LegKey;
  leg: ProviderLeg | undefined;
  labels: Record<LegKey, string>;
  hints: string[];
  setHint: string;
  configuredLabel: string;
  notConfiguredLabel: string;
}) {
  const Icon = LEG_ICONS[kind];
  const configured = leg?.configured === true;
  return (
    <li className="flex flex-wrap items-start gap-3 py-2.5 first:pt-0 last:pb-0">
      <span className="mt-0.5 flex size-7 shrink-0 items-center justify-center rounded-md bg-muted text-muted-foreground">
        <Icon className="size-3.5" aria-hidden />
      </span>
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-2">
          <p className="text-sm font-medium">{legLabel(kind, labels)}</p>
          <StateBadge
            configured={configured}
            label={configured ? configuredLabel : notConfiguredLabel}
          />
        </div>
        {configured && leg?.adapter ? (
          <p className="mt-0.5 break-all font-mono text-[11px] text-muted-foreground">{leg.adapter}</p>
        ) : null}
        {!configured && hints.length > 0 ? (
          <p className="mt-0.5 text-xs text-muted-foreground">
            {setHint}{' '}
            {hints.map((name) => (
              <code key={name} className="mr-1 rounded bg-muted px-1 py-0.5 font-mono text-[11px]">
                {name}
              </code>
            ))}
          </p>
        ) : null}
      </div>
    </li>
  );
}

function PathView({
  title,
  description,
  path,
  legKeys,
  labels,
  hints,
  copy,
}: {
  title: string;
  description: string;
  path: ProviderPath | undefined;
  legKeys: LegKey[];
  labels: Record<LegKey, string>;
  hints: Record<string, string[]>;
  copy: {
    configured: string;
    notConfigured: string;
    adaptersConfigured: string;
    adaptersMissing: string;
    callsSupported: string;
    callsUnsupported: string;
    tested: string;
    notTested: string;
    availableForCalls: string;
    unavailableForCalls: string;
    blocker: string;
    mediaBridgeUnavailable: string;
    adapterMissing: string;
    missingLegs: string;
    setHint: string;
  };
}) {
  if (!path) return null;
  const legs = path.legs ?? {};
  const missing = path.missing_legs ?? legKeys.filter((kind) => legs[kind]?.configured !== true);
  const configured = path.adapter_configured === true;
  const callsSupported = path.calls_supported === true;
  const tested = path.tested === true;
  const blocker =
    path.blocker === 'media_bridge_unavailable'
      ? copy.mediaBridgeUnavailable
      : path.blocker === 'adapter_not_configured'
        ? copy.adapterMissing
        : null;

  return (
    <div className="border-t border-border pt-4 first:border-t-0 first:pt-0">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          <h4 className="text-sm font-medium">{title}</h4>
          <p className="mt-0.5 text-xs text-muted-foreground">{description}</p>
        </div>
        <StateBadge
          configured={configured}
          label={configured ? copy.adaptersConfigured : copy.adaptersMissing}
        />
      </div>
      <ul className="mt-2 divide-y divide-border">
        {legKeys.map((kind) => (
          <LegRow
            key={kind}
            kind={kind}
            leg={legs[kind]}
            labels={labels}
            hints={hints[kind] ?? []}
            setHint={copy.setHint}
            configuredLabel={copy.configured}
            notConfiguredLabel={copy.notConfigured}
          />
        ))}
      </ul>
      <div className="mt-2 flex flex-wrap items-center gap-2">
        <Badge
          variant="outline"
          className={callsSupported ? 'gap-1 text-primary' : 'gap-1 border-warning/30 bg-warning-soft text-warning'}
        >
          {callsSupported ? (
            <Phone className="size-3" aria-hidden />
          ) : (
            <PhoneOff className="size-3" aria-hidden />
          )}
          {callsSupported ? copy.callsSupported : copy.callsUnsupported}
        </Badge>
        <Badge variant="outline" className="gap-1 text-muted-foreground">
          <CircleSlash className="size-3" aria-hidden />
          {tested ? copy.tested : copy.notTested}
        </Badge>
        <span className="text-xs text-muted-foreground">
          {callsSupported ? copy.availableForCalls : copy.unavailableForCalls}
        </span>
      </div>
      {missing.length > 0 ? (
        <p className="mt-1 text-xs text-muted-foreground">
          {copy.missingLegs}: {missing.map((kind) => labels[kind as LegKey] ?? kind).join(', ')}
        </p>
      ) : null}
      {blocker ? (
        <p className="mt-1 text-xs text-warning">
          {copy.blocker}: {blocker}
        </p>
      ) : null}
    </div>
  );
}

/**
 * Read-only status panel for self-hosted model providers.
 *
 * `GET /api/providers/status` returns only registry and call-seam facts:
 * adapter configuration, per-leg availability, and whether the live-call
 * transport is wired. It never probes a provider and never includes a key,
 * URL or raw upstream error.
 */
export function ProviderStatusPanel({ compact = false }: { compact?: boolean }) {
  const { t } = useT();
  const copy = t.agentConfig.providers;
  const labels: Record<LegKey, string> = {
    llm: copy.llm,
    stt: copy.stt,
    tts: copy.tts,
    realtime: copy.realtime,
  };
  const query = useQuery({
    queryKey: ['provider-status'],
    queryFn: () => apiFetch<ProviderStatus>('/api/providers/status'),
    retry: false,
    staleTime: 30_000,
    refetchOnWindowFocus: false,
  });
  const chatConfigured =
    query.data?.chat?.adapter_configured ?? query.data?.llm?.configured === true;
  const liveReady = Boolean(
    query.data?.voice_calls?.realtime?.available_for_live_calls
    || query.data?.voice_calls?.cascade?.available_for_live_calls,
  );

  return (
    <details className="group rounded-xl border border-border bg-card" data-testid="provider-status">
      <summary className="flex cursor-pointer list-none flex-wrap items-center justify-between gap-2 px-4 py-3">
        <span className="flex items-center gap-2 text-sm font-semibold">
          <Cpu className="size-4 text-primary" aria-hidden />
          {copy.title}
        </span>
        <span className="flex flex-wrap items-center gap-2">
          {query.data ? (
            <>
              <StateBadge
                configured={chatConfigured}
                label={chatConfigured ? copy.configured : copy.notConfigured}
              />
              {!liveReady ? (
                <Badge variant="outline" className="gap-1 border-warning/30 bg-warning-soft text-warning">
                  <PhoneOff className="size-3" aria-hidden />
                  {copy.unavailableForCalls}
                </Badge>
              ) : null}
            </>
          ) : null}
          <ChevronDown size={14} aria-hidden className="transition-transform group-open:rotate-180 motion-reduce:transition-none" />
        </span>
      </summary>
      <div className={compact ? 'border-t border-border p-4' : 'border-t border-border p-4'}>
        {query.isPending ? (
          <div className="space-y-2">
            {Array.from({ length: 6 }).map((_, index) => (
              <Skeleton key={index} className="h-9 w-full" />
            ))}
          </div>
        ) : query.isError || !query.data ? (
          <p role="alert" className="text-sm text-muted-foreground">
            {copy.statusUnavailable}
          </p>
        ) : (
          <div className="space-y-5">
            <section aria-labelledby="provider-chat-heading" data-testid="provider-status-chat">
              <div className="flex flex-wrap items-start justify-between gap-2">
                <h3 id="provider-chat-heading" className="text-sm font-medium">
                  {copy.chatTitle}
                </h3>
                <StateBadge
                  configured={chatConfigured}
                  label={chatConfigured ? copy.configured : copy.notConfigured}
                />
              </div>
              <ul className="mt-2 divide-y divide-border">
                <LegRow
                  kind="llm"
                  leg={
                    query.data.chat?.legs?.llm ?? {
                      configured: query.data.llm?.configured,
                      adapter: query.data.llm?.provider,
                    }
                  }
                  labels={labels}
                  hints={query.data.env_hints?.llm ?? []}
                  setHint={copy.setHint}
                  configuredLabel={copy.configured}
                  notConfiguredLabel={copy.notConfigured}
                />
              </ul>
              <div className="mt-2 flex flex-wrap gap-2">
                <Badge variant="outline" className="text-muted-foreground">
                  {copy.catalogNotChecked}
                </Badge>
                <Badge variant="outline" className="text-muted-foreground">
                  {copy.inferenceNotTested}
                </Badge>
              </div>
            </section>

            <section aria-labelledby="provider-live-calls-heading" data-testid="provider-status-live-calls">
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div>
                  <h3 id="provider-live-calls-heading" className="text-sm font-medium">
                    {copy.liveCallsTitle}
                  </h3>
                  <p className="mt-0.5 max-w-prose text-xs text-muted-foreground">
                    {copy.callEntryFailClosed}
                  </p>
                </div>
                <Badge variant="outline" className="gap-1 border-warning/30 bg-warning-soft text-warning">
                  <PhoneOff className="size-3" aria-hidden />
                  {copy.unavailableForCalls}
                </Badge>
              </div>
              {query.data.voice_calls ? (
                <div className="mt-3 space-y-4">
                  <PathView
                    title={copy.realtimePath}
                    description={copy.realtimeDescription}
                    path={query.data.voice_calls.realtime}
                    legKeys={['realtime']}
                    labels={labels}
                    hints={query.data.env_hints ?? {}}
                    copy={copy}
                  />
                  <PathView
                    title={copy.cascadePath}
                    description={copy.cascadeDescription}
                    path={query.data.voice_calls.cascade}
                    legKeys={['stt', 'llm', 'tts']}
                    labels={labels}
                    hints={query.data.env_hints ?? {}}
                    copy={copy}
                  />
                </div>
              ) : (
                <p className="mt-3 text-sm text-muted-foreground">{copy.liveCallsUnavailable}</p>
              )}
              <p className="mt-3 text-xs text-muted-foreground">{copy.voiceNotesSeparate}</p>
            </section>
          </div>
        )}
      </div>
    </details>
  );
}

export default ProviderStatusPanel;
