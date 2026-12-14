'use client';

import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import Link from 'next/link';
import { Check, Copy } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { ApiError } from '@/lib/api';
import { useT } from '@/lib/i18n/use-t';
import { resolveMcpEndpoint } from '@/lib/mcp-endpoint';
import {
  ONBOARDING_TOKEN_DAYS,
  createAgentToken,
  listAgentTokens,
  readOnlyScopes,
  setupScopes,
  type AgentTokenList,
  type OnboardingScopePreset,
} from '@/lib/mcp/agent-tokens';
import {
  HARNESS_IDS,
  buildMcpClientSnippet,
  buildWhatsAppSetupPrompt,
  defaultHarnessForProvider,
  type HarnessId,
} from '@/lib/mcp/snippets';
import type { ProviderDestinationId } from '@/lib/model/providers';
import { cn } from '@/lib/utils';

type LoadError = 'owner' | 'load' | null;
type CopyTarget = 'url' | 'token' | 'code' | 'prompt' | null;

const ACTION_CLASS = [
  'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2',
  'active:opacity-80 disabled:opacity-50',
].join(' ');

export type McpConnectStepProps = {
  providerId: ProviderDestinationId;
  providerLabel: string;
  /** The step only reads the owner token API once it is the visible substep. */
  active: boolean;
};

/**
 * Substep 3: copy the endpoint, mint one token, pick the harness, copy the code
 * and hand the agent the WABA/flow prompt.
 *
 * The plain token lives in component state and is cleared by scope changes and
 * unmount. It is never stored, logged or put in a URL.
 */
