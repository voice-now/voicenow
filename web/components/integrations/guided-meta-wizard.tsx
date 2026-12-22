'use client';

import { useEffect, useState, useSyncExternalStore } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import {
  ArrowRight,
  CheckCircle2,
  ChevronDown,
  ClipboardCopy,
  ExternalLink,
  Eye,
  EyeOff,
  RefreshCw,
  ShieldCheck,
  TriangleAlert,
  XCircle,
} from 'lucide-react';
import { toast } from 'sonner';
import { ApiError, apiFetch } from '@/lib/api';
import { getApiBase } from '@/lib/env';
import { isLocalCallback, runtimeCallbackUrl } from '@/lib/meta-callback-url';
import { verifyReportBadge } from '@/lib/meta-verify-status';
import { Badge } from '@/components/ui/badge';
import { Accordion, AccordionContent, AccordionItem, AccordionTrigger } from '@/components/ui/accordion';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs';
import { MetaHubConnect, type HubMetaStatus } from '@/components/integrations/meta-hub-connect';

type MetaStatus = HubMetaStatus;

type SaveResponse = MetaStatus & {
  saved: boolean;
  webhook_url: string;
  webhook_ready: boolean;
  verify_token_check: { configured: boolean; matches: boolean };
};

type StepState = 'ok' | 'attention' | 'failed' | 'skipped';

type StepError = {
  kind: string;
  message: string;
  next_step: string;
  graph_code: number | null;
  http_status: number | null;
};

type Step = {
  state: StepState;
  ok: boolean;
  detail: string;
  next_step: string | null;
  error: StepError | null;
};

type SubscriptionStep = Step & {
  subscribed: boolean | null;
  apps: { id: string; name: string }[];
};

type PhoneItem = {
  id: string;
  display_phone_number: string | null;
  verified_name: string | null;
  quality_rating: string | null;
  status: string | null;
};

type PhoneListStep = Step & { items: PhoneItem[]; bound_phone_listed: boolean | null };

type PhoneStep = Step & {
  display_phone_number: string | null;
  verified_name: string | null;
  quality_rating: string | null;
  status: string | null;
  code_verification_status: string | null;
  listed: boolean | null;
};

type NetworkStep = Step & { ipv4_retry: boolean };

type WebhookStep = {
  callback_url: string;
  verify_token: string | null;
  verify_token_provisioned: boolean;
  env_fallback_configured: boolean;
  app_secret_configured: boolean;
  origin_configured: boolean;
  ready: boolean;
};

type SetupReport = {
  ok: boolean;
  ready: boolean;
  webhook_ready: boolean;
  checked_at: string;
  graph_version: string;
  network?: NetworkStep;
  subscription: SubscriptionStep;
  phone_numbers: PhoneListStep;
  phone_number: PhoneStep;
  webhook: WebhookStep;
};

const LINKS = {
  apps: 'https://developers.facebook.com/apps/',
  systemUsers: 'https://business.facebook.com/settings/system-users',
  phoneNumbers: 'https://business.facebook.com/wa/manage/phone-numbers/',
};

/**
 * The manual route, in the order docs/setup/meta-app-checklist.md walks it.
 * Page names, order and warnings must match that document: it was verified
 * against Meta's current console, and this list used to send operators to a
 * console menu that no longer exists.
 */
