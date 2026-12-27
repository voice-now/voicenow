'use client';

import { useCallback, useEffect, useState, useSyncExternalStore } from 'react';
import {
  Camera,
  CheckCircle2,
  ExternalLink,
  MessageCircle,
  MessagesSquare,
  RefreshCw,
  ShieldCheck,
  TriangleAlert,
  Unplug,
} from 'lucide-react';
import { toast } from 'sonner';
import { Alert, AlertDescription } from '@/components/ui/alert';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from '@/components/ui/card';
import {
  MetaChannelMode,
  type MetaSignupMode,
} from '@/components/integrations/meta-channel-mode';
import { ApiError, apiFetch } from '@/lib/api';
import type { MetaHubSocialDict } from '@/lib/i18n/dictionaries/meta-hub-social.id';
import { metaSignupLabel } from '@/lib/i18n/dictionaries/meta-signup';
import { useT } from '@/lib/i18n/use-t';
import { disconnectChannel } from '@/lib/onboarding';

export type HubMetaStatus = {
  connected?: boolean;
  active?: boolean;
  verified?: boolean;
  readiness?: string;
  reconnect_required?: boolean;
  enabled?: boolean;
  byo_enabled?: boolean;
  hub_configured?: boolean;
  coexistence_enabled?: boolean;
  mode?: MetaSignupMode | null;
  source?: string | null;
  app_id?: string | null;
  waba_id?: string | null;
  phone_number_id?: string | null;
  phone_suffix?: string | null;
};

type HandoffResponse = {
  configured: boolean;
  url: string;
  workspace_id: string;
  mode: MetaSignupMode;
  expires_at: string;
  expires_in: number;
};

const COPY = {
  en: {
    title: 'Connect WhatsApp via Meta Hub',
    lead: 'Authorize your WhatsApp Business Account through the configured Meta Hub without pasting system tokens manually.',
    connectedBanner: 'WhatsApp connection completed through Meta Hub.',
    reconnectPrompt: 'Reconnection is required. Continue in Meta Hub with the same channel mode.',
    statusConnected: 'Connected',
    statusPending: 'Activation pending',
    statusDisconnected: 'Not connected',
    phoneLabel: 'Phone ID suffix',
    wabaLabel: 'WABA ID',
    modeLabel: 'Connection mode',
    standardOnlyTitle: 'WhatsApp Cloud API (API-only number)',
    standardOnlyBody: 'Connect a number managed directly through Meta Hub for automated chat and voice notes.',
    continueMeta: 'Continue in Meta Hub',
    connecting: 'Opening Meta Hub…',
    reconnectAction: 'Reconnect / switch mode',
    hideReconnect: 'Cancel reconnect',
    refresh: 'Refresh status',
    disconnect: 'Disconnect',
    disconnectConfirm: 'WhatsApp channel disconnected.',
    handoffError: 'Could not start Meta Hub handoff.',
    disconnectError: 'Could not disconnect WhatsApp.',
  },
  id: {
    title: 'Hubungkan WhatsApp via Meta Hub',
    lead: 'Tautkan akun WhatsApp Business melalui Meta Hub yang terkonfigurasi tanpa menempelkan token sistem secara manual.',
    connectedBanner: 'Koneksi WhatsApp selesai melalui Meta Hub.',
    reconnectPrompt: 'Diperlukan penautan ulang. Lanjutkan di Meta Hub dengan mode kanal yang sama.',
    statusConnected: 'Terhubung',
    statusPending: 'Menunggu aktivasi',
    statusDisconnected: 'Belum terhubung',
    phoneLabel: 'Akhiran ID nomor',
    wabaLabel: 'WABA ID',
    modeLabel: 'Mode koneksi',
    standardOnlyTitle: 'WhatsApp Cloud API (nomor khusus API)',
    standardOnlyBody: 'Hubungkan nomor yang dikelola lewat Meta Hub untuk balasan chat dan pesan suara otomatis.',
    continueMeta: 'Lanjutkan di Meta Hub',
    connecting: 'Membuka Meta Hub…',
    reconnectAction: 'Hubungkan ulang / ganti mode',
    hideReconnect: 'Batal',
    refresh: 'Periksa status',
    disconnect: 'Putuskan koneksi',
    disconnectConfirm: 'Koneksi WhatsApp diputuskan.',
    handoffError: 'Tidak dapat memulai tautan Meta Hub.',
    disconnectError: 'Gagal memutuskan koneksi WhatsApp.',
  },
} as const;

