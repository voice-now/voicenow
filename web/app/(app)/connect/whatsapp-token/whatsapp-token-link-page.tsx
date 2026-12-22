'use client';

import { useEffect, useState } from 'react';
import Link from 'next/link';
import { CheckCircle2, Eye, EyeOff, KeyRound, TriangleAlert } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { PageHead } from '@/components/vn/page-head';
import { ApiError, apiFetch } from '@/lib/api';
import {
  capturedTokenLinkSecret,
  clearTokenLinkFragment,
  clearTokenLinkSecret,
  forgetTokenLinkSecret,
} from '@/lib/whatsapp-token-link';

type Result = {
  ok: boolean;
  bound: boolean;
  phone_number_id?: string;
  waba_id?: string;
  message: string;
};

function failureText(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.status === 410) {
      return 'This link has expired or was already used. Ask your agent for a new one.';
    }
    if (error.status === 401) return 'Sign in as the business owner, then open the link again.';
    if (error.status === 403) return 'Only the business owner can store the WhatsApp access token.';
    if (error.status === 422)
      return 'That value does not look like a WhatsApp access token. A token starts with EA (such as EAA or EAG) and is over 100 characters.';
    if (error.status === 503) return 'The token could not be saved. Nothing was stored; try again.';
    if (error.status === 0) return 'The server is unreachable. Check the connection and try again.';
    return `The token could not be saved (HTTP ${error.status}).`;
  }
  return 'The token could not be saved. Try again.';
}

/**
 * One-time link target: the user pastes the WhatsApp System User access token
 * here, in the signed-in dashboard. The link secret travels in the URL fragment
 * (never in a query string, so it stays out of access logs and Referer headers)
 * and is removed from the address bar before the form is shown. The token is
 * posted in the request body and is never shown again.
 */
export default function WhatsAppTokenLinkPage() {
  const [secret, setSecret] = useState<string | null>(() => capturedTokenLinkSecret());
  const [missing, setMissing] = useState(false);
  const [value, setValue] = useState('');
  const [reveal, setReveal] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [result, setResult] = useState<Result | null>(null);

  useEffect(() => {
    const active = secret ?? capturedTokenLinkSecret();
    if (!active) {
      forgetTokenLinkSecret();
      setMissing(true);
      return;
    }
    if (active !== secret) setSecret(active);
    // Drop the secret from the address bar so a refresh or a shared screenshot
    // cannot replay it.
    forgetTokenLinkSecret();
    clearTokenLinkFragment();
  }, [secret]);

  async function submit() {
    if (!secret) return;
    const token = value.trim();
    if (!token) {
      setError('Paste the WhatsApp access token first.');
      return;
    }
    if (!/^EA[A-Z][A-Za-z0-9_-]*$/.test(token) || token.length <= 100) {
      setError(
        'This is not a WhatsApp access token. A token starts with EA (such as EAA or EAG), is over 100 characters (about 200), and uses only letters, digits, _ or -. A 32-character value is an app secret or a verify token.',
      );
      return;
    }
    setBusy(true);
    setError('');
    try {
      const next = await apiFetch<Result>('/api/integrations/whatsapp-token-link/complete', {
        method: 'POST',
        body: JSON.stringify({ link: secret, access_token: token }),
      });
      setResult(next);
      setValue('');
      setSecret(null);
      clearTokenLinkSecret();
    } catch (e) {
      setError(failureText(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="mx-auto max-w-xl space-y-4">
      <PageHead
        as="h1"
        title="Store the WhatsApp access token"
        sub="This page is opened by you, not by your agent. Paste the System User access token; it is encrypted at rest and never shown again."
      />

      {result ? (
        <section className="panel panel-pad space-y-3" data-testid="whatsapp-token-saved">
          <div className="flex items-start gap-3">
            <CheckCircle2 size={20} aria-hidden className="mt-0.5 shrink-0 text-primary" />
            <div className="min-w-0">
              <h2 className="font-semibold">{result.message}</h2>
              <p className="mt-1 text-sm text-muted-foreground">
                Back in your agent, ask it to continue the setup. If it asks for a new link, the binding
                was not finished yet.
              </p>
            </div>
          </div>
          <div className="flex flex-wrap gap-2">
            <Link href="/connect" className="btn btn--sm">
              Back to channel setup
            </Link>
            <Link href="/settings#set-agents" className="btn btn--quiet btn--sm">
              Agents &amp; API
            </Link>
          </div>
        </section>
      ) : missing ? (
        <section className="panel panel-pad space-y-2" data-testid="whatsapp-token-missing">
          <div className="flex items-center gap-2 font-semibold">
            <TriangleAlert size={18} aria-hidden /> This link is incomplete
          </div>
          <p className="text-sm text-muted-foreground">
            Open the full link your agent returned, or ask it for a new one. Links are single use and
            expire after a few minutes.
          </p>
          <Link href="/connect" className="btn btn--quiet btn--sm">
            Back to channel setup
          </Link>
        </section>
      ) : (
        <section className="panel panel-pad space-y-4">
          <div className="space-y-2">
            <Label htmlFor="wa-access-token">WhatsApp System User access token</Label>
            <div className="flex items-center gap-2">
              <Input
                id="wa-access-token"
                type={reveal ? 'text' : 'password'}
                autoComplete="off"
                spellCheck={false}
                value={value}
                onChange={(e) => setValue(e.target.value)}
                placeholder="EAA… or EAG…"
              />
              <Button
                type="button"
                variant="outline"
                size="icon"
                aria-label={reveal ? 'Hide token' : 'Show token'}
                onClick={() => setReveal((current) => !current)}
              >
                {reveal ? <EyeOff size={16} aria-hidden /> : <Eye size={16} aria-hidden />}
              </Button>
            </div>
            <p className="text-xs text-muted-foreground">
              Create it in Meta Business Settings → System users with the
              <code className="mx-1">whatsapp_business_messaging</code> and
              <code className="mx-1">whatsapp_business_management</code> permissions. Do not paste it
              into the chat with your agent.
            </p>
          </div>
          {error ? (
            <p role="alert" className="text-sm text-[hsl(var(--destructive))]">
              {error}
            </p>
          ) : null}
          <div className="flex flex-wrap gap-2">
            <Button type="button" loading={busy} onClick={() => void submit()}>
              <KeyRound size={14} aria-hidden /> Save token
            </Button>
            <Link href="/connect" className="btn btn--quiet btn--sm">
              Cancel
            </Link>
          </div>
        </section>
      )}
    </div>
  );
}