const PREPARE_STEPS: { title: string; body: string; href?: string; linkLabel?: string }[] = [
  {
    title: 'Create the Meta app',
    body: 'Create a Business-type app and copy its App ID and App secret from App settings → Basic.',
    href: LINKS.apps,
    linkLabel: 'Open Meta for Developers',
  },
  {
    title: 'Open the WhatsApp use case',
    body: 'In the app sidebar, open Use cases → Connect with customers through WhatsApp. There is no separate WhatsApp menu; the token and webhook form live in that use-case flow.',
    href: LINKS.apps,
    linkLabel: 'Open your apps',
  },
  {
    title: 'Confirm the number and note its IDs',
    body: 'In WhatsApp Manager → Phone numbers, copy the Phone Number ID and WABA ID. The number must show CONNECTED.',
    href: LINKS.phoneNumbers,
    linkLabel: 'Open WhatsApp Manager',
  },
  {
    title: 'Get the access token',
    body: 'Use Step 1. Try it out, or generate a System User token with whatsapp_business_messaging and whatsapp_business_management. A real token starts with EA (such as EAA or EAG), is over 100 characters (about 200 characters); a 32-character value is an app secret or a verify token, not a Cloud API token.',
    href: LINKS.systemUsers,
    linkLabel: 'Open Business Settings',
  },
  {
    title: 'Set the server values first',
    body: 'Put META_APP_SECRET, META_WEBHOOK_VERIFY_TOKEN, META_TOKEN_ENCRYPTION_KEY and PUBLIC_BASE_URL in .env, then run docker compose up -d. docker compose restart does not reload .env.',
  },
  {
    title: 'Subscribe the app to the WABA',
    body: 'The subscription (POST /{waba_id}/subscribed_apps) decides whether Meta delivers anything. Verify connection runs it for you and reads it back.',
  },
  {
    title: "Point Meta's webhook at this install",
    body: 'Callback URL: <PUBLIC_BASE_URL>/api/meta/webhook. Subscribe the messages field, plus message_template_status_update for templates.',
  },
];

const STEP_VARIANT: Record<StepState, 'default' | 'secondary' | 'destructive' | 'outline'> = {
  ok: 'default',
  attention: 'secondary',
  failed: 'destructive',
  skipped: 'outline',
};

const INVALID_TOKEN_MESSAGE =
  'This is not a WhatsApp access token. A token starts with EA (such as EAA or EAG), is over 100 characters (about 200), and uses only letters, digits, _ or -. A 32-character value is an app secret or a verify token.';

function stepLabel(step: Step, labels: Record<StepState, string>): string {
  return labels[step.state];
}