function parseApiErrorDetail(err: unknown, fallback: string): string {
  if (err instanceof ApiError) {
    try {
      const parsed = JSON.parse(err.detail) as { detail?: string };
      if (typeof parsed.detail === 'string' && parsed.detail.trim()) {
        return parsed.detail;
      }
    } catch {
      if (err.detail.trim()) return err.detail;
    }
  }
  return fallback;
}

function subscribeEmpty(): () => void {
  return () => {};
}

function clientSearch(): string {
  return typeof window === 'undefined' ? '' : window.location.search;
}

function serverSearch(): string {
  return '';
}

/**
 * 1-Click Meta Embedded Signup panel backed by a configured Meta Hub.
 *
 * Rendered instead of manual BYO token inputs when ``META_HUB_URL`` and
 * ``META_HUB_SHARED_SECRET`` are configured on the server.
 */
export function MetaHubConnect({
  status,
  compact = false,
  flat = false,
  onRefresh,
  navigate = (url: string) => {
    window.location.assign(url);
  },
}: {
  status: HubMetaStatus;
  compact?: boolean;
  flat?: boolean;
  onRefresh?: () => Promise<void> | void;
  navigate?: (url: string) => void;
}) {
  const { locale } = useT();
  const c = locale === 'id' ? COPY.id : COPY.en;
  const search = useSyncExternalStore(subscribeEmpty, clientSearch, serverSearch);
  const searchParams = new URLSearchParams(search);
  const justConnected = searchParams.get('connected') === '1';
  const reauthRequested = searchParams.get('reauth') === '1';

  const coexistenceAllowed = status.coexistence_enabled !== false;
  const [selectedMode, setSelectedMode] = useState<MetaSignupMode | null>(
    status.mode ?? null,
  );
  const [reconnectOverride, setReconnectOverride] = useState<boolean | null>(null);
  const [busy, setBusy] = useState(false);
  const [disconnecting, setDisconnecting] = useState(false);
  const [error, setError] = useState('');

  const connected = Boolean(status.connected);
  const showReconnect =
    reconnectOverride ?? Boolean(status.reconnect_required || reauthRequested);
  const modeToSend: MetaSignupMode | null = coexistenceAllowed
    ? selectedMode ?? status.mode ?? null
    : 'standard';
  const displayedMode: MetaSignupMode | null = modeToSend;

  async function launchHandoff() {
    if (!modeToSend || busy) return;
    setBusy(true);
    setError('');
    try {
      const response = await apiFetch<HandoffResponse>(
        `/api/integrations/meta/hub-handoff?mode=${encodeURIComponent(modeToSend)}`,
      );
      const target = new URL(response.url);
      if (target.protocol !== 'https:' && target.protocol !== 'http:') {
        throw new Error('Unsupported handoff URL protocol');
      }
      navigate(target.href);
    } catch (err) {
      setError(parseApiErrorDetail(err, c.handoffError));
      setBusy(false);
    }
  }

  async function handleDisconnect() {
    if (disconnecting) return;
    setDisconnecting(true);
    setError('');
    try {
      await disconnectChannel();
      toast.success(c.disconnectConfirm);
      await onRefresh?.();
    } catch (err) {
      setError(parseApiErrorDetail(err, c.disconnectError));
    } finally {
      setDisconnecting(false);
    }
  }

  const activeBadge = connected ? (
    status.reconnect_required ? (
      <Badge variant="outline">{c.statusPending}</Badge>
    ) : (
      <Badge variant="default">{c.statusConnected}</Badge>
    )
  ) : (
    <Badge variant="outline">{c.statusDisconnected}</Badge>
  );

  const modeBadgeLabel =
    status.mode === 'coexistence'
      ? metaSignupLabel('modeCoexistenceBadge', locale)
      : metaSignupLabel('modeStandardBadge', locale);

  const body = (
    <div className="space-y-4">
      {justConnected && connected ? (
        <Alert>
          <CheckCircle2 className="size-4 text-primary" aria-hidden />
          <AlertDescription>{c.connectedBanner}</AlertDescription>
        </Alert>
      ) : null}

      {status.reconnect_required ? (
        <Alert variant="destructive">
          <TriangleAlert className="size-4" aria-hidden />
          <AlertDescription>{c.reconnectPrompt}</AlertDescription>
        </Alert>
      ) : null}

      {connected ? (
        <div className="space-y-4">
          <dl className="grid gap-3 text-sm sm:grid-cols-3">
            <div>
              <dt className="text-xs text-muted-foreground">{c.modeLabel}</dt>
              <dd className="mt-1 font-medium">{modeBadgeLabel}</dd>
            </div>
            <div>
              <dt className="text-xs text-muted-foreground">{c.phoneLabel}</dt>
              <dd className="mt-1 font-mono tabular-nums">
                {status.phone_suffix ? `••••${status.phone_suffix}` : '—'}
              </dd>
            </div>
            <div>
              <dt className="text-xs text-muted-foreground">{c.wabaLabel}</dt>
              <dd className="mt-1 font-mono tabular-nums">
                {status.waba_id || '—'}
              </dd>
            </div>
          </dl>

          <p className="text-sm text-muted-foreground">
            {status.mode === 'coexistence'
              ? metaSignupLabel('statusCoexistence', locale)
              : metaSignupLabel('statusStandard', locale)}
          </p>

          <div className="flex flex-wrap gap-2">
            {onRefresh ? (
              <Button
                type="button"
                variant="outline"
                className="min-h-10"
                onClick={() => void onRefresh()}
              >
                <RefreshCw className="size-4" aria-hidden />
                {c.refresh}
              </Button>
            ) : null}
            <Button
              type="button"
              variant="outline"
              className="min-h-10"
              onClick={() => setReconnectOverride(!showReconnect)}
            >
              {showReconnect ? c.hideReconnect : c.reconnectAction}
            </Button>
            <Button
              type="button"
              variant="ghost"
              className="min-h-10 text-destructive"
              loading={disconnecting}
              onClick={() => void handleDisconnect()}
            >
              <Unplug className="size-4" aria-hidden />
              {c.disconnect}
            </Button>
          </div>
        </div>
      ) : null}

      {!connected || showReconnect ? (
        <div className="space-y-4">
          {coexistenceAllowed ? (
            <MetaChannelMode
              value={displayedMode}
              onSelect={(mode) => {
                setSelectedMode(mode);
                setError('');
              }}
            />
          ) : (
            <div className="space-y-1">
              <p className="text-sm font-medium">{c.standardOnlyTitle}</p>
              <p className="text-sm text-muted-foreground">{c.standardOnlyBody}</p>
            </div>
          )}

          <div className="flex flex-wrap items-center gap-2">
            <Button
              type="button"
              className="min-h-11"
              loading={busy}
              disabled={!modeToSend || busy}
              onClick={() => void launchHandoff()}
              data-testid="meta-hub-connect-cta"
            >
              {busy ? c.connecting : c.continueMeta}
              <ExternalLink className="size-4" aria-hidden />
            </Button>
          </div>
        </div>
      ) : null}

      {error ? (
        <p role="alert" className="text-sm text-destructive">
          {error}
        </p>
      ) : null}
    </div>
  );

  if (flat) {
    return (
      <section className="space-y-4" data-testid="meta-hub-connect">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="space-y-1">
            <h2 className="flex items-center gap-2 text-base font-semibold">
              <ShieldCheck className="size-4 text-primary" aria-hidden />
              {c.title}
            </h2>
            <p className="text-sm text-muted-foreground">{c.lead}</p>
          </div>
          {activeBadge}
        </div>
        {body}
      </section>
    );
  }

  return (
    <Card className="shadow-none" data-testid="meta-hub-connect">
      <CardHeader className={compact ? 'p-5 pb-3' : undefined}>
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <CardTitle className="flex items-center gap-2 text-base">
              <ShieldCheck className="size-4 text-primary" aria-hidden />
              {c.title}
            </CardTitle>
            <CardDescription className="mt-1 max-w-2xl">
              {c.lead}
            </CardDescription>
          </div>
          {activeBadge}
        </div>
      </CardHeader>
      <CardContent className={compact ? 'p-5 pt-0' : undefined}>
        {body}
      </CardContent>
    </Card>
  );
}

