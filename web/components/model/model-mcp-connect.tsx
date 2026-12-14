'use client';

import { useCallback, useEffect, useMemo, useRef, useState, type SyntheticEvent } from 'react';
import Link from 'next/link';
import { ChevronDown } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { useT } from '@/lib/i18n/use-t';
import { ApiError } from '@/lib/api';
import { isMcpEndpointUsable, resolveMcpEndpoint } from '@/lib/mcp-endpoint';
import {
  ONBOARDING_TOKEN_DAYS,
  createAgentToken,
  listAgentTokens,
  scopesForPreset,
  setupScopes,
  type AgentTokenList,
  type OnboardingScopePreset,
} from '@/lib/mcp/agent-tokens';

type LoadError = 'owner' | 'load' | null;
type CopyTarget = 'endpoint' | 'token' | 'snippet' | 'prompt' | 'error' | null;

/** Shared press + focus affordance for the copy and client controls. */
const ACTION_CLASS = [
  'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2',
  'active:opacity-80 disabled:opacity-50',
].join(' ');

export type McpClient = 'claude-code' | 'claude-desktop' | 'codex' | 'cursor';

export const TOKEN_PLACEHOLDER = '<token>';

/** The two Meta-hosted MCP servers. They authenticate with client-side OAuth. */
export const META_MCP_SERVERS = {
  whatsapp_business_tools: 'https://mcp.facebook.com/whatsapp_business_tools',
  meta_social_technologies: 'https://mcp.facebook.com/devtools',
} as const;

/** The server config an MCP client needs, as copyable text per client. */
export function buildMcpClientSnippet(client: McpClient, endpointUrl: string, token = ''): string {
  const bearer = token || TOKEN_PLACEHOLDER;
  const voicenow = endpointUrl || `${'https://your-public-origin.example'}/api/mcp`;
  const { whatsapp_business_tools: whatsapp, meta_social_technologies: meta } = META_MCP_SERVERS;

  if (client === 'claude-code') {
    return [
      `claude mcp add --transport http voicenow ${voicenow} --header "Authorization: Bearer ${bearer}"`,
      `claude mcp add --transport http whatsapp_business_tools ${whatsapp}`,
      `claude mcp add --transport http meta_social_technologies ${meta}`,
    ].join('\n');
  }
  if (client === 'codex') {
    return [
      '[mcp_servers.voicenow]',
      `url = "${voicenow}"`,
      `http_headers = { Authorization = "Bearer ${bearer}" }`,
      '',
      '[mcp_servers.whatsapp_business_tools]',
      `url = "${whatsapp}"`,
      '',
      '[mcp_servers.meta_social_technologies]',
      `url = "${meta}"`,
    ].join('\n');
  }
  // Claude Desktop and Cursor share the same JSON shape.
  return JSON.stringify(
    {
      mcpServers: {
        voicenow: {
          type: 'http',
          url: voicenow,
          headers: { Authorization: `Bearer ${bearer}` },
        },
        whatsapp_business_tools: { type: 'http', url: whatsapp },
        meta_social_technologies: { type: 'http', url: meta },
      },
    },
    null,
    2,
  );
}

/** One prompt that drives all three servers in order. */
export function buildWhatsAppSetupPrompt(template: string, endpointUrl: string, token = ''): string {
  return template
    .replaceAll('{endpoint}', endpointUrl)
    .replaceAll('{token}', token || TOKEN_PLACEHOLDER);
}

/**
 * Phase B onboarding MCP disclosure: VoiceNow plus the two Meta-hosted servers.
 *
 * It reads the existing owner-authorized token API on open, mints a token only
 * when the owner presses the button, and shows copyable client configs that
 * include all three servers. The Meta servers cannot be proxied through this
 * install because they use client-side OAuth, so they are listed separately and
 * the copy says so. The plain token stays in component state and is cleared on
 * close/unmount; it is never stored, logged or put in a URL.
 */