/** Why the report is not ok, taken from the first step that carries a remedy. */
function failureSummary(report: SetupReport): { message: string; nextStep: string } | null {
  if (report.ok) return null;
  const steps: (Step | undefined)[] = [
    report.network,
    report.subscription,
    report.phone_number,
    report.phone_numbers,
  ];
  for (const item of steps) {
    if (!item || item.ok) continue;
    const nextStep = item.error?.next_step || item.next_step;
    if (nextStep) {
      return { message: item.error?.message || item.detail, nextStep };
    }
  }
  return null;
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

function checkedAtLabel(iso: string): string {
  const moment = new Date(iso);
  return Number.isNaN(moment.getTime()) ? iso : moment.toLocaleString();
}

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

function ReportStep({
  title,
  step,
  label,
  children,
}: {
  title: string;
  step: Step;
  label: string;
  children?: React.ReactNode;
}) {
  return (
    <div className="rounded-lg border border-border p-4" data-step-state={step.state}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-sm font-medium">{title}</p>
        <Badge variant={STEP_VARIANT[step.state]}>{label}</Badge>
      </div>
      {children ? <div className="mt-3">{children}</div> : null}
      <p className="mt-3 flex items-start gap-2 text-sm text-muted-foreground">
        {step.ok ? (
          <CheckCircle2 className="mt-0.5 size-4 shrink-0 text-primary" aria-hidden />
        ) : (
          <XCircle className="mt-0.5 size-4 shrink-0 text-destructive" aria-hidden />
        )}
        {step.detail}
      </p>
      {step.next_step ? (
        <p className="mt-1 text-xs leading-relaxed text-muted-foreground">
          <span className="font-medium">What to do next:</span> {step.next_step}
        </p>
      ) : null}
    </div>
  );
}

/**
 * Guided self-hosted Meta Business Portfolio onboarding.
 *
 * Uses the project owner's own Meta app (BYO), so it works without Meta Tech
 * Provider approval. The access token is entered once, posted to the backend,
 * encrypted with Fernet, and cleared from the form; it is never echoed back.
 * Verification runs on the backend, which subscribes the app to the WABA and
 * reports the callback URL + this business's verify token to paste into Meta.
 */
export function GuidedMetaWizard({ compact = false }: { compact?: boolean }) {
  const queryClient = useQueryClient();
  const [step, setStep] = useState('prepare');
  const [tabTouched, setTabTouched] = useState(false);
  const [appId, setAppId] = useState('');
  const [wabaId, setWabaId] = useState('');
  const [phoneNumberId, setPhoneNumberId] = useState('');
  const [accessToken, setAccessToken] = useState('');
  const [verifyToken, setVerifyToken] = useState('');
  const [savedCallbackUrl, setSavedCallbackUrl] = useState('');
  const [revealToken, setRevealToken] = useState(false);
  const [error, setError] = useState('');
  // The API may sit behind the dashboard's /api proxy, so the public origin is
  // the browser's, not request.base_url.
  const origin = useSyncExternalStore(subscribeOrigin, clientOrigin, serverOrigin);

  const status = useQuery({
    queryKey: ['meta-byo-status'],
    queryFn: () => apiFetch<MetaStatus>('/api/integrations/meta'),
    retry: false,
    staleTime: 15_000,
  });

  // A connected install opens on Verify instead of the long Prepare checklist.
  useEffect(() => {
    if (!tabTouched && status.data?.connected) setStep('verify');
  }, [status.data?.connected, tabTouched]);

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
          access_token: accessToken.trim(),
          verify_token: verifyToken.trim() || null,
          mode: 'standard',
        }),
      }),
    onSuccess: (data) => {
      setAccessToken('');
      setError('');
      if (data.webhook_url) setSavedCallbackUrl(data.webhook_url);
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

  function saveCredentials() {
    const token = accessToken.trim();
    if (!/^EA[A-Z][A-Za-z0-9_-]*$/.test(token) || token.length <= 100) {
      setError(INVALID_TOKEN_MESSAGE);
      return;
    }
    save.mutate();
  }

  const verify = useMutation({
    mutationFn: () => apiFetch<SetupReport>('/api/integrations/meta/verify', { method: 'POST' }),
    onSuccess: (data) => {
      setError('');
      if (data.ready) {
        toast.success('Meta setup verified');
        // Verify connection just activated the saved binding; reflect that in
        // the status cache immediately so the report badge does not stay on
        // the unverified label while the background refetch runs.
        queryClient.setQueryData<MetaStatus>(['meta-byo-status'], (current) =>
          current ? { ...current, connected: true, verified: true, readiness: 'ready', active: true } : current,
        );
      }
      else
        toast.error(
          data.subscription.error?.message ||
            data.phone_number.error?.message ||
            data.phone_numbers.error?.message ||
            'Some setup steps still need attention',
        );
      void queryClient.invalidateQueries({ queryKey: ['meta-graph-status'] });
      void queryClient.invalidateQueries({ queryKey: ['meta-byo-status'] });
      void queryClient.invalidateQueries({ queryKey: ['meta-channel'] });
    },
    onError: (cause) => {
      setError(cause instanceof ApiError ? cause.detail || cause.message : 'Verification request failed.');
      void queryClient.invalidateQueries({ queryKey: ['meta-graph-status'] });
      void queryClient.invalidateQueries({ queryKey: ['meta-byo-status'] });
      void queryClient.invalidateQueries({ queryKey: ['meta-channel'] });
    },
  });

  // Read-only poll: refreshes the panel without subscribing anything.
  const graphStatus = useQuery({
    queryKey: ['meta-graph-status'],
    queryFn: () => apiFetch<SetupReport>('/api/integrations/meta/graph-status'),
    enabled: step === 'verify' && Boolean(status.data?.connected),
    retry: false,
    staleTime: 15_000,
    refetchInterval: 30_000,
    refetchOnWindowFocus: false,
  });

  const report = verify.data ?? graphStatus.data;
  const reportBadge = report
    ? verifyReportBadge({ ready: report.ready, verified: Boolean(status.data?.verified) })
    : null;
  const failure = report ? failureSummary(report) : null;
  // The report carries the backend's callback URL and whether PUBLIC_BASE_URL
  // is configured; before the first check the saved value or the browser
  // origin is the truthful one.
  const callbackUrl = report
    ? runtimeCallbackUrl(report.webhook, origin, getApiBase())
    : savedCallbackUrl ||
      runtimeCallbackUrl(
        { callback_url: `${origin}/api/meta/webhook`, origin_configured: false },
        origin,
        getApiBase(),
      );

  if (status.data?.hub_configured) {
    return (
      <MetaHubConnect
        status={status.data}
        compact={compact}
        onRefresh={async () => {
          await Promise.all([
            status.refetch(),
            queryClient.invalidateQueries({ queryKey: ['meta-channel'] }),
          ]);
        }}
      />
    );
  }

  return (
    <Card className="shadow-none" data-testid="guided-meta-wizard">
      <CardHeader className={compact ? 'p-5 pb-3' : undefined}>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <CardTitle className="flex items-center gap-2 text-base">
            <ShieldCheck className="size-4 text-primary" aria-hidden />
            Meta Business portfolio
          </CardTitle>
          {status.data?.connected ? (
            status.data?.verified ? (
              <Badge variant="default">Connected</Badge>
            ) : (
              <Badge variant="outline">Verification needed</Badge>
            )
          ) : (
            <Badge variant="outline">Not connected</Badge>
          )}
        </div>
      </CardHeader>
      <CardContent className={compact ? 'p-5 pt-0' : undefined}>
        <Tabs value={step} onValueChange={(value) => { setTabTouched(true); setStep(value); }}>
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
            <Accordion type="single" collapsible className="rounded-lg border border-border px-3">
              {PREPARE_STEPS.map((item, index) => (
                <AccordionItem key={item.title} value={`prepare-${index}`} className="last:border-b-0">
                  <AccordionTrigger className="py-2.5 text-sm font-medium hover:no-underline">
                    <span className="flex items-center gap-2 text-left">
                      <span className="text-xs font-normal tabular-nums text-muted-foreground">{index + 1}</span>
                      {item.title}
                    </span>
                  </AccordionTrigger>
                  <AccordionContent className="pb-3 pl-5 text-[13px] leading-relaxed text-muted-foreground">
                    <p>{item.body}</p>
                    {item.href ? (
                      <a
                        href={item.href}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="mt-1 inline-flex items-center gap-1 text-xs font-medium text-primary hover:underline"
                      >
                        {item.linkLabel}
                        <ExternalLink className="size-3" aria-hidden />
                      </a>
                    ) : null}
                  </AccordionContent>
                </AccordionItem>
              ))}
            </Accordion>
            <p className="rounded-lg border border-border bg-muted/30 p-3 text-xs leading-relaxed text-muted-foreground">
              Publishing is a separate decision: an unpublished app still receives real messages on its
              own subscribed WABA, so do not publish just to make a test number work.
            </p>
            <Button onClick={() => setStep('credentials')} className="min-h-11">
              Enter credentials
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
            </div>

            <Field
              id="meta-access-token"
              label="Access token"
              hint="Starts with EA (such as EAA or EAG), over 100 characters (about 200). Stored encrypted and never shown again."
              type="password"
              placeholder="EAA... or EAG..."
              value={accessToken}
              onChange={(event) => setAccessToken(event.target.value)}
              autoComplete="new-password"
            />

            <Field
              id="meta-verify-token"
              label="Webhook verify token"
              hint="Matches META_WEBHOOK_VERIFY_TOKEN in .env."
              placeholder="voice-now-verify-token"
              value={verifyToken}
              onChange={(event) => setVerifyToken(event.target.value)}
              autoComplete="off"
            />

            <div className="space-y-1.5">
              <Label htmlFor="meta-webhook-url">Callback URL</Label>
              <div className="flex gap-2">
                <Input id="meta-webhook-url" className="h-11 font-mono text-xs" value={callbackUrl} readOnly />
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
            </div>

            {error ? <p role="alert" className="text-sm text-destructive">{error}</p> : null}

            <div className="flex flex-wrap gap-2">
              <Button
                className="min-h-11"
                loading={save.isPending}
                disabled={!appId.trim() || !wabaId.trim() || !phoneNumberId.trim() || !accessToken.trim()}
                onClick={() => saveCredentials()}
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
              Checks the WABA subscription, phone number, and webhook values.
            </p>
            <div className="flex flex-wrap items-center gap-2">
              <Button
                className="min-h-11"
                loading={verify.isPending}
                onClick={() => verify.mutate()}
                data-testid="meta-graph-verify"
              >
                <RefreshCw className="size-4" aria-hidden />
                {report ? 'Re-check' : 'Verify connection'}
              </Button>
              {report ? (
                <span className="text-xs text-muted-foreground">
                  Last checked {checkedAtLabel(report.checked_at)} (Graph {report.graph_version})
                </span>
              ) : null}
            </div>

            {verify.isError || error ? (
              <p role="alert" className="text-sm text-destructive">
                {verify.isError
                  ? verify.error instanceof ApiError
                    ? verify.error.detail || verify.error.message
                    : 'Verification request failed.'
                  : error}
              </p>
            ) : null}

            {!report && graphStatus.isError && status.data?.connected ? (
              <p role="alert" className="text-sm text-destructive">
                Could not read the current Meta Graph status. Use Verify connection to run the checks.
              </p>
            ) : null}

            {report && reportBadge ? (
              <div className="space-y-3" data-testid="meta-graph-report">
                <div className="flex flex-wrap items-center gap-2">
                  <Badge variant={reportBadge.variant}>{reportBadge.label}</Badge>
                  <Badge variant={report.webhook_ready ? 'secondary' : 'outline'}>
                    {report.webhook_ready ? 'Webhook ready' : 'Webhook not configured'}
                  </Badge>
                </div>

                {failure ? (
                  <div
                    role="alert"
                    className="rounded-lg border border-destructive/40 bg-destructive/5 p-3"
                    data-testid="meta-graph-failure"
                  >
                    <p className="flex items-center gap-2 text-sm font-medium text-destructive">
                      <TriangleAlert className="size-4 shrink-0" aria-hidden />
                      Why this failed
                    </p>
                    <p className="mt-1 text-sm text-muted-foreground">{failure.message}</p>
                    <p className="mt-1 text-xs leading-relaxed text-muted-foreground">
                      <span className="font-medium">What to do next:</span> {failure.nextStep}
                    </p>
                  </div>
                ) : null}

                <details open={!report.ready} className="group rounded-lg border border-border">
                  <summary className="flex cursor-pointer list-none items-center justify-between gap-2 rounded-md px-3.5 py-2.5 text-sm font-medium focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2">
                    Connection details
                    <ChevronDown size={14} aria-hidden className="transition-transform group-open:rotate-180 motion-reduce:transition-none" />
                  </summary>
                  <div className="space-y-3 border-t border-border p-3.5">
                {report.network && (report.network.ipv4_retry || report.network.state === 'failed') ? (
                  <ReportStep
                    title="Network"
                    step={report.network}
                    label={stepLabel(report.network, {
                      ok: 'IPv4 retry used',
                      attention: 'Check',
                      failed: 'IPv4 retry failed',
                      skipped: 'Skipped',
                    })}
                  />
                ) : null}

                <ReportStep
                  title="Subscription to the WABA"
                  step={report.subscription}
                  label={stepLabel(report.subscription, {
                    ok: 'Subscribed',
                    attention: 'Not subscribed',
                    failed: 'Check failed',
                    skipped: 'Skipped',
                  })}
                />

                <ReportStep
                  title="Phone number"
                  step={report.phone_number}
                  label={stepLabel(report.phone_number, {
                    ok: 'Usable',
                    attention: 'Action needed',
                    failed: 'Check failed',
                    skipped: 'Skipped',
                  })}
                >
                  <dl className="grid gap-2 text-sm sm:grid-cols-2">
                    <div>
                      <dt className="text-muted-foreground">Number</dt>
                      <dd className="font-medium">{report.phone_number.display_phone_number || 'Not available'}</dd>
                    </div>
                    <div>
                      <dt className="text-muted-foreground">Display name</dt>
                      <dd className="font-medium">{report.phone_number.verified_name || 'Not available'}</dd>
                    </div>
                    <div>
                      <dt className="text-muted-foreground">Status</dt>
                      <dd className="font-medium">{report.phone_number.status || 'Not reported'}</dd>
                    </div>
                    <div>
                      <dt className="text-muted-foreground">Quality rating</dt>
                      <dd className="font-medium">{report.phone_number.quality_rating || 'Not reported'}</dd>
                    </div>
                    <div>
                      <dt className="text-muted-foreground">Code verification</dt>
                      <dd className="font-medium">{report.phone_number.code_verification_status || 'Not reported'}</dd>
                    </div>
                    <div>
                      <dt className="text-muted-foreground">Numbers on this WABA</dt>
                      <dd className="font-medium">{report.phone_numbers.items.length}</dd>
                    </div>
                  </dl>
                </ReportStep>

                <details className="group rounded-lg border border-border p-4" data-testid="meta-webhook-values">
                  <summary className="flex cursor-pointer list-none items-center justify-between gap-2 rounded-md focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2">
                    <span className="text-sm font-medium">Webhook values for Meta</span>
                    <span className="flex items-center gap-2">
                      <Badge variant={report.webhook.ready ? 'default' : 'secondary'}>
                        {report.webhook.ready ? 'Ready' : 'Needs setup'}
                      </Badge>
                      <ChevronDown size={14} aria-hidden className="transition-transform group-open:rotate-180 motion-reduce:transition-none" />
                    </span>
                  </summary>

                  <div className="mt-3 space-y-1.5">
                    <Label htmlFor="meta-graph-callback">Callback URL</Label>
                    <div className="flex gap-2">
                      <Input id="meta-graph-callback" className="h-11 font-mono text-xs" value={callbackUrl} readOnly />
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
                      <p role="status" className="flex items-start gap-2 text-xs leading-relaxed text-warning">
                        <TriangleAlert className="mt-0.5 size-4 shrink-0" aria-hidden />
                        <span>
                          This install is on localhost, so Meta cannot reach this URL. Put the install behind a
                          public HTTPS domain (or a tunnel), set <code>PUBLIC_BASE_URL</code>, and reload.
                        </span>
                      </p>
                    ) : null}
                  </div>

                  <div className="mt-3 space-y-1.5">
                    <Label htmlFor="meta-graph-verify-token">Verify token</Label>
                    <div className="flex gap-2">
                      <Input
                        id="meta-graph-verify-token"
                        className="h-11 font-mono text-xs"
                        type={revealToken ? 'text' : 'password'}
                        value={report.webhook.verify_token || ''}
                        placeholder={report.webhook.verify_token ? undefined : 'Run Verify connection to generate it'}
                        readOnly
                        autoComplete="off"
                      />
                      <Button
                        type="button"
                        variant="outline"
                        className="h-11 shrink-0"
                        aria-label={revealToken ? 'Hide verify token' : 'Reveal verify token'}
                        aria-pressed={revealToken}
                        onClick={() => setRevealToken((value) => !value)}
                        disabled={!report.webhook.verify_token}
                      >
                        {revealToken ? <EyeOff className="size-4" aria-hidden /> : <Eye className="size-4" aria-hidden />}
                      </Button>
                      <Button
                        type="button"
                        variant="outline"
                        className="h-11 shrink-0"
                        disabled={!report.webhook.verify_token}
                        onClick={() => void copyValue(report.webhook.verify_token || '', 'Verify token')}
                      >
                        <ClipboardCopy className="size-4" aria-hidden />
                        Copy
                      </Button>
                    </div>
                    <p className="text-xs leading-relaxed text-muted-foreground">
                      Paste into Meta, then subscribe the messages field.
                    </p>
                  </div>

                  {!report.webhook.app_secret_configured ? (
                    <p role="status" className="mt-3 flex items-start gap-2 text-xs leading-relaxed text-warning">
                      <TriangleAlert className="mt-0.5 size-4 shrink-0" aria-hidden />
                      <span>
                        <code>META_APP_SECRET</code> is not set on this install, so Meta&apos;s webhook
                        signatures cannot be validated. Add it to the environment and restart the API.
                      </span>
                    </p>
                  ) : null}
                </details>
                  </div>
                </details>
              </div>
            ) : null}
          </TabsContent>
        </Tabs>
      </CardContent>
    </Card>
  );
}

export default GuidedMetaWizard;
