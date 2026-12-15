'use client';

import { useCallback, useEffect, useMemo, useRef, useState, useSyncExternalStore } from 'react';
import { ChevronDown, ClipboardCopy, KeyRound, Plus, TriangleAlert, Trash2 } from 'lucide-react';
import { toast } from 'sonner';
import { ApiError } from '@/lib/api';
import {
  createAgentToken,
  listAgentTokens,
  revokeAgentToken,
  type AgentToken,
  type AgentTokenList,
  type CreatedAgentToken,
} from '@/lib/mcp/agent-tokens';
import { buildMcpClientSnippet, type McpClient } from '@/components/model/model-mcp-connect';
import { PUBLIC_ORIGIN_PLACEHOLDER, resolveMcpEndpoint } from '@/lib/mcp-endpoint';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';

const DOCS_URL = 'https://github.com/voice-now/voicenow/blob/main/docs/setup/agent-mcp.md';

const SCOPE_COPY: Record<string, { label: string; hint: string }> = {
  read: { label: 'Read', hint: 'Webhook settings and channel status' },
  'channels:write': { label: 'Bind channels', hint: 'Bind WhatsApp' },
  'flows:publish': { label: 'Publish flows', hint: 'Publish the agent flow' },
};

/** Settings stays short: four client formats cover the common MCP hosts. */
const MCP_CLIENTS: { id: McpClient; label: string }[] = [
  { id: 'claude-code', label: 'Claude Code' },
  { id: 'claude-desktop', label: 'Claude Desktop' },
  { id: 'codex', label: 'Codex CLI' },
  { id: 'cursor', label: 'Cursor JSON' },
];

const EXPIRY_CHOICES: { value: string; label: string }[] = [
  { value: '', label: 'No expiry' },
  { value: '7', label: '7 days' },
  { value: '30', label: '30 days' },
  { value: '90', label: '90 days' },
];

const VISIBLE_TOKENS = 5;

function dateLabel(value: string | null | undefined): string {
  if (!value) return 'Never';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return 'Unknown';
  return date.toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' });
}

function tokenState(token: AgentToken): 'active' | 'revoked' | 'expired' {
  if (token.revoked_at) return 'revoked';
  if (token.expires_at && new Date(token.expires_at).getTime() <= Date.now()) return 'expired';
  return 'active';
}

async function copyValue(value: string, label: string): Promise<void> {
  try {
    await navigator.clipboard.writeText(value);
    toast.success(`${label} copied`);
  } catch {
    toast.error(`Could not copy the ${label.toLowerCase()}`);
  }
}

function errorText(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.status === 403) return 'Only the business owner can manage agent tokens.';
    if (error.status === 401) return 'Sign in again to manage agent tokens.';
    if (error.status === 0) return 'The server is unreachable.';
    return error.detail ? `The server refused the change (HTTP ${error.status}).` : `HTTP ${error.status}.`;
  }
  return 'Something went wrong. Try again.';
}

function subscribeOrigin(): () => void {
  return () => {};
}

function clientOrigin(): string {
  return window.location.origin;
}

function serverOrigin(): string {
  return '';
}

/**
 * Settings panel for the tenant MCP endpoint: create a scoped agent token,
 * see each token once, and revoke it later. The plain token is never stored
 * or shown again after creation.
 */