export function ModelMcpConnect({ defaultOpen = false }: { defaultOpen?: boolean } = {}) {
  const { t } = useT();
  const copy = t.onboarding.start.mcp;
  const [data, setData] = useState<AgentTokenList | null>(null);
  const [loading, setLoading] = useState(false);
  const [loadError, setLoadError] = useState<LoadError>(null);
  const [creating, setCreating] = useState(false);
  const [createError, setCreateError] = useState('');
  const [token, setToken] = useState('');
  const [copied, setCopied] = useState<CopyTarget>(null);
  const [origin, setOrigin] = useState('');
  const [preset, setPreset] = useState<OnboardingScopePreset>('read');
  const [client, setClient] = useState<McpClient>('claude-code');

  useEffect(() => {
    setOrigin(window.location.origin);
  }, []);

  useEffect(() => () => setToken(''), []);

  const load = useCallback(async () => {
    setLoading(true);
    setLoadError(null);
    try {
      setData(await listAgentTokens());
    } catch (error) {
      setLoadError(error instanceof ApiError && (error.status === 401 || error.status === 403) ? 'owner' : 'load');
    } finally {
      setLoading(false);
    }
  }, []);

  // Step 3 mounts this panel already open inside its own tab, where no native
  // toggle event fires, so the first read happens on mount instead of on click.
  const autoLoaded = useRef(false);
  useEffect(() => {
    if (!defaultOpen || autoLoaded.current) return;
    autoLoaded.current = true;
    let cancelled = false;
    void (async () => {
      try {
        const result = await listAgentTokens();
        if (!cancelled) {
          setData(result);
          setLoadError(null);
        }
      } catch (error) {
        if (!cancelled) {
          setLoadError(error instanceof ApiError && (error.status === 401 || error.status === 403) ? 'owner' : 'load');
        }
      }
    })();
    return () => { cancelled = true; };
  }, [defaultOpen]);

  const endpoint = useMemo(() => (
    data
      ? resolveMcpEndpoint({
          endpoint: data.endpoint,
          originConfigured: data.origin_configured,
          browserOrigin: origin,
        })
      : null
  ), [data, origin]);
  const safeEndpoint = isMcpEndpointUsable(endpoint);
  const readScopes = scopesForPreset(data, 'read');
  const fullScopes = setupScopes(data);
  const selectedScopes = preset === 'setup' ? fullScopes : readScopes;
  const canCreate = safeEndpoint && selectedScopes.length > 0 && !creating;

  const endpointUrl = endpoint?.url ?? '';
  const snippet = useMemo(
    () => (safeEndpoint ? buildMcpClientSnippet(client, endpointUrl, token) : ''),
    [client, endpointUrl, safeEndpoint, token],
  );
  const prompt = useMemo(
    () => (safeEndpoint ? buildWhatsAppSetupPrompt(copy.prompt, endpointUrl, token) : ''),
    [copy.prompt, endpointUrl, safeEndpoint, token],
  );

  function onToggle(event: SyntheticEvent<HTMLDetailsElement>) {
    if (!event.currentTarget.open) {
      setToken('');
      setCreateError('');
      setCopied(null);
      return;
    }
    if (!data && !loading) void load();
  }

  async function copyValue(value: string, target: Exclude<CopyTarget, 'error' | null>) {
    try {
      await navigator.clipboard.writeText(value);
      setCopied(target);
    } catch {
      setCopied('error');
    }
  }

  async function create() {
    if (!canCreate) return;
    setCreating(true);
    setCreateError('');
    try {
      const result = await createAgentToken({
        name: preset === 'setup' ? copy.setupTokenName : copy.tokenName,
        scopes: selectedScopes,
        expires_in_days: ONBOARDING_TOKEN_DAYS,
      });
      setToken(result.token);
    } catch (error) {
      setCreateError(
        error instanceof ApiError && (error.status === 401 || error.status === 403)
          ? copy.ownerOnly
          : copy.createFailed,
      );
    } finally {
      setCreating(false);
    }
  }

  const clients: { id: McpClient; label: string }[] = [
    { id: 'claude-code', label: copy.clientClaudeCode },
    { id: 'claude-desktop', label: copy.clientClaudeDesktop },
    { id: 'codex', label: copy.clientCodex },
    { id: 'cursor', label: copy.clientCursor },
  ];

  return (
    <details
      open={defaultOpen || undefined}
      onToggle={onToggle}
      data-testid="mcp-connect"
      className={defaultOpen ? 'group' : 'group border-t border-border pt-4'}
    >
      {defaultOpen ? (
        <summary className="sr-only">
          <span id="mcp-setup-title">{copy.title}</span>
        </summary>
      ) : (
        <summary className="inline-flex min-h-11 cursor-pointer items-center gap-1.5 text-sm font-medium text-primary hover:underline active:opacity-80 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary">
          <span id="mcp-setup-title">{copy.title}</span>
          <ChevronDown size={14} aria-hidden className="transition-transform group-open:rotate-180 motion-reduce:transition-none" />
        </summary>
      )}

      <div className={defaultOpen ? 'space-y-4' : 'mt-3 space-y-4'}>
        {loading ? <p role="status" className="text-xs text-muted-foreground">{copy.loading}</p> : null}

        {loadError === 'owner' ? (
          <p role="alert" className="text-sm text-muted-foreground">{copy.ownerOnly}</p>
        ) : null}

        {loadError === 'load' ? (
          <div className="space-y-2">
            <p role="alert" className="text-sm text-destructive">{copy.loadFailed}</p>
            <Button type="button" variant="outline" className={`min-h-11 ${ACTION_CLASS}`} onClick={() => void load()}>
              {copy.retry}
            </Button>
          </div>
        ) : null}

        {data && !safeEndpoint ? (
          <p className="text-sm text-muted-foreground">
            {copy.unavailable}{' '}
            <Link href="/settings#set-agents" className="underline underline-offset-4 active:opacity-80">
              {copy.openSettings}
            </Link>
          </p>
        ) : null}

        {data && safeEndpoint ? (
          <>
            <div className="space-y-2">
              <p className="text-xs font-medium text-muted-foreground">{copy.endpointLabel}</p>
              <div className="flex flex-col gap-2 rounded-[var(--radius-control)] border border-border bg-muted/40 p-2.5 sm:flex-row sm:items-center sm:justify-between">
                <code className="min-w-0 break-all font-mono text-xs leading-relaxed">{endpoint?.url}</code>
                <Button type="button" variant="outline" size="sm" className={`shrink-0 min-h-11 ${ACTION_CLASS}`}
                  onClick={() => void copyValue(endpoint?.url ?? '', 'endpoint')}>
                  {copied === 'endpoint' ? copy.copied : copy.copy}
                </Button>
              </div>
              <p className="text-xs leading-relaxed text-muted-foreground">{copy.publicWebhookNote}</p>
            </div>

            <fieldset className="space-y-2" disabled={creating}>
              <legend className="text-sm font-medium">{copy.scopeTitle}</legend>
              <div className="grid gap-2.5 sm:grid-cols-2">
                <label className={`flex min-h-11 min-w-0 cursor-pointer items-start gap-3 rounded-[var(--radius-control)] border p-3 has-[:focus-visible]:outline-none has-[:focus-visible]:ring-2 has-[:focus-visible]:ring-ring has-[:focus-visible]:ring-offset-2 active:scale-[0.99] has-[:disabled]:opacity-50 ${preset === 'read' ? 'border-primary bg-accent' : 'border-border bg-card hover:bg-muted/40'}`}>
                  <input type="radio" name="mcp-scope" className="mt-1 size-4 shrink-0 accent-[hsl(var(--primary))]"
                    checked={preset === 'read'} onChange={() => { setPreset('read'); setToken(''); setCreateError(''); }} />
                  <span className="min-w-0">
                    <span className="block text-sm font-medium">{copy.scopeRead}</span>
                    <span className="mt-0.5 block text-xs leading-relaxed text-muted-foreground">{copy.scopeReadDesc}</span>
                  </span>
                </label>
                {fullScopes.length > 0 ? (
                  <label className={`flex min-h-11 min-w-0 cursor-pointer items-start gap-3 rounded-[var(--radius-control)] border p-3 has-[:focus-visible]:outline-none has-[:focus-visible]:ring-2 has-[:focus-visible]:ring-ring has-[:focus-visible]:ring-offset-2 active:scale-[0.99] has-[:disabled]:opacity-50 ${preset === 'setup' ? 'border-primary bg-accent' : 'border-border bg-card hover:bg-muted/40'}`}>
                    <input type="radio" name="mcp-scope" className="mt-1 size-4 shrink-0 accent-[hsl(var(--primary))]"
                      checked={preset === 'setup'} onChange={() => { setPreset('setup'); setToken(''); setCreateError(''); }} />
                    <span className="min-w-0">
                      <span className="block text-sm font-medium">{copy.scopeSetup}</span>
                      <span className="mt-0.5 block text-xs leading-relaxed text-muted-foreground">{copy.scopeSetupDesc}</span>
                    </span>
                  </label>
                ) : (
                  <p className="text-xs leading-relaxed text-muted-foreground">{copy.scopeUnavailable}</p>
                )}
              </div>
            </fieldset>

            {!token ? (
              <div className="space-y-2">
                <p className="text-xs leading-relaxed text-muted-foreground">{copy.readOnlyExpiry}</p>
                {selectedScopes.length > 0 ? (
                  <Button type="button" className={`min-h-11 ${ACTION_CLASS}`} loading={creating} disabled={!canCreate}
                    onClick={() => void create()}>
                    {creating ? copy.creating : preset === 'setup' ? copy.createSetup : copy.createReadOnly}
                  </Button>
                ) : (
                  <p className="text-sm text-muted-foreground">{copy.unavailable}</p>
                )}
                {createError ? <p role="alert" className="text-sm text-destructive">{createError}</p> : null}
              </div>
            ) : (
              <div role="status" className="space-y-2 rounded-[var(--radius-control)] border border-border bg-muted/40 p-3">
                <p className="text-xs leading-relaxed text-muted-foreground">{copy.tokenOnce}</p>
                <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
                  <code className="min-w-0 break-all rounded-[var(--radius-control)] border border-border bg-background px-2 py-1.5 font-mono text-xs leading-relaxed">{token}</code>
                  <Button type="button" size="sm" className={`shrink-0 min-h-11 ${ACTION_CLASS}`}
                    onClick={() => void copyValue(token, 'token')}>
                    {copied === 'token' ? copy.copied : copy.copyToken}
                  </Button>
                </div>
                <Link href="/settings#set-agents" className="inline-flex min-h-11 items-center text-sm font-medium text-primary hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 active:opacity-80">
                  {copy.revoke}
                </Link>
              </div>
            )}

            <div className="space-y-2 border-t border-border pt-4">
              <h3 className="text-sm font-semibold">{copy.snippetsTitle}</h3>
              <div className="flex flex-wrap gap-2" role="group" aria-label={copy.snippetsTitle}>
                {clients.map((entry) => (
                  <Button key={entry.id} type="button" size="sm"
                    variant={client === entry.id ? 'default' : 'outline'}
                    className={`min-h-11 rounded-full ${ACTION_CLASS}`}
                    aria-pressed={client === entry.id}
                    onClick={() => { setClient(entry.id); setCopied(null); }}>
                    {entry.label}
                  </Button>
                ))}
              </div>
              <pre className="max-h-56 overflow-auto rounded-[var(--radius-control)] border border-border bg-muted/40 p-3 font-mono text-xs leading-relaxed">
                <code className="break-all">{snippet}</code>
              </pre>
              <Button type="button" variant="outline" size="sm" className={`min-h-11 ${ACTION_CLASS}`}
                onClick={() => void copyValue(snippet, 'snippet')}>
                {copied === 'snippet' ? copy.copied : copy.copySnippet}
              </Button>
            </div>

            <div className="space-y-2 border-t border-border pt-4">
              <h3 className="text-sm font-semibold">{copy.promptTitle}</h3>
              <p className="text-xs leading-relaxed text-muted-foreground">{copy.promptLead}</p>
              <pre className="max-h-56 overflow-auto whitespace-pre-wrap rounded-[var(--radius-control)] border border-border bg-muted/40 p-3 font-mono text-xs leading-relaxed">
                <code className="break-words">{prompt}</code>
              </pre>
              <Button type="button" variant="outline" size="sm" className={`min-h-11 ${ACTION_CLASS}`}
                onClick={() => void copyValue(prompt, 'prompt')}>
                {copied === 'prompt' ? copy.copied : copy.copyPrompt}
              </Button>
            </div>
          </>
        ) : null}

        {copied === 'error' ? (
          <p role="alert" className="text-sm text-destructive">{copy.copyFailed}</p>
        ) : null}
      </div>
    </details>
  );
}
