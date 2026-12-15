'use client';

import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import Link from 'next/link';
import { Check, Copy, KeyRound } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { ApiError } from '@/lib/api';
import { useT } from '@/lib/i18n/use-t';
import { isMcpEndpointUsable, resolveMcpEndpoint } from '@/lib/mcp-endpoint';
import {
  ONBOARDING_TOKEN_DAYS,
  createAgentToken,
  listAgentTokens,
  readOnlyScopes,
  scopesForPreset,
  setupScopes,
  type AgentTokenList,
  type OnboardingScopePreset,
} from '@/lib/mcp/agent-tokens';
import {
  HARNESS_IDS,
  buildAgentOneShotPrompt,
  buildMcpClientSnippet,
  defaultHarnessForProvider,
  type HarnessId,
} from '@/lib/mcp/snippets';
import type { ProviderDestinationId } from '@/lib/model/providers';
import { cn } from '@/lib/utils';

type LoadError = 'owner' | 'load' | null;
type CopyTarget = 'prompt' | 'snippet' | null;

const ACTION_CLASS = [
  'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2',
  'active:opacity-80 disabled:opacity-50',
].join(' ');

export type McpConnectStepProps = {
  providerId: ProviderDestinationId;
  providerLabel: string;
  /** Only read the token API and auto-mint once this substep is visible. */
  active: boolean;
};

