'use client';

import { useState, useSyncExternalStore } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import {
  Bot,
  ChevronDown,
  ClipboardCopy,
  ExternalLink,
  Eye,
  EyeOff,
  RefreshCw,
  TriangleAlert,
} from 'lucide-react';
import { toast } from 'sonner';
import { ApiError, apiFetch } from '@/lib/api';
import { getApiBase } from '@/lib/env';
import { isLocalCallback, runtimeCallbackUrl } from '@/lib/meta-callback-url';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';

type WebhookToken = {
  callback_url: string;
  verify_token: string;
  rotated: boolean;
  origin_configured: boolean;
  env_fallback_configured: boolean;
  app_secret_configured: boolean;
};

const DOCS_URL = 'https://github.com/voice-now/voicenow/blob/main/docs/setup/whatsapp-mcp.md';

const PROMPT_TWO = 'Subscribe this WhatsApp account to webhooks.';
const PROMPT_THREE = 'List my WhatsApp accounts and phone numbers with their ids and status.';

function promptOne(callbackUrl: string, verifyToken: string): string {
  return `Configure webhooks for my WhatsApp business with callback ${callbackUrl} and verify token ${verifyToken}, and subscribe the messages and message_template_status_update fields.`;
}

async function copyValue(value: string, label: string): Promise<void> {
  try {
    await navigator.clipboard.writeText(value);
    toast.success(`${label} copied`);
  } catch {
    toast.error(`Could not copy the ${label.toLowerCase()}`);
  }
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
 * Optional path for a self-hoster whose own AI agent drives Meta's beta
 * WhatsApp Business Tools MCP server. It only reads the values the manual
 * wizard cannot show (callback URL + this tenant's verify token) and never
 * changes the manual onboarding below/above it.
 */
export function McpSetupPanel() {
  const queryClient = useQueryClient();
  const [revealed, setRevealed] = useState(false);
  const [confirmRotate, setConfirmRotate] = useState(false);
  // The API usually sits behind the dashboard's /api proxy, so request.base_url
  // is the internal service address; the public origin is the browser's.
  const origin = useSyncExternalStore(subscribeOrigin, clientOrigin, serverOrigin);

  const token = useQuery({
    queryKey: ['meta-webhook-token'],
    queryFn: () => apiFetch<WebhookToken>('/api/integrations/meta/webhook-token'),
    retry: false,
    staleTime: 15_000,
  });

  const rotate = useMutation({
    mutationFn: () =>
      apiFetch<WebhookToken>('/api/integrations/meta/webhook-token/rotate', { method: 'POST' }),
    onSuccess: (data) => {
      queryClient.setQueryData(['meta-webhook-token'], data);
      setConfirmRotate(false);
      toast.success('Verify token rotated');
    },
    onError: (cause) => {
      setConfirmRotate(false);
      toast.error(cause instanceof ApiError ? cause.detail || cause.message : 'Could not rotate the token.');
    },
  });

  const callbackUrl = token.data ? runtimeCallbackUrl(token.data, origin, getApiBase()) : '';

  return (
    <details className="group rounded-xl border border-border bg-card" data-testid="whatsapp-mcp-panel">
      <summary className="flex cursor-pointer list-none flex-wrap items-center justify-between gap-3 px-4 py-3">
        <span className="flex items-center gap-2 text-sm font-semibold">
          <Bot className="size-4 text-primary" aria-hidden />
          Set up with your AI agent (Meta MCP)
        </span>
        <span className="flex items-center gap-2">
          <Badge variant="outline">Optional</Badge>
          <ChevronDown size={14} aria-hidden className="transition-transform group-open:rotate-180 motion-reduce:transition-none" />
        </span>
      </summary>
      <div className="space-y-4 border-t border-border p-4">
        {token.isPending ? (
          <p role="status" className="text-sm text-muted-foreground">
            Loading the webhook setup values…
          </p>
        ) : null}

        {token.isError ? (
          <div className="space-y-2 text-sm">
            <p role="alert" className="text-destructive">
              {token.error instanceof ApiError && token.error.status === 403
                ? 'Only the business owner can read the webhook setup values.'
                : 'Could not load the webhook setup values.'}
            </p>
            <Button variant="outline" onClick={() => void token.refetch()}>
              Try again
            </Button>
          </div>
        ) : null}

        {token.data ? (
          <>
            <div className="space-y-1.5">
              <Label htmlFor="mcp-callback-url">Callback URL</Label>
              <div className="flex gap-2">
                <Input
                  id="mcp-callback-url"
                  className="h-11 font-mono text-xs"
                  value={callbackUrl}
                  readOnly
                />
                <Button
                  type="button"
                  variant="outline"
                  className="h-11 shrink-0"
                  onClick={() => void copyValue(callbackUrl, 'Callback URL')}
                >
                  <ClipboardCopy className="size-4" aria-hidden />
                  Copy
                </Button>
              </div>
              {isLocalCallback(callbackUrl) ? (
                <p
                  role="status"
                  className="flex items-start gap-2 text-xs leading-relaxed text-warning"
                >
                  <TriangleAlert className="mt-0.5 size-4 shrink-0" aria-hidden />
                  <span>
                    This install is on localhost, so Meta cannot reach this URL. Put the install behind
                    a public HTTPS domain (or a tunnel), set <code>PUBLIC_BASE_URL</code>, and reload.
                  </span>
                </p>
              ) : null}
            </div>

            <div className="space-y-1.5">
              <Label htmlFor="mcp-verify-token">Verify token</Label>
              <div className="flex gap-2">
                <Input
                  id="mcp-verify-token"
                  className="h-11 font-mono text-xs"
                  type={revealed ? 'text' : 'password'}
                  value={token.data.verify_token}
                  readOnly
                  autoComplete="off"
                />
                <Button
                  type="button"
                  variant="outline"
                  className="h-11 shrink-0"
                  aria-label={revealed ? 'Hide verify token' : 'Reveal verify token'}
                  aria-pressed={revealed}
                  onClick={() => setRevealed((value) => !value)}
                >
                  {revealed ? <EyeOff className="size-4" aria-hidden /> : <Eye className="size-4" aria-hidden />}
                </Button>
                <Button
                  type="button"
                  variant="outline"
                  className="h-11 shrink-0"
                  onClick={() => void copyValue(token.data.verify_token, 'Verify token')}
                >
                  <ClipboardCopy className="size-4" aria-hidden />
                  Copy
                </Button>
              </div>
            </div>

            {!token.data.app_secret_configured ? (
              <p
                role="status"
                className="flex items-start gap-2 text-xs leading-relaxed text-warning"
              >
                <TriangleAlert className="mt-0.5 size-4 shrink-0" aria-hidden />
                <span>
                  <code>META_APP_SECRET</code> is not set on this install, so Meta cannot deliver events
                  to the webhook yet. Add it to the environment and restart the API.
                </span>
              </p>
            ) : null}

            <div className="flex flex-wrap items-center gap-2">
              {confirmRotate ? (
                <>
                  <p className="min-w-0 flex-1 text-xs leading-relaxed text-muted-foreground">
                    Rotate now? Meta keeps the old token until your agent updates it, so handshake
                    checks fail in between.
                  </p>
                  <Button
                    type="button"
                    size="sm"
                    variant="destructive"
                    loading={rotate.isPending}
                    onClick={() => rotate.mutate()}
                  >
                    Rotate token
                  </Button>
                  <Button type="button" size="sm" variant="ghost" onClick={() => setConfirmRotate(false)}>
                    Cancel
                  </Button>
                </>
              ) : (
                <Button
                  type="button"
                  variant="outline"
                  onClick={() => setConfirmRotate(true)}
                  data-testid="mcp-rotate-token"
                >
                  <RefreshCw className="size-4" aria-hidden />
                  Rotate token
                </Button>
              )}
            </div>

            <div className="space-y-2 rounded-lg border border-border bg-muted/30 p-3">
              <p className="text-sm font-medium">What to ask your agent</p>
              <ol className="space-y-2">
                {[promptOne(callbackUrl, token.data.verify_token), PROMPT_TWO, PROMPT_THREE].map(
                  (prompt, index) => (
                    <li key={prompt} className="flex items-start gap-2">
                      <span className="mt-0.5 grid size-5 shrink-0 place-items-center rounded-full bg-muted text-[11px] font-semibold">
                        {index + 1}
                      </span>
                      <code className="min-w-0 flex-1 whitespace-pre-wrap break-words text-xs leading-relaxed">
                        {prompt}
                      </code>
                      <Button
                        type="button"
                        variant="ghost"
                        size="icon"
                        className="size-8 shrink-0"
                        aria-label={`Copy prompt ${index + 1}`}
                        onClick={() => void copyValue(prompt, `Prompt ${index + 1}`)}
                      >
                        <ClipboardCopy className="size-4" aria-hidden />
                      </Button>
                    </li>
                  ),
                )}
              </ol>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-3">
              <p className="text-xs text-muted-foreground">
                Your agent configures Meta; finish the manual wizard with the App ID, WABA ID, Phone Number ID and token.
              </p>
              <a
                href={DOCS_URL}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-1 text-xs font-medium text-primary hover:underline"
              >
                Setup guide
                <ExternalLink className="size-3" aria-hidden />
              </a>
            </div>
          </>
        ) : null}
      </div>
    </details>
  );
}

export default McpSetupPanel;
