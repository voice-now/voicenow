'use client';

import { useQuery } from '@tanstack/react-query';
import { CheckCircle2, CircleSlash, Cpu, Mic2, Sparkles, Volume2 } from 'lucide-react';
import { apiFetch } from '@/lib/api';
import { Badge } from '@/components/ui/badge';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Skeleton } from '@/components/ui/skeleton';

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
};

const ROWS = [
  {
    key: 'llm' as const,
    label: 'Language model (LLM)',
    icon: Cpu,
    examples: 'OpenAI-compatible · Ollama · Anthropic · Gemini',
  },
  {
    key: 'stt' as const,
    label: 'Speech to text (STT)',
    icon: Mic2,
    examples: 'Faster-Whisper · OpenAI-compatible STT',
  },
  {
    key: 'tts' as const,
    label: 'Text to speech (TTS)',
    icon: Volume2,
    examples: 'Kokoro · Piper · OpenAI-compatible TTS',
  },
  {
    key: 'realtime' as const,
    label: 'Realtime voice',
    icon: Sparkles,
    examples: 'WebRTC · Realtime voice provider',
  },
] as const;

/**
 * Read-only status panel for self-hosted model providers.
 *
 * `GET /api/providers/status` returns only the registry summary: whether a
 * provider is configured, its adapter name, and optional capabilities. No API
 * keys or base URLs are ever included.
 */
export function ProviderStatusPanel({ compact = false }: { compact?: boolean }) {
  const query = useQuery({
    queryKey: ['provider-status'],
    queryFn: () => apiFetch<ProviderStatus>('/api/providers/status'),
    retry: false,
    staleTime: 30_000,
    refetchOnWindowFocus: false,
  });

  return (
    <Card className="shadow-none" data-testid="provider-status">
      <CardHeader className={compact ? 'p-5 pb-3' : undefined}>
        <CardTitle className="flex items-center gap-2 text-base">
          <Cpu className="size-4 text-primary" aria-hidden />
          Model providers
        </CardTitle>
        <CardDescription>
          Self-hosted pipelines detected by the server. Set the matching environment variables to enable one.
        </CardDescription>
      </CardHeader>
      <CardContent className={compact ? 'p-5 pt-0' : undefined}>
        {query.isPending ? (
          <div className="space-y-2">
            <Skeleton className="h-9 w-full" />
            <Skeleton className="h-9 w-full" />
            <Skeleton className="h-9 w-full" />
            <Skeleton className="h-9 w-full" />
          </div>
        ) : query.isError || !query.data ? (
          <p role="alert" className="text-sm text-muted-foreground">
            Provider status is unavailable. Check that the API server is reachable and that you are signed in.
          </p>
        ) : (
          <ul className="divide-y divide-border">
            {ROWS.map((row) => {
              const entry = query.data[row.key];
              const Icon = row.icon;
              const configured = entry?.configured === true;
              return (
                <li key={row.key} className="flex flex-wrap items-start gap-3 py-3 first:pt-0 last:pb-0">
                  <span className="mt-0.5 flex size-8 shrink-0 items-center justify-center rounded-md bg-accent text-primary">
                    <Icon className="size-4" aria-hidden />
                  </span>
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <p className="text-sm font-medium">{row.label}</p>
                      {configured ? (
                        <Badge variant="secondary" className="gap-1">
                          <CheckCircle2 className="size-3" aria-hidden />
                          Configured
                        </Badge>
                      ) : (
                        <Badge variant="outline" className="gap-1 text-muted-foreground">
                          <CircleSlash className="size-3" aria-hidden />
                          Not configured
                        </Badge>
                      )}
                    </div>
                    <p className="mt-0.5 text-xs text-muted-foreground">
                      {configured && entry?.provider ? entry.provider : row.examples}
                    </p>
                    {!configured ? (
                      <p className="mt-1 text-xs text-muted-foreground">
                        Env:{' '}
                        {(query.data.env_hints?.[row.key] ?? []).map((name) => (
                          <code key={name} className="mr-1 rounded bg-muted px-1 py-0.5 font-mono text-[11px]">
                            {name}
                          </code>
                        ))}
                      </p>
                    ) : null}
                  </div>
                </li>
              );
            })}
          </ul>
        )}
      </CardContent>
    </Card>
  );
}

export default ProviderStatusPanel;