/**
 * Substep 3: one-click copy prompt (without rendering a long prompt wall)
 * paired with concise CLI/config commands and a Create Token control for
 * technical users.
 *
 * The plaintext token stays strictly in memory and is cleared on unmount.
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
  const [userHarness, setUserHarness] = useState<HarnessId | null>(null);
  const loaded = useRef(false);

  useEffect(() => () => setToken(''), []);

  const mintWithData = useCallback(async (
    list: AgentTokenList,
    browserOrigin: string,
    targetScope: OnboardingScopePreset,
  ): Promise<string> => {
    const resolved = resolveMcpEndpoint({
      endpoint: list.endpoint,
      originConfigured: list.origin_configured,
      browserOrigin,
    });
    if (!isMcpEndpointUsable(resolved)) return '';
    const scopes = scopesForPreset(list, targetScope);
    if (scopes.length === 0) return '';
    setCreating(true);
    setCreateError('');
    setCopied(null);
    try {
      const readOnly = scopes.length === 1 && scopes[0] === 'read';
      const minted = await createAgentToken({
        name: readOnly ? copy.mcp.tokenName : copy.mcp.setupTokenName,
        scopes,
        expires_in_days: ONBOARDING_TOKEN_DAYS,
      });
      setToken(minted.token);
      return minted.token;
    } catch (error) {
      setCreateError(
        error instanceof ApiError && (error.status === 401 || error.status === 403)
          ? copy.mcp.ownerOnly
          : mcp.createFailed,
      );
      return '';
    } finally {
      setCreating(false);
    }
  }, [copy.mcp.ownerOnly, copy.mcp.setupTokenName, copy.mcp.tokenName, mcp.createFailed]);

  const loadAndMint = useCallback(async () => {
    setLoading(true);
    setLoadError(null);
    const browserOrigin = window.location.origin;
    setOrigin(browserOrigin);
    try {
      const list = await listAgentTokens();
      setData(list);
      await mintWithData(list, browserOrigin, scope);
    } catch (error) {
      setLoadError(error instanceof ApiError && (error.status === 401 || error.status === 403) ? 'owner' : 'load');
    } finally {
      setLoading(false);
    }
  }, [mintWithData, scope]);

  useEffect(() => {
    if (!active || loaded.current) return;
    loaded.current = true;
    let cancelled = false;
    let settled = false;
    const browserOrigin = window.location.origin;

    void (async () => {
      try {
        const list = await listAgentTokens();
        if (cancelled) return;
        setOrigin(browserOrigin);
        setData(list);
        setLoadError(null);
        const resolved = resolveMcpEndpoint({
          endpoint: list.endpoint,
          originConfigured: list.origin_configured,
          browserOrigin,
        });
        const scopes = scopesForPreset(list, scope);
        if (isMcpEndpointUsable(resolved) && scopes.length > 0) {
          setCreating(true);
          try {
            const readOnly = scopes.length === 1 && scopes[0] === 'read';
            const minted = await createAgentToken({
              name: readOnly ? copy.mcp.tokenName : copy.mcp.setupTokenName,
              scopes,
              expires_in_days: ONBOARDING_TOKEN_DAYS,
            });
            if (!cancelled) {
              setToken(minted.token);
              setCreateError('');
            }
          } catch (error) {
            if (!cancelled) {
              setCreateError(
                error instanceof ApiError && (error.status === 401 || error.status === 403)
                  ? copy.mcp.ownerOnly
                  : mcp.createFailed,
              );
            }
          } finally {
            if (!cancelled) setCreating(false);
          }
        }
        settled = true;
      } catch (error) {
        if (!cancelled) {
          setLoadError(error instanceof ApiError && (error.status === 401 || error.status === 403) ? 'owner' : 'load');
        }
        settled = true;
      }
    })();

    return () => {
      cancelled = true;
      if (!settled) loaded.current = false;
    };
  }, [active, copy.mcp.ownerOnly, copy.mcp.setupTokenName, copy.mcp.tokenName, mcp.createFailed, scope]);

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
  const selectedScopes = scope === 'read'
    ? readOnlyScopes(data)
    : (fullScopes.length > 0 ? fullScopes : readOnlyScopes(data));
  const readScopesAvailable = readOnlyScopes(data).length > 0;
  const canMint = usable && selectedScopes.length > 0 && !creating && !loading;

  const endpointUrl = endpoint?.url ?? '';
  const recommended = defaultHarnessForProvider(providerId);
  const harness = userHarness ?? recommended;
  const snippet = useMemo(
    () => (usable ? buildMcpClientSnippet(harness, endpointUrl, token) : ''),
    [harness, endpointUrl, token, usable],
  );
  const promptCopy = useMemo(() => ({
    intro: mcp.promptSetupIntro,
    serversHeading: mcp.promptServersHeading,
    restartNote: mcp.promptRestartNote,
    actionsHeading: mcp.promptActionsHeading,
    setupTemplate: copy.mcp.prompt,
    browserHeading: mcp.promptBrowserHeading,
    browserNote: mcp.promptBrowserNote,
  }), [
    copy.mcp.prompt,
    mcp.promptActionsHeading,
    mcp.promptBrowserHeading,
    mcp.promptBrowserNote,
    mcp.promptRestartNote,
    mcp.promptServersHeading,
    mcp.promptSetupIntro,
  ]);

  function pickScope(readOnly: boolean) {
    const nextScope: OnboardingScopePreset = readOnly ? 'read' : 'setup';
    setScope(nextScope);
    setToken('');
    setCreateError('');
    setCopyError('');
    setCopied(null);
    if (data && !creating) {
      void mintWithData(data, origin, nextScope);
    }
  }

  async function copyText(target: Exclude<CopyTarget, null>, value: string) {
    try {
      await navigator.clipboard.writeText(value);
      setCopied(target);
      setCopyError('');
    } catch {
      setCopied(null);
      setCopyError(mcp.copyFailed);
    }
  }

  async function handleCopyPrompt() {
    if (!canMint && !token) return;
    setCopyError('');
    let activeToken = token;
    if (!activeToken && data) {
      activeToken = await mintWithData(data, origin, scope);
      if (!activeToken) return;
    }
    const valueToCopy = buildAgentOneShotPrompt(promptCopy, endpointUrl, activeToken, harness);
    await copyText('prompt', valueToCopy);
  }

  const harnessLabels: Record<HarnessId, string> = {
    universal: mcp.harnessUniversal,
    'claude-code': copy.mcp.clientClaudeCode,
    codex: copy.mcp.clientCodex,
    'gemini-cli': mcp.harnessGeminiCli,
    'opencode-openclaw': mcp.harnessOpenCode,
  };

  const initialPending = active && !data && !loadError;

  return (
    <section className="space-y-5" aria-label={mcp.ariaLabel}>
      {loading || initialPending ? <p role="status" className="text-xs text-muted-foreground">{mcp.loading}</p> : null}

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
          <Button type="button" variant="outline" className={`min-h-11 ${ACTION_CLASS}`} onClick={() => void loadAndMint()}>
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
          <div className="space-y-1.5">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex min-w-0 flex-wrap items-center gap-2.5">
                <span className="text-sm font-semibold">{mcp.promptHeading}</span>
                <span
                  className={cn(
                    'inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 font-mono text-[11px] tabular-nums',
                    token ? 'border-accent-border bg-accent text-primary' : 'border-border bg-muted/40 text-muted-foreground',
                  )}
                >
                  <KeyRound size={11} aria-hidden />
                  {creating ? copy.mcp.creating : token ? mcp.tokenReady : mcp.tokenGenerating}
                </span>
              </div>

              <Button
                type="button"
                variant="outline"
                className={`h-10 shrink-0 px-4 ${ACTION_CLASS}`}
                loading={creating}
                disabled={!usable || selectedScopes.length === 0 || creating}
                onClick={() => void handleCopyPrompt()}
              >
                {copied === 'prompt' ? <Check size={14} aria-hidden /> : <Copy size={14} aria-hidden />}
                <span>{creating ? copy.mcp.creating : copied === 'prompt' ? mcp.copiedPrompt : mcp.copyPrompt}</span>
              </Button>
            </div>
            <p className="text-xs text-muted-foreground">{mcp.promptLocalHint}</p>
          </div>

          <div className="space-y-3 border-t border-border pt-5">
            <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
              <div className="flex min-w-0 flex-wrap items-baseline gap-2">
                <span className="text-sm font-semibold">{mcp.blockHarness}</span>
                {harness === recommended ? (
                  <span className="text-xs text-muted-foreground">{mcp.matchesLlm.replace('{provider}', providerLabel)}</span>
                ) : null}
              </div>

              <div className="flex flex-wrap items-center gap-3">
                <label className="inline-flex h-9 cursor-pointer items-center gap-2 text-xs text-muted-foreground">
                  <input
                    type="checkbox"
                    className="size-4 accent-[hsl(var(--primary))]"
                    checked={scope === 'read'}
                    disabled={creating}
                    onChange={(event) => pickScope(event.target.checked)}
                  />
                  <span>{mcp.readOnly}</span>
                </label>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  className={`h-9 shrink-0 px-3 text-xs ${ACTION_CLASS}`}
                  loading={creating}
                  disabled={!canMint}
                  onClick={() => (data ? void mintWithData(data, origin, scope) : undefined)}
                >
                  <KeyRound size={14} aria-hidden />
                  <span>{token ? mcp.createNewToken : mcp.createToken}</span>
                </Button>
              </div>
            </div>

            {!readScopesAvailable || (scope === 'setup' && fullScopes.length === 0) ? (
              <p className="text-xs leading-relaxed text-muted-foreground">{mcp.scopeFallback}</p>
            ) : null}

            <p className="text-xs leading-relaxed text-muted-foreground">
              {harness === 'claude-code' || harness === 'codex' ? mcp.metaTrustedHint : mcp.voiceNowOnlyHint}
            </p>

            <div className="overflow-hidden rounded-[var(--radius-control)] border border-border bg-background">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border bg-muted/40 px-2.5 py-1.5">
                <div role="tablist" aria-label={mcp.blockHarness} className="flex flex-wrap items-center gap-1">
                  {HARNESS_IDS.map((id) => {
                    const selected = harness === id;
                    return (
                      <button
                        key={id}
                        type="button"
                        role="tab"
                        aria-selected={selected}
                        onClick={() => {
                          setUserHarness(id);
                          if (copied === 'snippet') setCopied(null);
                        }}
                        className={cn(
                          'rounded-[6px] px-2.5 py-1.5 text-xs font-medium transition-colors',
                          'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-1',
                          'active:opacity-80 disabled:opacity-50',
                          selected
                            ? 'border border-border bg-card text-foreground'
                            : 'border border-transparent text-muted-foreground hover:text-foreground',
                        )}
                      >
                        {harnessLabels[id]}
                      </button>
                    );
                  })}
                </div>

                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  aria-label={copied === 'snippet' ? copy.mcp.copied : copy.mcp.copySnippet}
                  title={copied === 'snippet' ? copy.mcp.copied : copy.mcp.copySnippet}
                  className={`h-8 shrink-0 gap-1.5 px-2.5 text-xs ${ACTION_CLASS}`}
                  onClick={() => void copyText('snippet', snippet)}
                >
                  {copied === 'snippet' ? <Check size={14} aria-hidden /> : <Copy size={14} aria-hidden />}
                  <span>{copied === 'snippet' ? copy.mcp.copied : copy.mcp.copySnippet}</span>
                </Button>
              </div>

              <pre className="h-44 overflow-auto bg-muted/20 p-3.5 font-mono text-xs leading-relaxed">
                <code className="break-all">{snippet}</code>
              </pre>
            </div>

            {token ? (
              <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-muted-foreground">
                <span>{mcp.tokenOnce}</span>
                <Link
                  href="/settings#set-agents"
                  className="font-medium text-primary hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 active:opacity-80"
                >
                  {copy.mcp.revoke}
                </Link>
              </div>
            ) : null}
          </div>
        </>
      ) : null}

      <div className="min-h-5 space-y-1">
        {createError ? <p role="alert" className="text-sm text-destructive">{createError}</p> : null}
        {copyError ? <p role="alert" className="text-sm text-destructive">{copyError}</p> : null}
      </div>
    </section>
  );
}