type SocialChannel = 'messenger' | 'instagram';

export type HubSocialRoute = {
  channel: SocialChannel | string;
  asset_id: string;
  asset_name?: string | null;
  asset_handle?: string | null;
  display_name?: string | null;
  parent_asset_id?: string | null;
  token_kind?: string | null;
  mode?: string | null;
  status?: string | null;
  route_status?: string | null;
  granted_scopes?: string[];
  token_expires_at?: string | null;
  reauth_due_at?: string | null;
  has_credentials?: boolean;
  local_connected?: boolean;
  local_verified?: boolean;
  local_status?: string | null;
  local?: {
    connected?: boolean;
    verified?: boolean;
    asset_id?: string | null;
    display_name?: string | null;
    readiness?: string | null;
    matches_local?: boolean;
    [key: string]: unknown;
  };
};

export type HubSocialStatus = {
  configured?: boolean;
  mode?: string;
  workspace_id?: string;
  routes?: HubSocialRoute[];
  local?: Record<string, Record<string, unknown>>;
  count?: number;
};

const SOCIAL_COPY = {
  en: {
    title: 'Messenger & Instagram',
    connect: 'Connect Messenger & Instagram',
    connecting: 'Opening Meta Hub…',
    reconnect: 'Reconnect',
    reconnectAll: 'Add or reconnect',
    disconnect: 'Disconnect',
    disconnecting: 'Disconnecting…',
    refresh: 'Refresh status',
    status: {
      connected: 'Connected',
      reauthRequired: 'Reconnect required',
      disabled: 'Disconnected',
      pending: 'Activation pending',
      unknown: 'Status unavailable',
    },
    channels: { messenger: 'Messenger', instagram: 'Instagram DM' },
    handoffError: 'Could not start Meta Hub handoff.',
    disconnectConfirm: 'Channel disconnected.',
    disconnectError: 'Could not disconnect the channel.',
    loadError: 'Messenger & Instagram status could not be loaded.',
  },
  id: {
    title: 'Messenger & Instagram',
    connect: 'Hubungkan Messenger & Instagram',
    connecting: 'Membuka Meta Hub…',
    reconnect: 'Hubungkan ulang',
    reconnectAll: 'Tambah atau hubungkan ulang',
    disconnect: 'Putuskan koneksi',
    disconnecting: 'Memutuskan…',
    refresh: 'Periksa status',
    status: {
      connected: 'Terhubung',
      reauthRequired: 'Perlu penautan ulang',
      disabled: 'Terputus',
      pending: 'Menunggu aktivasi',
      unknown: 'Status tidak diketahui',
    },
    channels: { messenger: 'Messenger', instagram: 'Instagram DM' },
    handoffError: 'Tidak dapat memulai tautan Meta Hub.',
    disconnectConfirm: 'Koneksi kanal diputuskan.',
    disconnectError: 'Gagal memutuskan koneksi kanal.',
    loadError: 'Status Messenger & Instagram tidak dapat dimuat.',
  },
} as const;

