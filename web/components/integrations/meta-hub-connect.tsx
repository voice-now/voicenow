'use client';

import { useState, useSyncExternalStore } from 'react';
import {
  CheckCircle2,
  ExternalLink,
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
