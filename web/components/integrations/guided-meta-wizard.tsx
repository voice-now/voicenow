'use client';

import { useEffect, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import {
  ArrowRight,
  CheckCircle2,
  ClipboardCopy,
  ExternalLink,
  ShieldCheck,
  XCircle,
} from 'lucide-react';
import { toast } from 'sonner';
import { ApiError, apiFetch } from '@/lib/api';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs';

type MetaStatus = {
  connected?: boolean;
  enabled?: boolean;
  byo_enabled?: boolean;
  app_id?: string | null;
  waba_id?: string | null;
  phone_number_id?: string | null;
};

type SaveResponse = MetaStatus & {
  saved: boolean;
  webhook_url: string;
  webhook_ready: boolean;
  verify_token_check: { configured: boolean; matches: boolean };
};

type VerifyResponse = {
  verified: boolean;
  phone_number: string | null;
  verified_name: string | null;
  quality_rating?: string | null;
  webhook_ready: boolean;
  verify_token_match: boolean;
  webhook_url: string;
  detail: string;
};

const LINKS = {
  apps: 'https://developers.facebook.com/apps/',
  systemUsers: 'https://business.facebook.com/settings/system-users',
  phoneNumbers: 'https://business.facebook.com/wa/manage/phone-numbers/',
};

const PREPARE_STEPS = [
  {
    title: 'Create a Meta app',
    body: 'Open Meta for Developers, create a Business-type app, then add the WhatsApp product.',
    href: LINKS.apps,
    linkLabel: 'Open Meta for Developers',
  },
  {
    title: 'Create a System User',
    body: 'In Business Settings, create a System User and grant whatsapp_business_messaging and whatsapp_business_management.',
    href: LINKS.systemUsers,
    linkLabel: 'Open Business Settings',
  },
  {
    title: 'Generate a permanent token',
    body: 'Generate a System User token with those two permissions. Treat it like a password.',
    href: LINKS.systemUsers,
    linkLabel: 'System User tokens',
  },
  {
    title: 'Collect the IDs',
    body: 'Copy the App ID from the app dashboard, plus the WABA ID and Phone Number ID from WhatsApp Manager.',
    href: LINKS.phoneNumbers,
    linkLabel: 'Open WhatsApp Manager',
  },
] as const;

function Field({
  id,
  label,
  hint,
  ...props
}: React.InputHTMLAttributes<HTMLInputElement> & { id: string; label: string; hint?: string }) {
  return (
    <div className="space-y-1.5">
      <Label htmlFor={id}>{label}</Label>
      <Input id={id} className="h-11" {...props} />
      {hint ? <p className="text-xs leading-relaxed text-muted-foreground">{hint}</p> : null}
    </div>
  );
}

/**
 * Guided self-hosted Meta Business Portfolio onboarding.
 *
 * Uses the project owner's own Meta app (BYO), so it works without Meta Tech
 * Provider approval. The access token is entered once, posted to the backend,
 * encrypted with Fernet, and cleared from the form; it is never echoed back.
 */
export function GuidedMetaWizard({ compact = false }: { compact?: boolean }) {
  const queryClient = useQueryClient();
  const [step, setStep] = useState('prepare');
  const [appId, setAppId] = useState('');
  const [wabaId, setWabaId] = useState('');
  const [phoneNumberId, setPhoneNumberId] = useState('');
  const [accessToken, setAccessToken] = useState('');
  const [verifyToken, setVerifyToken] = useState('');
  const [webhookUrl, setWebhookUrl] = useState('');
  const [error, setError] = useState('');

  const status = useQuery({
    queryKey: ['meta-byo-status'],
    queryFn: () => apiFetch<MetaStatus>('/api/integrations/meta'),
    retry: false,
    staleTime: 15_000,
  });

  useEffect(() => {
    setWebhookUrl(`${window.location.origin}/api/meta/webhook`);
  }, []);

  useEffect(() => {
    const data = status.data;
    if (!data) return;
    setAppId((value) => value || data.app_id || '');
    setWabaId((value) => value || data.waba_id || '');
    setPhoneNumberId((value) => value || data.phone_number_id || '');
  }, [status.data]);

  const save = useMutation({
    mutationFn: () =>
      apiFetch<SaveResponse>('/api/integrations/meta/byo/save', {
        method: 'POST',
        body: JSON.stringify({
          app_id: appId.trim(),
          waba_id: wabaId.trim(),
          phone_number_id: phoneNumberId.trim(),
          access_token: accessToken,
          verify_token: verifyToken.trim() || null,
          mode: 'standard',
        }),
      }),
    onSuccess: (data) => {
      setAccessToken('');
      setError('');
      if (data.webhook_url) setWebhookUrl(data.webhook_url);
      toast.success('Meta credentials saved');
      void queryClient.invalidateQueries({ queryKey: ['meta-byo-status'] });
      void queryClient.invalidateQueries({ queryKey: ['meta-channel'] });
      setStep('verify');
    },
    onError: (cause) => {
      setAccessToken('');
      setError(cause instanceof ApiError ? cause.detail || cause.message : 'Could not save the Meta credentials.');
    },
  });

  const verify = useMutation({
    mutationFn: () => apiFetch<VerifyResponse>('/api/integrations/meta/byo/verify', { method: 'POST' }),
    onSuccess: (data) => {
      if (data.webhook_url) setWebhookUrl(data.webhook_url);
      if (data.verified) toast.success('Meta phone verified');
      else toast.error(data.detail || 'Meta phone could not be verified');
    },
    onError: (cause) => {
      setError(cause instanceof ApiError ? cause.detail || cause.message : 'Verification request failed.');
    },
  });

  async function copyWebhook() {
    try {
      await navigator.clipboard.writeText(webhookUrl);
      toast.success('Webhook URL copied');
    } catch {
      toast.error('Could not copy the webhook URL');
    }
  }

  const result = verify.data;

  return (
    <Card className="shadow-none" data-testid="guided-meta-wizard">
      <CardHeader className={compact ? 'p-5 pb-3' : undefined}>
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <CardTitle className="flex items-center gap-2 text-base">
              <ShieldCheck className="size-4 text-primary" aria-hidden />
              Connect your Meta Business portfolio
            </CardTitle>
            <CardDescription className="mt-1 max-w-2xl">
              Self-hosted setup with your own Meta app. No Meta Tech Provider approval is required.
            </CardDescription>
          </div>
          {status.data?.connected ? <Badge variant="default">Connected</Badge> : <Badge variant="outline">Not connected</Badge>}
        </div>
      </CardHeader>
      <CardContent className={compact ? 'p-5 pt-0' : undefined}>
        <Tabs value={step} onValueChange={setStep}>
          <TabsList className="grid h-auto w-full grid-cols-3">
            <TabsTrigger value="prepare" className="gap-2 py-2">
              <span className="grid size-5 place-items-center rounded-full bg-muted text-[11px] font-semibold">1</span>
              Prepare
            </TabsTrigger>
            <TabsTrigger value="credentials" className="gap-2 py-2">
              <span className="grid size-5 place-items-center rounded-full bg-muted text-[11px] font-semibold">2</span>
              Credentials
            </TabsTrigger>
            <TabsTrigger value="verify" className="gap-2 py-2">
              <span className="grid size-5 place-items-center rounded-full bg-muted text-[11px] font-semibold">3</span>
              Verify
            </TabsTrigger>
          </TabsList>

          <TabsContent value="prepare" className="space-y-4 pt-4">
            <ol className="space-y-3">
              {PREPARE_STEPS.map((item) => (
                <li key={item.title} className="flex gap-3 rounded-lg border border-border p-3">
                  <CheckCircle2 className="mt-0.5 size-4 shrink-0 text-primary" aria-hidden />
                  <div className="min-w-0">
                    <p className="text-sm font-medium">{item.title}</p>
                    <p className="mt-0.5 text-sm text-muted-foreground">{item.body}</p>
                    <a
                      href={item.href}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="mt-1 inline-flex items-center gap-1 text-xs font-medium text-primary hover:underline"
                    >
                      {item.linkLabel}
                      <ExternalLink className="size-3" aria-hidden />
                    </a>
                  </div>
                </li>
              ))}
            </ol>
            <Button onClick={() => setStep('credentials')} className="min-h-11">
              I have my credentials
              <ArrowRight className="size-4" aria-hidden />
            </Button>
          </TabsContent>

          <TabsContent value="credentials" className="space-y-4 pt-4">
            <div className="grid gap-4 sm:grid-cols-2">
              <Field
                id="meta-app-id"
                label="App ID"
                placeholder="123456789012345"
                value={appId}
                onChange={(event) => setAppId(event.target.value)}
                inputMode="numeric"
                autoComplete="off"
              />
              <Field
                id="meta-waba-id"
                label="WABA ID"
                placeholder="987654321098765"
                value={wabaId}
                onChange={(event) => setWabaId(event.target.value)}
                inputMode="numeric"
                autoComplete="off"
              />
              <Field
                id="meta-phone-number-id"
                label="Phone Number ID"
                placeholder="102938475610293"
                value={phoneNumberId}
                onChange={(event) => setPhoneNumberId(event.target.value)}
                inputMode="numeric"
                autoComplete="off"
              />
              <Field
                id="meta-verify-token"
                label="Webhook Verify Token"
                hint="A secret string you choose; also set it as META_WEBHOOK_VERIFY_TOKEN on the server."
                placeholder="voice-now-verify-token"
                value={verifyToken}
                onChange={(event) => setVerifyToken(event.target.value)}
                autoComplete="off"
              />
            </div>

            <Field
              id="meta-access-token"
              label="System User Access Token"
              hint="Sent once to your backend, encrypted with META_TOKEN_ENCRYPTION_KEY, and never shown again."
              type="password"
              placeholder="EAAG..."
              value={accessToken}
              onChange={(event) => setAccessToken(event.target.value)}
              autoComplete="new-password"
            />

            <div className="space-y-1.5">
              <Label htmlFor="meta-webhook-url">Webhook Callback URL</Label>
              <div className="flex gap-2">
                <Input id="meta-webhook-url" className="h-11 font-mono text-xs" value={webhookUrl} readOnly />
                <Button type="button" variant="outline" className="h-11 shrink-0" onClick={() => void copyWebhook()}>
                  <ClipboardCopy className="size-4" aria-hidden />
                  Copy
                </Button>
              </div>
              <p className="text-xs leading-relaxed text-muted-foreground">
                Subscribe to the WhatsApp Business Account in Meta and paste this URL as the callback.
              </p>
            </div>

            {error ? <p role="alert" className="text-sm text-destructive">{error}</p> : null}

            <div className="flex flex-wrap gap-2">
              <Button
                className="min-h-11"
                loading={save.isPending}
                disabled={!appId.trim() || !wabaId.trim() || !phoneNumberId.trim() || !accessToken.trim()}
                onClick={() => save.mutate()}
                data-testid="meta-byo-save"
              >
                Save credentials
              </Button>
              <Button variant="outline" className="min-h-11" onClick={() => setStep('verify')}>
                Skip to verify
              </Button>
            </div>
          </TabsContent>

          <TabsContent value="verify" className="space-y-4 pt-4">
            <p className="text-sm text-muted-foreground">
              Check the phone profile from Meta Graph API and confirm that the server webhook secrets are configured.
            </p>
            <Button className="min-h-11" loading={verify.isPending} onClick={() => verify.mutate()} data-testid="meta-byo-verify">
              Verify connection
            </Button>

            {verify.isError || error ? (
              <p role="alert" className="text-sm text-destructive">
                {verify.isError
                  ? verify.error instanceof ApiError
                    ? verify.error.detail || verify.error.message
                    : 'Verification request failed.'
                  : error}
              </p>
            ) : null}

            {result ? (
              <div className="space-y-3 rounded-lg border border-border p-4" data-testid="meta-byo-result">
                <div className="flex flex-wrap items-center gap-2">
                  <Badge variant={result.verified ? 'default' : 'destructive'}>
                    {result.verified ? 'Connected' : 'Action needed'}
                  </Badge>
                  <Badge variant={result.webhook_ready ? 'secondary' : 'outline'}>
                    {result.webhook_ready ? 'Webhook ready' : 'Webhook not configured'}
                  </Badge>
                  <Badge variant={result.verify_token_match ? 'secondary' : 'outline'}>
                    {result.verify_token_match ? 'Verify token matches' : 'Verify token mismatch'}
                  </Badge>
                </div>
                <dl className="grid gap-2 text-sm sm:grid-cols-2">
                  <div>
                    <dt className="text-muted-foreground">Phone number</dt>
                    <dd className="font-medium">{result.phone_number || 'Not available'}</dd>
                  </div>
                  <div>
                    <dt className="text-muted-foreground">Display name</dt>
                    <dd className="font-medium">{result.verified_name || 'Not available'}</dd>
                  </div>
                </dl>
                {result.detail ? (
                  <p className="flex items-start gap-2 text-sm text-muted-foreground">
                    {result.verified ? (
                      <CheckCircle2 className="mt-0.5 size-4 shrink-0 text-primary" aria-hidden />
                    ) : (
                      <XCircle className="mt-0.5 size-4 shrink-0 text-destructive" aria-hidden />
                    )}
                    {result.detail}
                  </p>
                ) : null}
              </div>
            ) : null}

            <p className="text-xs leading-relaxed text-muted-foreground">
              If verification fails, confirm the token still has whatsapp_business_messaging and
              whatsapp_business_management, and that the server knows META_WEBHOOK_VERIFY_TOKEN and META_APP_SECRET.
            </p>
          </TabsContent>
        </Tabs>
      </CardContent>
    </Card>
  );
}

export default GuidedMetaWizard;
