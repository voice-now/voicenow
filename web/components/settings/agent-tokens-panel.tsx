'use client';

import { useCallback, useEffect, useMemo, useRef, useState, useSyncExternalStore } from 'react';
import { Bot, ClipboardCopy, KeyRound, Plus, TriangleAlert, Trash2 } from 'lucide-react';
import { toast } from 'sonner';
import { ApiError, apiFetch } from '@/lib/api';
import { PUBLIC_ORIGIN_PLACEHOLDER, resolveMcpEndpoint } from '@/lib/mcp-endpoint';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';

type AgentToken = {
  id: string;
  name: string;
  hint: string;
  scopes: string[];
  created_at: string | null;
  expires_at: string | null;
  revoked_at: string | null;
  last_used_at: string | null;
};

type TokenList = {
  endpoint: string;
  origin_configured?: boolean;
  tokens: AgentToken[];
  available_scopes: string[];
  default_scopes: string[];
};

type CreatedToken = {
  token: string;
  token_meta: AgentToken;
  endpoint: string;
  notice: string;
};

const DOCS_URL = 'https://github.com/voice-now/voicenow/blob/main/docs/setup/agent-mcp.md';

const SCOPE_COPY: Record<string, { label: string; hint: string }> = {
  read: { label: 'Read', hint: 'Webhook settings, channel status, conversation list.' },
  'channels:write': { label: 'Bind channels', hint: 'Bind WhatsApp and create one-time token links.' },
  'flows:publish': { label: 'Publish flows', hint: 'Publish the current agent flow draft.' },
};

const EXPIRY_CHOICES: { value: string; label: string }[] = [
  { value: '', label: 'No expiry' },
  { value: '7', label: '7 days' },
  { value: '30', label: '30 days' },
  { value: '90', label: '90 days' },
];

