'use client';

import { useEffect, useState, useSyncExternalStore } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import {
  Camera,
  CheckCircle2,
  ClipboardCopy,
  Eye,
  EyeOff,
  RefreshCw,
  TriangleAlert,
  XCircle,
} from 'lucide-react';
import { ApiError, apiFetch } from '@/lib/api';
import { getApiBase } from '@/lib/env';
import { useT } from '@/lib/i18n/use-t';
import { runtimeCallbackUrl } from '@/lib/meta-callback-url';
import {
  callbackNeedsPublicHttps,
  instagramStatusKind,
  isValidInstagramAccessToken,
  isValidInstagramAccountId,
  isValidInstagramPageId,
  type InstagramStatusResponse,
  type InstagramVerifyReport,
} from '@/lib/instagram-setup';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Skeleton } from '@/components/ui/skeleton';

function subscribeOrigin() {
  return () => {};
}

function clientOrigin() {
  return window.location.origin;
}

function serverOrigin() {
  return '';
}

const STEP_ICON = { ok: CheckCircle2, attention: XCircle, failed: XCircle, skipped: XCircle };

export function InstagramSetupPanel({ embedded = false }: { embedded?: boolean }) {
  const { t } = useT();
  const m = t.instagram;
  const queryClient = useQueryClient();
  const [pageId, setPageId] = useState('');
  const [igId, setIgId] = useState('');
  const [accessToken, setAccessToken] = useState('');
  const [fieldErrors, setFieldErrors] = useState<{
    pageId?: string;
    igId?: string;
    accessToken?: string;
  }>({});
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [report, setReport] = useState<InstagramVerifyReport | null>(null);
  const [revealToken, setRevealToken] = useState(false);
  const [copied, setCopied] = useState('');
  const origin = useSyncExternalStore(subscribeOrigin, clientOrigin, serverOrigin);

  const status = useQuery({
    queryKey: ['meta-instagram'],
    queryFn: () => apiFetch<InstagramStatusResponse>('/api/integrations/meta/instagram'),
    retry: false,
    staleTime: 10_000,
  });

  useEffect(() => {
    const savedPage = status.data?.page_id;
    if (savedPage) setPageId((current) => current || savedPage);
    const savedIg = status.data?.ig_id ?? status.data?.instagram_user_id ?? status.data?.asset_id;
    if (savedIg) setIgId((current) => current || savedIg);
  }, [status.data?.page_id, status.data?.ig_id, status.data?.instagram_user_id, status.data?.asset_id]);

  const save = useMutation({
    mutationFn: (payload: { page_id: string; ig_id: string; access_token: string }) =>
      apiFetch<InstagramStatusResponse & { saved: boolean }>('/api/integrations/meta/instagram/save', {
        method: 'POST',
        body: JSON.stringify(payload),
      }),
    onSuccess: (data) => {
      setAccessToken('');
      setFieldErrors({});
      setError('');
      setReport(null);
      setNotice(data.verified ? m.verified : m.saved);
      queryClient.setQueryData(['meta-instagram'], data);
      void queryClient.invalidateQueries({ queryKey: ['meta-instagram'] });
      void queryClient.invalidateQueries({ queryKey: ['meta-channel'] });
    },
    onError: (cause) => {
      setAccessToken('');
      setNotice('');
      const detail = cause instanceof ApiError ? cause.detail || cause.message : '';
      if (cause instanceof ApiError && cause.status === 422 && detail.includes('access_token')) {
        setFieldErrors({ accessToken: m.errors.accessToken });
        setError('');
      } else if (
        cause instanceof ApiError &&
        cause.status === 422 &&
        (detail.includes('ig_id') || detail.includes('instagram_user_id'))
      ) {
        setFieldErrors({ igId: m.errors.igId });
        setError('');
      } else if (cause instanceof ApiError && cause.status === 422 && detail.includes('page_id')) {
        setFieldErrors({ pageId: m.errors.pageId });
        setError('');
      } else {
        setError(m.errors.save);
      }
    },
  });

  const verify = useMutation({
    mutationFn: () =>
      apiFetch<InstagramVerifyReport>('/api/integrations/meta/instagram/verify', { method: 'POST' }),
    onSuccess: (data) => {
      setReport(data);
      setError('');
      setNotice(data.ready ? m.verified : m.verificationNeededNotice);
      queryClient.setQueryData<InstagramStatusResponse>(['meta-instagram'], (current) =>
        current
          ? {
              ...current,
              connected: true,
              verified: data.ready,
              readiness: data.ready ? 'ready' : 'verification_required',
            }
          : current,
      );
      void queryClient.invalidateQueries({ queryKey: ['meta-instagram'] });
      void queryClient.invalidateQueries({ queryKey: ['meta-channel'] });
      void queryClient.invalidateQueries({ queryKey: ['inbox-capabilities'] });
    },
    onError: () => {
      setNotice('');
      setError(m.errors.verify);
      void queryClient.invalidateQueries({ queryKey: ['meta-instagram'] });
    },
  });

  function submitSave() {
    setError('');
    setNotice('');
    const next: { pageId?: string; igId?: string; accessToken?: string } = {};
    if (!isValidInstagramPageId(pageId)) next.pageId = m.errors.pageId;
    if (!isValidInstagramAccountId(igId)) next.igId = m.errors.igId;
    if (!isValidInstagramAccessToken(accessToken)) next.accessToken = m.errors.accessToken;
    setFieldErrors(next);
    if (Object.keys(next).length) return;
    save.mutate({ page_id: pageId.trim(), ig_id: igId.trim(), access_token: accessToken.trim() });
  }

  async function copyValue(value: string, key: string) {
    try {
      await navigator.clipboard.writeText(value);
      setCopied(key);
      window.setTimeout(() => setCopied(''), 2000);
    } catch {
      setCopied('');
    }
  }

  const data = status.data;
  const kind = instagramStatusKind(data);
  const badgeVariant = kind === 'connected' ? 'default' : kind === 'verification_needed' ? 'secondary' : 'outline';
  const badgeLabel =
    status.isPending
      ? m.status.checking
      : kind === 'connected'
        ? m.status.connected
        : kind === 'verification_needed'
          ? m.status.verificationNeeded
          : m.status.notConnected;
  const webhook = report?.webhook ?? data?.webhook;
  const callbackUrl = webhook
    ? runtimeCallbackUrl(
        { callback_url: webhook.callback_url, origin_configured: webhook.origin_configured },
        origin,
        getApiBase(),
      )
    : origin
      ? runtimeCallbackUrl(
          { callback_url: `${origin}/api/meta/webhook`, origin_configured: false },
          origin,
          getApiBase(),
        )
      : '';
  const verifyToken = webhook?.verify_token ?? null;
  const localCallbackWarning = callbackUrl ? callbackNeedsPublicHttps(callbackUrl) : false;

  const reportRows = report
    ? [
        { key: 'asset' as const, label: m.report.asset, step: report.asset },
        { key: 'permissions' as const, label: m.report.permissions, step: report.permissions },
        { key: 'subscription' as const, label: m.report.subscription, step: report.subscription },
        {
          key: 'webhook' as const,
          label: m.report.webhook,
          step: {
            state: report.webhook.ready ? ('ok' as const) : ('attention' as const),
            ok: report.webhook.ready,
            detail: report.webhook.ready ? m.report.webhookReady : m.report.webhookNotReady,
            next_step: null,
          },
        },
      ]
    : [];

  const containerClass = embedded
    ? 'space-y-4 border-t border-border pt-5'
    : 'rounded-[var(--radius-card)] border border-border bg-card p-5 sm:p-6';

  return (
    <section
      aria-labelledby="instagram-setup-title"
      className={containerClass}
      data-testid="instagram-setup"
    >
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 id="instagram-setup-title" className="flex items-center gap-2 text-base font-semibold">
          <Camera className="size-4 text-primary" aria-hidden />
          {m.title}
        </h2>
        <Badge variant={badgeVariant} data-testid="instagram-status-badge">
          {badgeLabel}
        </Badge>
      </div>

      {status.isPending ? (
        <div className="mt-4 space-y-3">
          <Skeleton className="h-10 w-full" />
          <Skeleton className="h-10 w-full" />
        </div>
      ) : status.isError ? (
        <div role="alert" className="mt-4 flex flex-wrap items-center gap-3 text-sm text-destructive">
          <span>{m.errors.load}</span>
          <Button type="button" variant="outline" className="min-h-10" onClick={() => void status.refetch()}>
            <RefreshCw className="size-4" aria-hidden />
            {m.errors.retry}
          </Button>
        </div>
      ) : (
        <div className="mt-4 space-y-4">
          <div className="grid gap-4 sm:grid-cols-2">
            <div className="space-y-1.5">
              <Label htmlFor="instagram-page-id">{m.fields.pageId}</Label>
              <Input
                id="instagram-page-id"
                className="h-10 font-mono text-[13px]"
                inputMode="numeric"
                autoComplete="off"
                placeholder={m.fields.pageIdPlaceholder}
                value={pageId}
                onChange={(event) => setPageId(event.target.value)}
                aria-invalid={fieldErrors.pageId ? true : undefined}
                aria-describedby={fieldErrors.pageId ? 'instagram-page-id-error' : undefined}
                data-testid="instagram-page-id"
              />
              {fieldErrors.pageId ? (
                <p id="instagram-page-id-error" className="text-xs text-destructive">
                  {fieldErrors.pageId}
                </p>
              ) : null}
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="instagram-ig-id">{m.fields.igId}</Label>
              <Input
                id="instagram-ig-id"
                className="h-10 font-mono text-[13px]"
                inputMode="numeric"
                autoComplete="off"
                placeholder={m.fields.igIdPlaceholder}
                value={igId}
                onChange={(event) => setIgId(event.target.value)}
                aria-invalid={fieldErrors.igId ? true : undefined}
                aria-describedby={fieldErrors.igId ? 'instagram-ig-id-error' : undefined}
                data-testid="instagram-ig-id"
              />
              {fieldErrors.igId ? (
                <p id="instagram-ig-id-error" className="text-xs text-destructive">
                  {fieldErrors.igId}
                </p>
              ) : null}
            </div>
          </div>

          <div className="space-y-1.5">
            <Label htmlFor="instagram-access-token">{m.fields.accessToken}</Label>
            <Input
              id="instagram-access-token"
              className="h-10 font-mono text-[13px]"
              type="password"
              autoComplete="new-password"
              placeholder={m.fields.accessTokenPlaceholder}
              value={accessToken}
              onChange={(event) => setAccessToken(event.target.value)}
              aria-invalid={fieldErrors.accessToken ? true : undefined}
              aria-describedby={
                fieldErrors.accessToken
                  ? 'instagram-access-token-error'
                  : 'instagram-access-token-hint'
              }
              data-testid="instagram-access-token"
            />
            <p id="instagram-access-token-hint" className="text-xs text-muted-foreground">
              {m.fields.accessTokenHint}
            </p>
            {fieldErrors.accessToken ? (
              <p id="instagram-access-token-error" className="text-xs text-destructive">
                {fieldErrors.accessToken}
              </p>
            ) : null}
          </div>

          <div className="grid gap-4 sm:grid-cols-2">
            <div className="space-y-1.5">
              <Label htmlFor="instagram-callback-url">{m.callback.label}</Label>
              <div className="flex gap-2">
                <Input
                  id="instagram-callback-url"
                  className="h-10 min-w-0 flex-1 font-mono text-xs"
                  value={callbackUrl}
                  readOnly
                  data-testid="instagram-callback-url"
                />
                <Button
                  type="button"
                  variant="outline"
                  className="h-10 shrink-0"
                  disabled={!callbackUrl}
                  onClick={() => void copyValue(callbackUrl, 'callback')}
                >
                  <ClipboardCopy className="size-4" aria-hidden />
                  {copied === 'callback' ? m.callback.copied : m.callback.copy}
                </Button>
              </div>
              {localCallbackWarning ? (
                <p role="status" className="flex items-start gap-1.5 text-xs leading-relaxed text-warning">
                  <TriangleAlert className="mt-0.5 size-3.5 shrink-0" aria-hidden />
                  <span>{m.callback.localWarning}</span>
                </p>
              ) : null}
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="instagram-verify-token">{m.verifyToken.label}</Label>
              <div className="flex gap-2">
                <Input
                  id="instagram-verify-token"
                  className="h-10 min-w-0 flex-1 font-mono text-xs"
                  type={revealToken ? 'text' : 'password'}
                  value={verifyToken ?? ''}
                  readOnly
                  data-testid="instagram-verify-token"
                />
                <Button
                  type="button"
                  variant="outline"
                  size="icon"
                  className="size-10 shrink-0"
                  aria-label={revealToken ? m.verifyToken.hide : m.verifyToken.show}
                  title={revealToken ? m.verifyToken.hide : m.verifyToken.show}
                  onClick={() => setRevealToken((open) => !open)}
                >
                  {revealToken ? <EyeOff className="size-4" aria-hidden /> : <Eye className="size-4" aria-hidden />}
                </Button>
                <Button
                  type="button"
                  variant="outline"
                  className="h-10 shrink-0"
                  disabled={!verifyToken}
                  onClick={() => verifyToken && void copyValue(verifyToken, 'token')}
                >
                  <ClipboardCopy className="size-4" aria-hidden />
                  {copied === 'token' ? m.callback.copied : m.callback.copy}
                </Button>
              </div>
            </div>
          </div>

          {error ? (
            <p role="alert" className="text-sm text-destructive">
              {error}
            </p>
          ) : null}
          {notice ? (
            <p role="status" className="text-sm text-muted-foreground">
              {notice}
            </p>
          ) : null}

          <div className="flex flex-wrap items-center gap-2">
            <Button
              type="button"
              variant={data?.connected ? 'outline' : 'default'}
              className="min-h-10"
              loading={save.isPending}
              disabled={save.isPending || verify.isPending}
              onClick={() => submitSave()}
              data-testid="instagram-save"
            >
              {save.isPending ? m.actions.saving : m.actions.save}
            </Button>
            <Button
              type="button"
              className="min-h-10"
              loading={verify.isPending}
              disabled={!data?.connected || verify.isPending || save.isPending}
              onClick={() => verify.mutate()}
              data-testid="instagram-verify"
            >
              <RefreshCw className="size-4" aria-hidden />
              {verify.isPending ? m.actions.verifying : m.actions.verify}
            </Button>
          </div>

          {report ? (
            <div className="space-y-2" data-testid="instagram-verify-report">
              <h3 className="text-sm font-semibold">{m.report.title}</h3>
              <p className="text-xs text-muted-foreground">
                {m.report.lastChecked
                  .replace('{when}', new Date(report.checked_at).toLocaleString())
                  .replace('{version}', report.graph_version)}
              </p>
              <ul className="divide-y divide-border border-y border-border">
                {reportRows.map((row) => {
                  const Icon = STEP_ICON[row.step.state] ?? XCircle;
                  const stateLabel =
                    row.step.state === 'ok'
                      ? m.report.ok
                      : row.step.state === 'attention'
                        ? m.report.attention
                        : row.step.state === 'failed'
                          ? m.report.failed
                          : m.report.skipped;
                  const missing =
                    row.key === 'permissions' && row.step.missing?.length
                      ? m.report.missingPermissions.replace('{list}', row.step.missing.join(', '))
                      : '';
                  const subscriptionSummary =
                    row.key === 'subscription' && row.step.ok
                      ? [
                          m.report.apps.replace('{count}', String(row.step.apps?.length ?? 0)),
                          m.report.fields.replace(
                            '{list}',
                            row.step.subscribed_fields?.length
                              ? row.step.subscribed_fields.join(', ')
                              : m.report.none,
                          ),
                        ].join(' · ')
                      : '';
                  return (
                    <li key={row.key} className="flex items-start gap-3 py-2.5" data-step={row.key}>
                      <Icon
                        className={
                          row.step.ok
                            ? 'mt-0.5 size-4 shrink-0 text-primary'
                            : 'mt-0.5 size-4 shrink-0 text-destructive'
                        }
                        aria-hidden
                      />
                      <div className="min-w-0 space-y-1">
                        <p className="text-sm font-medium">
                          {row.label}{' '}
                          <span className="text-xs font-normal text-muted-foreground">· {stateLabel}</span>
                        </p>
                        {missing ? <p className="text-sm text-muted-foreground">{missing}</p> : null}
                        {subscriptionSummary ? (
                          <p className="text-sm text-muted-foreground">{subscriptionSummary}</p>
                        ) : null}
                        {row.step.detail ? (
                          <p className="break-words text-sm text-muted-foreground">{row.step.detail}</p>
                        ) : null}
                        {row.step.next_step ? (
                          <p className="break-words text-xs leading-relaxed text-muted-foreground">
                            {row.step.next_step}
                          </p>
                        ) : null}
                      </div>
                    </li>
                  );
                })}
              </ul>
            </div>
          ) : null}
        </div>
      )}
    </section>
  );
}