export function McpConnectStep({ providerId, providerLabel, active }: McpConnectStepProps) {
  const { t } = useT();
  const copy = t.onboarding.start;
  const mcp = copy.modelWizard.mcp;
  const [data, setData] = useState<AgentTokenList | null>(null);
  const [loading, setLoading] = useState(false);
  const [loadError, setLoadError] = useState<LoadError>(null);
  const [creating, setCreating] = useState(false);
  const [createError, setCreateError] = useState('');
  const [token, setToken] = useState('');
  const [copied, setCopied] = useState<CopyTarget>(null);
  const [copyError, setCopyError] = useState('');
  const [origin, setOrigin] = useState('');
  const [scope, setScope] = useState<OnboardingScopePreset>('setup');
  const [harness, setHarness] = useState<HarnessId>(() => defaultHarnessForProvider(providerId));
  const [harnessLocked, setHarnessLocked] = useState(false);
  const [showPrompt, setShowPrompt] = useState(false);
  const loaded = useRef(false);

  useEffect(() => {
    setOrigin(window.location.origin);
  }, []);

  useEffect(() => () => setToken(''), []);

  // Follow the Step 1 LLM until the person chooses a harness tab themselves.
  useEffect(() => {
    if (!harnessLocked) setHarness(defaultHarnessForProvider(providerId));
  }, [providerId, harnessLocked]);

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

  useEffect(() => {
    if (!active || loaded.current) return;
    loaded.current = true;
    void load();
  }, [active, load]);

  const endpoint = useMemo(() => (
    data
      ? resolveMcpEndpoint({
          endpoint: data.endpoint,
          originConfigured: data.origin_configured,
          browserOrigin: origin,
        })
      : null
  ), [data, origin]);

  const usable = Boolean(endpoint && endpoint.isPublic && !endpoint.isPlaceholder);
  const fullScopes = setupScopes(data);
  // The unchecked default asks for the setup preset; when the install does not
  // offer it, the same request falls back to the read-only scope it does have.
  const selectedScopes = scope === 'read'
    ? readOnlyScopes(data)
    : (fullScopes.length > 0 ? fullScopes : readOnlyScopes(data));
  const readScopesAvailable = readOnlyScopes(data).length > 0;
  const canCreate = usable && selectedScopes.length > 0 && !creating && !loading;
  const recommended = defaultHarnessForProvider(providerId);

  const endpointUrl = endpoint?.url ?? '';
  const snippet = useMemo(
    () => (usable ? buildMcpClientSnippet(harness, endpointUrl, token) : ''),
    [harness, endpointUrl, token, usable],
  );
  const prompt = useMemo(
    () => (usable ? buildWhatsAppSetupPrompt(copy.mcp.prompt, endpointUrl, token) : ''),
    [copy.mcp.prompt, endpointUrl, token, usable],
  );

  async function copyValue(target: Exclude<CopyTarget, null>, value: string) {
    try {
      await navigator.clipboard.writeText(value);
      setCopied(target);
      setCopyError('');
    } catch {
      setCopied(null);
      setCopyError(mcp.copyFailed);
    }
  }

  async function create() {
    if (!canCreate) return;
    setCreating(true);
    setCreateError('');
    try {
      const readOnly = selectedScopes.length === 1 && selectedScopes[0] === 'read';
      const result = await createAgentToken({
        name: readOnly ? copy.mcp.tokenName : copy.mcp.setupTokenName,
        scopes: selectedScopes,
        expires_in_days: ONBOARDING_TOKEN_DAYS,
      });
      setToken(result.token);
    } catch (error) {
      setCreateError(
        error instanceof ApiError && (error.status === 401 || error.status === 403)
          ? copy.mcp.ownerOnly
          : mcp.createFailed,
      );
    } finally {
      setCreating(false);
    }
  }

  function pickScope(readOnly: boolean) {
    setScope(readOnly ? 'read' : 'setup');
    setToken('');
    setCreateError('');
    setCopied(null);
  }

  const harnessLabels: Record<HarnessId, string> = {
    universal: mcp.harnessUniversal,
    'claude-code': copy.mcp.clientClaudeCode,
    codex: copy.mcp.clientCodex,
    'gemini-cli': mcp.harnessGeminiCli,
    'opencode-openclaw': mcp.harnessOpenCode,
  };

  return (
    <section className="space-y-5" aria-label={mcp.blockEndpoint}>
      {loading ? <p role="status" className="text-xs text-muted-foreground">{mcp.loading}</p> : null}

      {loadError === 'owner' ? (
        <p role="alert" className="text-sm text-muted-foreground">
          {mcp.ownerOnly}{' '}
          <Link href="/settings#set-agents" className="underline underline-offset-4 active:opacity-80">
            {mcp.openSettings}
          </Link>
        </p>
      ) : null}

      {loadError === 'load' ? (
        <div className="space-y-2">
          <p role="alert" className="text-sm text-destructive">{mcp.loadFailed}</p>
          <Button type="button" variant="outline" className={`min-h-11 ${ACTION_CLASS}`} onClick={() => void load()}>
            {mcp.retry}
          </Button>
        </div>
      ) : null}

      {data && !usable ? (
        <p className="text-sm leading-relaxed text-muted-foreground">
          {mcp.unavailable}{' '}
          <Link href="/settings#set-agents" className="underline underline-offset-4 active:opacity-80">
            {mcp.openSettings}
          </Link>
        </p>
      ) : null}

      {data && usable ? (
        <>
          <div className="space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-2">
              <span className="inline-flex items-center gap-2 text-[13px] font-semibold">
                <span className="inline-flex items-center rounded-[4px] border border-accent-border bg-accent px-1.5 py-0.5 font-mono text-[11px] tabular-nums text-primary">1</span>
                {mcp.blockEndpoint}
              </span>
              <label className="inline-flex min-h-11 cursor-pointer items-center gap-2 text-xs text-muted-foreground">
                <input
                  type="checkbox"
                  className="size-4 accent-[hsl(var(--primary))]"
                  checked={scope === 'read'}
                  onChange={(event) => pickScope(event.target.checked)}
                />
                <span>{mcp.readOnly}</span>
              </label>
            </div>

            <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
              <Input
                readOnly
                aria-label={copy.mcp.endpointLabel}
                value={endpoint?.url}
                className="h-11 min-w-0 flex-1 font-mono text-[13px]"
              />
              <Button
                type="button"
                variant="outline"
                className={`min-h-11 shrink-0 ${ACTION_CLASS}`}
                onClick={() => void copyValue('url', endpoint?.url ?? '')}
              >
                {copied === 'url' ? <Check size={14} aria-hidden /> : <Copy size={14} aria-hidden />}
                {copied === 'url' ? mcp.copiedUrl : mcp.copyUrl}
              </Button>
              <Button
                type="button"
                className={`min-h-11 shrink-0 ${ACTION_CLASS}`}
                loading={creating}
                disabled={!canCreate}
                onClick={() => void create()}
              >
                {creating ? copy.mcp.creating : token ? mcp.rotateToken : mcp.createToken}
              </Button>
            </div>

            {!readScopesAvailable || (scope === 'setup' && fullScopes.length === 0) ? (
              <p className="text-xs leading-relaxed text-muted-foreground">{mcp.scopeFallback}</p>
            ) : null}
            {createError ? <p role="alert" className="text-sm text-destructive">{createError}</p> : null}

            {token ? (
              <div role="status" className="space-y-2 rounded-[var(--radius-control)] border border-border bg-muted/40 p-3">
                <p className="text-xs leading-relaxed text-muted-foreground">{mcp.tokenOnce}</p>
                <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
                  <code className="min-w-0 break-all rounded-[var(--radius-control)] border border-border bg-background px-2 py-1.5 font-mono text-xs leading-relaxed">{token}</code>
                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    className={`min-h-11 shrink-0 ${ACTION_CLASS}`}
                    onClick={() => void copyValue('token', token)}
                  >
                    {copied === 'token' ? <Check size={14} aria-hidden /> : <Copy size={14} aria-hidden />}
                    {copied === 'token' ? mcp.copiedToken : mcp.copyToken}
                  </Button>
                </div>
                <Link href="/settings#set-agents" className="inline-flex min-h-11 items-center text-sm font-medium text-primary hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 active:opacity-80">
                  {copy.mcp.revoke}
                </Link>
              </div>
            ) : null}
          </div>

          <div className="space-y-3 border-t border-border pt-5">
            <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-2">
              <span className="inline-flex items-center gap-2 text-[13px] font-semibold">
                <span className="inline-flex items-center rounded-[4px] border border-accent-border bg-accent px-1.5 py-0.5 font-mono text-[11px] tabular-nums text-primary">2</span>
                {mcp.blockHarness}
              </span>
              {harness === recommended ? (
                <span className="text-xs text-muted-foreground">{mcp.matchesLlm.replace('{provider}', providerLabel)}</span>
              ) : null}
            </div>

            <div role="group" aria-label={mcp.blockHarness} className="flex flex-wrap gap-2">
              {HARNESS_IDS.map((id) => (
                <Button
                  key={id}
                  type="button"
                  size="sm"
                  variant={harness === id ? 'default' : 'outline'}
                  aria-pressed={harness === id}
                  className={`min-h-11 ${ACTION_CLASS}`}
                  onClick={() => {
                    setHarness(id);
                    setHarnessLocked(true);
                    setCopied(null);
                  }}
                >
                  {harnessLabels[id]}
                </Button>
              ))}
            </div>

            <pre className="h-40 overflow-auto rounded-[var(--radius-control)] border border-border bg-muted/40 p-3 font-mono text-xs leading-relaxed">
              <code className="break-all">{snippet}</code>
            </pre>
            <Button
              type="button"
              variant="outline"
              size="sm"
              className={`min-h-11 ${ACTION_CLASS}`}
              onClick={() => void copyValue('code', snippet)}
            >
              {copied === 'code' ? <Check size={14} aria-hidden /> : <Copy size={14} aria-hidden />}
              {copied === 'code' ? mcp.copiedCode : mcp.copyCode}
            </Button>
          </div>

          <div className="space-y-3 border-t border-border pt-5">
            <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-2">
              <span className="inline-flex items-center gap-2 text-[13px] font-semibold">
                <span className="inline-flex items-center rounded-[4px] border border-accent-border bg-accent px-1.5 py-0.5 font-mono text-[11px] tabular-nums text-primary">3</span>
                {mcp.blockPrompt}
              </span>
              <div className="flex flex-wrap items-center gap-2">
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  className={`min-h-11 ${ACTION_CLASS}`}
                  onClick={() => void copyValue('prompt', prompt)}
                >
                  {copied === 'prompt' ? <Check size={14} aria-hidden /> : <Copy size={14} aria-hidden />}
                  {copied === 'prompt' ? mcp.copiedPrompt : mcp.copyPrompt}
                </Button>
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  className={`min-h-11 ${ACTION_CLASS}`}
                  aria-expanded={showPrompt}
                  onClick={() => setShowPrompt((value) => !value)}
                >
                  {showPrompt ? mcp.previewHide : mcp.previewShow}
                </Button>
              </div>
            </div>

            {showPrompt ? (
              <pre className="max-h-56 overflow-auto whitespace-pre-wrap rounded-[var(--radius-control)] border border-border bg-muted/40 p-3 font-mono text-xs leading-relaxed">
                <code className="break-words">{prompt}</code>
              </pre>
            ) : null}
          </div>
        </>
      ) : null}

      <div className="min-h-5">
        {copyError ? <p role="alert" className="text-sm text-destructive">{copyError}</p> : null}
      </div>
    </section>
  );
}