export function AgentTokensPanel() {
  const [data, setData] = useState<AgentTokenList | null>(null);
  const [created, setCreated] = useState<CreatedAgentToken | null>(null);
  const [creating, setCreating] = useState(false);
  const [client, setClient] = useState<McpClient>('claude-code');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [name, setName] = useState('');
  const [scopes, setScopes] = useState<string[]>([]);
  const [expiry, setExpiry] = useState('');
  const [pendingRevoke, setPendingRevoke] = useState<string | null>(null);
  const [showAll, setShowAll] = useState(false);
  const scopesInitialized = useRef(false);
  // The API sits behind the dashboard's /api proxy, so request.base_url is an
  // internal address no agent can reach; the browser origin is the fallback.
  const browserOrigin = useSyncExternalStore(subscribeOrigin, clientOrigin, serverOrigin);

  const load = useCallback(async () => {
    try {
      const next = await listAgentTokens();
      setData(next);
      if (!scopesInitialized.current) {
        scopesInitialized.current = true;
        setScopes(next.default_scopes);
      }
      setError('');
    } catch (e) {
      setError(errorText(e));
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const tokens = useMemo(() => data?.tokens ?? [], [data]);
  const orderedTokens = useMemo(() => {
    const rank = (token: AgentToken) => (tokenState(token) === 'active' ? 0 : 1);
    return [...tokens].sort((a, b) => rank(a) - rank(b));
  }, [tokens]);
  const visibleTokens = showAll ? orderedTokens : orderedTokens.slice(0, VISIBLE_TOKENS);
  const endpoint = useMemo(
    () =>
      resolveMcpEndpoint({
        endpoint: data?.endpoint,
        originConfigured: data?.origin_configured,
        browserOrigin,
      }),
    [browserOrigin, data?.endpoint, data?.origin_configured],
  );

  // One copyable config for the three servers. The VoiceNow server takes the
  // bearer token; the two Meta servers authenticate with client-side OAuth.
  const snippet = buildMcpClientSnippet(
    client,
    endpoint.isPlaceholder ? '' : endpoint.url,
    created?.token ?? '',
  );

  function toggleScope(scope: string) {
    setScopes((current) =>
      current.includes(scope) ? current.filter((item) => item !== scope) : [...current, scope]
    );
  }

  async function createToken() {
    if (!name.trim()) {
      toast.error('Give the token a name so you can tell it apart later.');
      return;
    }
    if (!scopes.length) {
      toast.error('Choose at least one scope.');
      return;
    }
    setBusy(true);
    try {
      const next = await createAgentToken({
        name: name.trim(),
        scopes,
        ...(expiry ? { expires_in_days: Number(expiry) } : {}),
      });
      setCreated(next);
      setCreating(false);
      setName('');
      setExpiry('');
      await load();
    } catch (e) {
      toast.error(errorText(e));
    } finally {
      setBusy(false);
    }
  }

  async function revokeToken(token: AgentToken) {
    setBusy(true);
    try {
      await revokeAgentToken(token.id);
      toast.success(`${token.name} revoked`);
      setPendingRevoke(null);
      await load();
    } catch (e) {
      toast.error(errorText(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-6" data-testid="agent-tokens-panel">
      <section className="space-y-3">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
          <span className="text-sm font-medium">MCP endpoint</span>
          <code className="min-w-0 break-all rounded-[6px] bg-muted px-2 py-1 text-xs">
            {data ? endpoint.url : '…/api/mcp'}
          </code>
          <Button
            type="button"
            variant="outline"
            size="sm"
            className="h-8 gap-1.5"
            disabled={!data || endpoint.isPlaceholder}
            aria-label="Copy MCP endpoint"
            onClick={() => !endpoint.isPlaceholder && void copyValue(endpoint.url, 'Endpoint')}
          >
            <ClipboardCopy size={14} aria-hidden /> Copy
          </Button>
          <a
            className="text-xs font-medium text-primary underline-offset-4 hover:underline"
            href={DOCS_URL}
            target="_blank"
            rel="noreferrer"
          >
            Setup guide
          </a>
        </div>
        {data && !endpoint.isPublic ? (
          <p
            role="status"
            className="flex items-start gap-2 rounded-md border border-border bg-warning-soft p-2.5 text-xs leading-relaxed text-warning"
          >
            <TriangleAlert className="mt-0.5 size-4 shrink-0" aria-hidden />
            <span>
              Set <code>PUBLIC_BASE_URL</code> to this install&apos;s public HTTPS origin (for example{' '}
              <code>{PUBLIC_ORIGIN_PLACEHOLDER}</code>) so outside agents can reach the endpoint.
            </span>
          </p>
        ) : null}

        <details className="group rounded-lg border border-border" data-testid="mcp-client-bundle">
          <summary className="flex cursor-pointer list-none items-center justify-between gap-3 rounded-md px-3.5 py-2.5 text-sm font-medium focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2">
            <span className="flex flex-wrap items-baseline gap-x-2">
              Client config
              <span className="hidden text-xs font-normal text-muted-foreground sm:inline">
                VoiceNow + Meta WhatsApp + Meta Social · Streamable HTTP MCP
              </span>
            </span>
            <span className="flex shrink-0 items-center gap-2 text-xs font-normal text-muted-foreground">
              3 servers
              <ChevronDown size={14} aria-hidden className="transition-transform group-open:rotate-180 motion-reduce:transition-none" />
            </span>
          </summary>
          <div className="space-y-3 border-t border-border p-3.5">
            <div role="group" aria-label="MCP client bundle" className="flex flex-wrap gap-1.5">
              {MCP_CLIENTS.map((entry) => (
                <Button
                  key={entry.id}
                  type="button"
                  size="sm"
                  className="h-8"
                  variant={client === entry.id ? 'default' : 'outline'}
                  aria-pressed={client === entry.id}
                  onClick={() => setClient(entry.id)}
                >
                  {entry.label}
                </Button>
              ))}
            </div>
            <pre className="max-h-56 overflow-auto rounded-md border border-border bg-muted/20 p-3 text-xs leading-relaxed">
              <code className="break-all">{snippet}</code>
            </pre>
            <div className="flex flex-wrap items-center gap-3">
              <Button type="button" size="sm" variant="outline" className="h-8 gap-1.5" disabled={!data} onClick={() => void copyValue(snippet, 'Client config')}>
                <ClipboardCopy size={14} aria-hidden /> Copy config
              </Button>
              <span className="text-xs text-muted-foreground">
                Meta servers use OAuth in your client; only VoiceNow takes the bearer token.
              </span>
            </div>
          </div>
        </details>
      </section>

      {error ? (
        <p role="alert" className="text-sm text-[hsl(var(--destructive))]">
          {error}{' '}
          <button type="button" className="underline" onClick={() => void load()}>
            Retry
          </button>
        </p>
      ) : null}

      {created ? (
        <div className="space-y-2 rounded-md border border-border bg-warning-soft p-3">
          <div className="flex items-center gap-2 text-sm font-medium">
            <TriangleAlert size={16} aria-hidden />
            Copy this token now. It is shown once.
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <code className="min-w-0 break-all rounded bg-background px-2 py-1 text-xs">{created.token}</code>
            <Button type="button" size="sm" className="h-8" onClick={() => void copyValue(created.token, 'Token')}>
              <ClipboardCopy size={14} aria-hidden /> Copy token
            </Button>
            <Button type="button" size="sm" variant="ghost" className="h-8" onClick={() => setCreated(null)}>
              Saved
            </Button>
          </div>
        </div>
      ) : null}

      <section className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-sm font-semibold">
            Agent tokens
            {tokens.length > 0 ? <span className="ml-2 text-xs font-normal tabular-nums text-muted-foreground">{tokens.length}</span> : null}
          </h3>
          {!creating ? (
            <Button type="button" size="sm" className="h-8" onClick={() => setCreating(true)}>
              <Plus size={14} aria-hidden /> Create token
            </Button>
          ) : null}
        </div>

        {creating ? (
          <div className="rounded-lg border border-border p-4">
            <div className="space-y-3">
              <div className="grid gap-3 sm:grid-cols-[minmax(0,1fr)_160px]">
                <div className="space-y-1.5">
                  <Label htmlFor="agent-token-name" className="text-xs font-medium">Name</Label>
                  <Input
                    id="agent-token-name"
                    className="h-10"
                    value={name}
                    maxLength={60}
                    placeholder="Claude Code"
                    onChange={(e) => setName(e.target.value)}
                  />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="agent-token-expiry" className="text-xs font-medium">Expires</Label>
                  <select
                    id="agent-token-expiry"
                    className="select h-10 w-full"
                    value={expiry}
                    onChange={(e) => setExpiry(e.target.value)}
                  >
                    {EXPIRY_CHOICES.map((choice) => (
                      <option key={choice.value} value={choice.value}>
                        {choice.label}
                      </option>
                    ))}
                  </select>
                </div>
              </div>
              <fieldset className="space-y-2">
                <legend className="text-xs font-medium">Scopes</legend>
                <div className="grid gap-2 sm:grid-cols-3">
                  {(data?.available_scopes ?? ['read', 'channels:write', 'flows:publish']).map((scope) => (
                    <label key={scope} className="flex min-h-10 items-start gap-2 rounded-md border border-border bg-card px-2.5 py-2 text-sm">
                      <input
                        type="checkbox"
                        className="mt-1 size-4 shrink-0"
                        checked={scopes.includes(scope)}
                        onChange={() => toggleScope(scope)}
                      />
                      <span className="min-w-0">
                        <span className="block text-[13px] font-medium">{SCOPE_COPY[scope]?.label ?? scope}</span>
                        <span className="block text-xs text-muted-foreground">
                          {SCOPE_COPY[scope]?.hint ?? scope}
                        </span>
                      </span>
                    </label>
                  ))}
                </div>
              </fieldset>
              <div className="flex flex-wrap gap-2">
                <Button type="button" size="sm" className="h-9" loading={busy} onClick={() => void createToken()}>
                  <KeyRound size={14} aria-hidden /> Create token
                </Button>
                <Button type="button" variant="ghost" size="sm" className="h-9" onClick={() => setCreating(false)}>
                  Cancel
                </Button>
              </div>
            </div>
          </div>
        ) : null}

        {visibleTokens.length ? (
          <div className="rounded-lg border border-border">
            <div className="hidden overflow-x-auto lg:block">
              <table className="w-full min-w-[560px] border-collapse text-left text-sm">
                <thead>
                  <tr className="border-b border-border bg-muted/40 text-xs font-medium text-muted-foreground">
                    <th scope="col" className="px-3 py-2 font-medium">Token</th>
                    <th scope="col" className="px-3 py-2 font-medium">Scopes</th>
                    <th scope="col" className="hidden px-3 py-2 font-medium md:table-cell">Last used</th>
                    <th scope="col" className="px-3 py-2 font-medium">Expires</th>
                    <th scope="col" className="px-3 py-2 text-right font-medium"><span className="sr-only">Action</span></th>
                  </tr>
                </thead>
                <tbody>
                  {visibleTokens.map((token) => {
                    const state = tokenState(token);
                    return (
                      <tr key={token.id} className="border-b border-border last:border-b-0">
                        <td className="px-3 py-2.5 align-middle">
                          <p className="flex flex-wrap items-center gap-1.5 font-medium">
                            <span className="truncate">{token.name}</span>
                            {state !== 'active' ? (
                              <Badge variant="secondary" className="text-[11px]">{state}</Badge>
                            ) : null}
                          </p>
                          <code className="text-[11px] text-muted-foreground">vna_{token.hint}…</code>
                        </td>
                        <td className="px-3 py-2.5 align-middle text-xs text-muted-foreground">
                          {token.scopes.map((scope) => SCOPE_COPY[scope]?.label ?? scope).join(', ')}
                        </td>
                        <td className="hidden px-3 py-2.5 align-middle text-xs text-muted-foreground md:table-cell">
                          {token.last_used_at ? dateLabel(token.last_used_at) : 'Not yet'}
                        </td>
                        <td className="px-3 py-2.5 align-middle text-xs text-muted-foreground">
                          {token.expires_at ? dateLabel(token.expires_at) : 'Never'}
                        </td>
                        <td className="px-3 py-2.5 text-right align-middle">
                          {state === 'active' ? (
                            pendingRevoke === token.id ? (
                              <span className="inline-flex items-center gap-1.5">
                                <Button
                                  type="button"
                                  variant="destructive"
                                  size="sm"
                                  className="h-7"
                                  loading={busy}
                                  onClick={() => void revokeToken(token)}
                                >
                                  Confirm
                                </Button>
                                <Button type="button" variant="ghost" size="sm" className="h-7" onClick={() => setPendingRevoke(null)}>
                                  Cancel
                                </Button>
                              </span>
                            ) : (
                              <Button
                                type="button"
                                variant="ghost"
                                size="sm"
                                className="h-7 text-muted-foreground hover:text-destructive"
                                aria-label={`Revoke ${token.name}`}
                                onClick={() => setPendingRevoke(token.id)}
                              >
                                <Trash2 size={14} aria-hidden /> Revoke
                              </Button>
                            )
                          ) : null}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
            <ul className="divide-y divide-border lg:hidden">
              {visibleTokens.map((token) => {
                const state = tokenState(token);
                return (
                  <li key={token.id} className="space-y-2 p-3">
                    <div className="flex items-start justify-between gap-2">
                      <div className="min-w-0">
                        <p className="flex flex-wrap items-center gap-1.5 text-sm font-medium">
                          <span className="truncate">{token.name}</span>
                          {state !== 'active' ? (
                            <Badge variant="secondary" className="text-[11px]">{state}</Badge>
                          ) : null}
                        </p>
                        <code className="text-[11px] text-muted-foreground">vna_{token.hint}…</code>
                      </div>
                      {state === 'active' ? (
                        pendingRevoke === token.id ? (
                          <span className="inline-flex shrink-0 items-center gap-1">
                            <Button type="button" variant="destructive" size="sm" className="h-7" loading={busy} onClick={() => void revokeToken(token)}>
                              Confirm
                            </Button>
                            <Button type="button" variant="ghost" size="sm" className="h-7" onClick={() => setPendingRevoke(null)}>
                              Cancel
                            </Button>
                          </span>
                        ) : (
                          <Button
                            type="button"
                            variant="ghost"
                            size="sm"
                            className="h-7 shrink-0 text-muted-foreground hover:text-destructive"
                            aria-label={`Revoke ${token.name}`}
                            onClick={() => setPendingRevoke(token.id)}
                          >
                            <Trash2 size={14} aria-hidden /> Revoke
                          </Button>
                        )
                      ) : null}
                    </div>
                    <p className="text-xs text-muted-foreground">
                      {token.scopes.map((scope) => SCOPE_COPY[scope]?.label ?? scope).join(', ')}
                    </p>
                    <p className="text-xs text-muted-foreground">
                      Expires {token.expires_at ? dateLabel(token.expires_at) : 'Never'}
                      {token.last_used_at ? ` · Last used ${dateLabel(token.last_used_at)}` : ''}
                    </p>
                  </li>
                );
              })}
            </ul>
            {orderedTokens.length > VISIBLE_TOKENS ? (
              <div className="border-t border-border px-3 py-2">
                <Button type="button" variant="ghost" size="sm" className="h-7 text-xs" onClick={() => setShowAll((v) => !v)}>
                  {showAll
                    ? 'Show fewer'
                    : `Show all ${orderedTokens.length}`}
                </Button>
              </div>
            ) : null}
          </div>
        ) : (
          <p className="rounded-lg border border-dashed border-border px-3 py-6 text-center text-sm text-muted-foreground">
            No agent tokens yet.
          </p>
        )}
      </section>
    </div>
  );
}