function dateLabel(value: string | null): string {
  if (!value) return '—';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return '—';
  return date.toLocaleString();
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
 * Settings panel for the tenant MCP endpoint: create a scoped agent token for
 * the user's own AI agent, see each token once, and revoke it later. The plain
 * token is never stored or shown again after creation.
 */
export function AgentTokensPanel() {
  const [data, setData] = useState<TokenList | null>(null);
  const [created, setCreated] = useState<CreatedToken | null>(null);
  const [creating, setCreating] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [name, setName] = useState('');
  const [scopes, setScopes] = useState<string[]>([]);
  const [expiry, setExpiry] = useState('');
  const [pendingRevoke, setPendingRevoke] = useState<string | null>(null);
  const scopesInitialized = useRef(false);
  // The API sits behind the dashboard's /api proxy, so request.base_url is an
  // internal address no agent can reach; the browser origin is the fallback.
  const browserOrigin = useSyncExternalStore(subscribeOrigin, clientOrigin, serverOrigin);

  const load = useCallback(async () => {
    try {
      const next = await apiFetch<TokenList>('/api/settings/agent-tokens');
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
  const endpoint = useMemo(
    () =>
      resolveMcpEndpoint({
        endpoint: data?.endpoint,
        originConfigured: data?.origin_configured,
        browserOrigin,
      }),
    [browserOrigin, data?.endpoint, data?.origin_configured],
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
      const body: Record<string, unknown> = { name: name.trim(), scopes };
      if (expiry) body.expires_in_days = Number(expiry);
      const next = await apiFetch<CreatedToken>('/api/settings/agent-tokens', {
        method: 'POST',
        body: JSON.stringify(body),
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
      await apiFetch(`/api/settings/agent-tokens/${token.id}`, { method: 'DELETE' });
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
    <div className="space-y-4" data-testid="agent-tokens-panel">
      <div className="space-y-2">
        <div className="flex flex-wrap items-center gap-2">
          <Bot size={16} aria-hidden />
          <span className="text-sm font-medium">MCP endpoint</span>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <code className="min-w-0 break-all rounded bg-muted px-2 py-1 text-xs">
            {data ? endpoint.url : '…/api/mcp'}
          </code>
          <Button
            type="button"
            variant="outline"
            size="sm"
            disabled={!data || endpoint.isPlaceholder}
            onClick={() => !endpoint.isPlaceholder && void copyValue(endpoint.url, 'Endpoint')}
          >
            <ClipboardCopy size={14} aria-hidden /> Copy
          </Button>
        </div>
        {data && !endpoint.isPublic ? (
          <p
            role="status"
            className="flex items-start gap-2 rounded-md border border-amber-500/40 bg-amber-500/10 p-2 text-xs leading-relaxed text-amber-700 dark:text-amber-400"
          >
            <TriangleAlert className="mt-0.5 size-4 shrink-0" aria-hidden />
            <span>
              This MCP URL is not public yet. Set <code>PUBLIC_BASE_URL</code> to this install&apos;s
              public HTTPS origin (for example <code>{PUBLIC_ORIGIN_PLACEHOLDER}</code>) and reload.
              The internal service address is never shown here because no agent outside the Docker
              network can reach it.
            </span>
          </p>
        ) : null}
        <p className="text-xs leading-relaxed text-muted-foreground">
          If your agent cannot reach this URL, set <code>PUBLIC_BASE_URL</code> to this install&apos;s
          public HTTPS origin and reload; the URL above follows it automatically.
        </p>
        <p className="text-sm text-muted-foreground">
          Give the token to your own AI agent (Claude Code/Desktop, Codex, ChatGPT) and connect it as a
          remote Streamable HTTP MCP server. The WhatsApp access token is never a tool argument: the
          agent receives a one-time dashboard link and you paste it there yourself.{' '}
          <a className="underline underline-offset-4" href={DOCS_URL} target="_blank" rel="noreferrer">
            Setup guide
          </a>
        </p>
      </div>

      {error ? (
        <p role="alert" className="text-sm text-[hsl(var(--destructive))]">
          {error}{' '}
          <button type="button" className="underline" onClick={() => void load()}>
            Retry
          </button>
        </p>
      ) : null}

      {created ? (
        <div className="space-y-2 rounded-md border border-amber-500/40 bg-amber-500/10 p-3">
          <div className="flex items-center gap-2 text-sm font-medium">
            <TriangleAlert size={16} aria-hidden />
            Copy this token now — it is shown once
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <code className="min-w-0 break-all rounded bg-background px-2 py-1 text-xs">{created.token}</code>
            <Button type="button" size="sm" onClick={() => void copyValue(created.token, 'Token')}>
              <ClipboardCopy size={14} aria-hidden /> Copy token
            </Button>
            <Button type="button" size="sm" variant="ghost" onClick={() => setCreated(null)}>
              I saved it
            </Button>
          </div>
          <p className="text-xs text-muted-foreground">
            Add it to your client as <code>Authorization: Bearer &lt;token&gt;</code>. Revoking it here
            refuses the next request immediately.
          </p>
        </div>
      ) : null}

      {creating ? (
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-sm">New agent token</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            <div className="field">
              <Label htmlFor="agent-token-name">Name</Label>
              <Input
                id="agent-token-name"
                value={name}
                maxLength={60}
                placeholder="Claude Code"
                onChange={(e) => setName(e.target.value)}
              />
            </div>
            <fieldset className="space-y-2">
              <legend className="text-sm font-medium">Scopes</legend>
              {(data?.available_scopes ?? ['read', 'channels:write', 'flows:publish']).map((scope) => (
                <label key={scope} className="flex items-start gap-2 text-sm">
                  <input
                    type="checkbox"
                    className="mt-1"
                    checked={scopes.includes(scope)}
                    onChange={() => toggleScope(scope)}
                  />
                  <span>
                    <span className="font-medium">{SCOPE_COPY[scope]?.label ?? scope}</span>
                    <span className="block text-xs text-muted-foreground">
                      {SCOPE_COPY[scope]?.hint ?? scope}
                    </span>
                  </span>
                </label>
              ))}
            </fieldset>
            <div className="field">
              <Label htmlFor="agent-token-expiry">Expires</Label>
              <select
                id="agent-token-expiry"
                className="select"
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
            <div className="flex flex-wrap gap-2">
              <Button type="button" loading={busy} onClick={() => void createToken()}>
                <Plus size={14} aria-hidden /> Create token
              </Button>
              <Button type="button" variant="ghost" onClick={() => setCreating(false)}>
                Cancel
              </Button>
            </div>
          </CardContent>
        </Card>
      ) : (
        <Button type="button" onClick={() => setCreating(true)}>
          <KeyRound size={14} aria-hidden /> Create agent token
        </Button>
      )}

      {tokens.length ? (
        <ul className="space-y-2">
          {tokens.map((token) => {
            const state = tokenState(token);
            return (
              <li key={token.id} className="rounded-md border p-3">
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div className="min-w-0">
                    <p className="flex flex-wrap items-center gap-2 text-sm font-medium">
                      {token.name}
                      <Badge variant={state === 'active' ? 'default' : 'secondary'}>{state}</Badge>
                    </p>
                    <p className="mt-1 break-all text-xs text-muted-foreground">
                      <code>vna_{token.hint}…</code>
                    </p>
                    <p className="mt-1 text-xs text-muted-foreground">
                      {token.scopes.join(', ')} · created {dateLabel(token.created_at)} · last used{' '}
                      {dateLabel(token.last_used_at)}
                      {token.expires_at ? ` · expires ${dateLabel(token.expires_at)}` : ''}
                    </p>
                  </div>
                  {state === 'active' ? (
                    pendingRevoke === token.id ? (
                      <div className="flex items-center gap-2">
                        <Button
                          type="button"
                          variant="destructive"
                          size="sm"
                          loading={busy}
                          onClick={() => void revokeToken(token)}
                        >
                          Confirm revoke
                        </Button>
                        <Button type="button" variant="ghost" size="sm" onClick={() => setPendingRevoke(null)}>
                          Cancel
                        </Button>
                      </div>
                    ) : (
                      <Button
                        type="button"
                        variant="outline"
                        size="sm"
                        onClick={() => setPendingRevoke(token.id)}
                      >
                        <Trash2 size={14} aria-hidden /> Revoke
                      </Button>
                    )
                  ) : null}
                </div>
              </li>
            );
          })}
        </ul>
      ) : (
        <p className="text-sm text-muted-foreground">No agent tokens yet.</p>
      )}
    </div>
  );
}