function socialRouteBadge(
  route: HubSocialRoute,
  copy: MetaHubSocialDict,
): {
  label: string;
  variant: 'default' | 'secondary' | 'outline' | 'destructive';
} {
  const status = String(route.status || route.route_status || 'unknown');
  if (status === 'active') {
    return { label: copy.status.connected, variant: 'default' };
  }
  if (status === 'reauth_required' || status === 'expired') {
    return { label: copy.status.reauthRequired, variant: 'secondary' };
  }
  if (status === 'disabled') {
    return { label: copy.status.disabled, variant: 'outline' };
  }
  if (status === 'pending_bind' || status === 'bind_failed') {
    return { label: copy.status.pending, variant: 'secondary' };
  }
  return { label: copy.status.unknown, variant: 'outline' };
}

function socialAssetLabel(
  route: HubSocialRoute,
  channelLabel: string,
): string {
  const handle = (route.asset_handle || '').trim();
  const name = (route.asset_name || route.display_name || '').trim();
  if (name) return name;
  if (handle) return `@${handle.replace(/^@/, '')}`;
  return channelLabel;
}

function socialAssetDetail(route: HubSocialRoute, channelLabel: string): string {
  const handle = (route.asset_handle || '').trim();
  if (handle) return handle.startsWith('@') ? handle : `@${handle}`;
  return `${channelLabel} · ${route.asset_id}`;
}

/**
 * Managed Cloud Social (Messenger + Page-linked Instagram DM) connect, status
 * and disconnect surface. Flat layout: one header, one flat route list, no
 * nested cards or decorative helper copy.
 */
export function MetaHubSocialConnect({
  status,
  loading = false,
  error,
  onRefresh,
  navigate = (url: string) => {
    window.location.assign(url);
  },
  embedded = false,
}: {
  status?: HubSocialStatus;
  loading?: boolean;
  error?: string;
  onRefresh?: () => Promise<void> | void;
  navigate?: (url: string) => void;
  embedded?: boolean;
}) {
  const { locale } = useT();
  const c: MetaHubSocialDict =
    locale === 'id' ? SOCIAL_COPY.id : SOCIAL_COPY.en;
  const [busy, setBusy] = useState(false);
  const [disconnecting, setDisconnecting] = useState('');
  const [actionError, setActionError] = useState('');

  const routes = status?.routes ?? [];
  const connectedCount = routes.filter(
    (route) => String(route.status || route.route_status) === 'active',
  ).length;

  async function launchHandoff() {
    if (busy) return;
    setBusy(true);
    setActionError('');
    try {
      const response = await apiFetch<HandoffResponse>(
        '/api/integrations/meta/hub-handoff?mode=social',
      );
      const target = new URL(response.url);
      if (target.protocol !== 'https:' && target.protocol !== 'http:') {
        throw new Error('Unsupported handoff URL protocol');
      }
      navigate(target.href);
    } catch (err) {
      setActionError(parseApiErrorDetail(err, c.handoffError));
      setBusy(false);
    }
  }

  async function disconnectRoute(route: HubSocialRoute) {
    const key = `${route.channel}:${route.asset_id}`;
    if (disconnecting) return;
    setDisconnecting(key);
    setActionError('');
    try {
      await apiFetch('/api/integrations/meta/hub-social/disconnect', {
        method: 'POST',
        body: JSON.stringify({
          channel: route.channel,
          asset_id: route.asset_id,
        }),
      });
      toast.success(c.disconnectConfirm);
      await onRefresh?.();
    } catch (err) {
      setActionError(parseApiErrorDetail(err, c.disconnectError));
    } finally {
      setDisconnecting('');
    }
  }

  const containerClass = embedded
    ? 'space-y-4 border-t border-border pt-5'
    : 'rounded-[var(--radius-card)] border border-border bg-card p-5 sm:p-6';
  const shownError = actionError || error || '';

  return (
    <section
      className={containerClass}
      data-testid="meta-hub-social"
      aria-labelledby="meta-hub-social-title"
    >
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2
          id="meta-hub-social-title"
          className="flex items-center gap-2 text-base font-semibold"
        >
          <MessagesSquare className="size-4 text-primary" aria-hidden />
          {c.title}
        </h2>
        <div className="flex items-center gap-2">
          {loading ? null : (
            <Badge variant={connectedCount > 0 ? 'default' : 'outline'}>
              {connectedCount > 0
                ? `${connectedCount} ${c.status.connected}`
                : c.status.disabled}
            </Badge>
          )}
        </div>
      </div>

      {loading ? (
        <div className="space-y-3" aria-busy="true" data-testid="meta-hub-social-loading">
          <div className="h-10 w-full animate-pulse rounded-[8px] bg-muted" />
          <div className="h-10 w-full animate-pulse rounded-[8px] bg-muted" />
        </div>
      ) : (
        <div className="space-y-4">
          {routes.length > 0 ? (
            <div
              className="divide-y divide-border border-y border-border"
              data-testid="meta-hub-social-routes"
            >
              {routes.map((route) => {
                const channel = route.channel === 'instagram' ? 'instagram' : 'messenger';
                const channelLabel = c.channels[channel];
                const badge = socialRouteBadge(route, c);
                const key = `${route.channel}:${route.asset_id}`;
                const Icon = channel === 'instagram' ? Camera : MessageCircle;
                return (
                  <div
                    key={key}
                    className="flex flex-wrap items-center justify-between gap-3 py-3.5"
                    data-testid={`meta-hub-social-route-${channel}`}
                  >
                    <div className="flex min-w-0 items-center gap-3">
                      <span
                        aria-hidden
                        className="flex size-8 shrink-0 items-center justify-center rounded-[8px] bg-accent text-primary"
                      >
                        <Icon className="size-4" />
                      </span>
                      <div className="min-w-0">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="truncate text-sm font-medium">
                            {socialAssetLabel(route, channelLabel)}
                          </span>
                          <Badge variant={badge.variant} data-testid="meta-hub-social-status">
                            {badge.label}
                          </Badge>
                        </div>
                        <p className="mt-0.5 truncate font-mono text-xs tabular-nums text-muted-foreground">
                          {socialAssetDetail(route, channelLabel)}
                        </p>
                      </div>
                    </div>
                    <div className="flex flex-wrap items-center gap-2">
                      <Button
                        type="button"
                        variant="outline"
                        className="min-h-10"
                        loading={busy}
                        disabled={busy}
                        onClick={() => void launchHandoff()}
                        data-testid={`meta-hub-social-reconnect-${channel}`}
                      >
                        <RefreshCw className="size-4" aria-hidden />
                        {c.reconnect}
                      </Button>
                      <Button
                        type="button"
                        variant="ghost"
                        className="min-h-10 text-destructive"
                        loading={disconnecting === key}
                        disabled={Boolean(disconnecting)}
                        onClick={() => void disconnectRoute(route)}
                        data-testid={`meta-hub-social-disconnect-${channel}`}
                      >
                        <Unplug className="size-4" aria-hidden />
                        {disconnecting === key ? c.disconnecting : c.disconnect}
                      </Button>
                    </div>
                  </div>
                );
              })}
            </div>
          ) : null}

          <div className="flex flex-wrap items-center gap-2">
            <Button
              type="button"
              variant={routes.length > 0 ? 'outline' : 'default'}
              className="min-h-11"
              loading={busy}
              disabled={busy}
              onClick={() => void launchHandoff()}
              data-testid="meta-hub-social-connect"
            >
              {busy ? c.connecting : c.connect}
              <ExternalLink className="size-4" aria-hidden />
            </Button>
            {onRefresh ? (
              <Button
                type="button"
                variant="ghost"
                className="min-h-11"
                onClick={() => void onRefresh()}
                data-testid="meta-hub-social-refresh"
              >
                <RefreshCw className="size-4" aria-hidden />
                {c.refresh}
              </Button>
            ) : null}
          </div>

          {shownError ? (
            <p role="alert" className="text-sm text-destructive">
              {shownError}
            </p>
          ) : null}
        </div>
      )}
    </section>
  );
}

/**
 * Self-contained Managed Cloud Social section used by Channels & Meta and
 * Setup. Falls back to the manual BYO panels when the Hub is not configured.
 */
export function MetaHubSocialPanel({
  embedded = false,
}: {
  embedded?: boolean;
}) {
  const { locale } = useT();
  const c: MetaHubSocialDict =
    locale === 'id' ? SOCIAL_COPY.id : SOCIAL_COPY.en;
  const [status, setStatus] = useState<HubSocialStatus | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const refresh = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const next = await apiFetch<HubSocialStatus>(
        '/api/integrations/meta/hub-social/status',
      );
      setStatus(next);
    } catch (err) {
      setError(parseApiErrorDetail(err, c.loadError));
    } finally {
      setLoading(false);
    }
  }, [c.loadError]);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  if (status && status.configured === false) return null;
  return (
    <MetaHubSocialConnect
      status={status ?? undefined}
      loading={loading}
      error={error}
      onRefresh={refresh}
      embedded={embedded}
    />
  );
}
