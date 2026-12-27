'use client';

import type { ComponentType } from 'react';
import Link from 'next/link';
import { Skeleton } from '@/components/ui/skeleton';
import { MessageCircle, Mic } from 'lucide-react';
import { GuidedMetaWizard } from '@/components/integrations/guided-meta-wizard';
import { InstagramSetupPanel } from '@/components/integrations/instagram-setup-panel';
import { MessengerSetupPanel } from '@/components/integrations/messenger-setup-panel';
import { MetaHubSocialPanel } from '@/components/integrations/meta-hub-connect';
import { WebhookSettings } from '@/components/integrations/webhook-settings';
import { ErrorState } from '@/components/ui/error-state';
import { StatusBadge, type StatusBadgeVariant } from '@/components/vn/status-badge';
import { metaSignupLabel, type MetaSignupLabel } from '@/lib/i18n/dictionaries/meta-signup';
import type { CommonDict } from '@/lib/i18n/dictionaries/common.id';
import { useT } from '@/lib/i18n/use-t';
import { useIntegrations } from '@/lib/queries';
import { useWaStatus } from '@/lib/use-wa-status';

function waBadge(
  status: string | undefined,
  connected: boolean,
  w: CommonDict['waStatus'],
): { variant: StatusBadgeVariant; label: string } {
  if (connected || status === 'logged_in') return { variant: 'green', label: w.connectedShort };
  if (status === 'qr_pending') return { variant: 'amber', label: w.waitingScan };
  return { variant: 'red', label: w.notConnected };
}

function ChannelRow({
  icon: Icon,
  name,
  badge,
  modeBadge,
  action,
}: {
  icon: ComponentType<{ className?: string }>;
  name: string;
  badge: { variant: StatusBadgeVariant; label: string };
  modeBadge?: { variant: StatusBadgeVariant; label: string };
  action?: React.ReactNode;
}) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border py-3.5 last:border-b-0">
      <div className="flex min-w-0 items-center gap-3">
        <span
          aria-hidden
          className="flex size-8 shrink-0 items-center justify-center rounded-[8px] bg-accent text-primary"
        >
          <Icon className="size-4" />
        </span>
        <span className="truncate text-sm font-medium">{name}</span>
        <StatusBadge variant={badge.variant}>{badge.label}</StatusBadge>
        {modeBadge ? <StatusBadge variant={modeBadge.variant}>{modeBadge.label}</StatusBadge> : null}
      </div>
      {action ? <div className="shrink-0">{action}</div> : null}
    </div>
  );
}

/**
 * Channels, Meta Cloud API setup, voice calls status, and workflow webhooks.
 * Shared by Settings → Channels and the standalone /integrations route.
 */
export function SettingsChannelsSection({ layout = 'settings' }: { layout?: 'settings' | 'standalone' }) {
  const { data, isPending, isError, refetch } = useIntegrations();
  const { t, locale } = useT();
  const en = locale === 'en';
  const i = t.account.integrations;
  const w = t.common.waStatus;
  const wa = useWaStatus();
  const hubConfigured = wa.hubConfigured;
  const reconnect = wa.binding === 'reconnect';
  const metaLabel = (key: MetaSignupLabel) => metaSignupLabel(key, locale);
  const activeMode = !reconnect && wa.waStatus === 'logged_in' ? wa.mode : null;

  if (isPending) {
    return (
      <div className="space-y-3">
        <Skeleton className="h-12 w-full" />
        <Skeleton className="h-12 w-full" />
      </div>
    );
  }

  if (isError || !data) {
    return <ErrorState message={i.loadError} onRetry={() => void refetch()} />;
  }

  const waInfo = data.whatsapp ?? { status: undefined, connected: false };
  const whatsappConnected = reconnect
    ? false
    : waInfo.connected || waInfo.status === 'logged_in';
  const channelList = (
    <div>
      <ChannelRow
        icon={MessageCircle}
        name={i.wa.name}
        badge={
          reconnect
            ? { variant: 'amber', label: metaLabel('connectReconnectAction') }
            : waBadge(waInfo.status, waInfo.connected, w)
        }
        modeBadge={
          activeMode
            ? {
                variant: 'blue',
                label: metaLabel(activeMode === 'coexistence' ? 'modeCoexistenceBadge' : 'modeStandardBadge'),
              }
            : undefined
        }
        action={
          <Link href="/connect" className={`btn btn--sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 ${whatsappConnected ? '' : 'btn--primary'}`}>
            {whatsappConnected
              ? (en ? 'Manage' : 'Kelola')
              : (en ? 'Connect' : 'Hubungkan')}
          </Link>
        }
      />

      <ChannelRow
        icon={Mic}
        name={i.webrtc.name}
        badge={{ variant: 'gray', label: i.webrtc.badge }}
        action={
          <Link href="/agents/uji" className="btn btn--sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2">
            {i.webrtc.cta}
          </Link>
        }
      />

      <p className="pt-3 text-xs text-muted-foreground">
        {hubConfigured
          ? en
            ? 'Messenger and Instagram DM are managed through the configured Meta Hub below.'
            : 'Messenger dan Instagram DM dikelola melalui Meta Hub yang terkonfigurasi di bawah.'
          : en
            ? 'Messenger and Instagram DM (Page-linked Professional accounts) use manual Meta setup below. Instagram Login without a Page is not available yet.'
            : 'Messenger dan Instagram DM (akun Professional yang tertaut ke Page) memakai setup manual Meta di bawah. Instagram Login tanpa Page belum tersedia.'}
      </p>
    </div>
  );

  const metaWizard = <GuidedMetaWizard compact />;
  const messengerPanel = <MessengerSetupPanel embedded />;
  const instagramPanel = <InstagramSetupPanel embedded />;
  const socialPanels = hubConfigured ? (
    <MetaHubSocialPanel embedded />
  ) : (
    <>
      {messengerPanel}
      {instagramPanel}
    </>
  );

  const webhookBlock = (
    <div className="border-t border-border pt-4">
      <WebhookSettings embedded />
    </div>
  );

  if (layout === 'standalone') {
    return (
      <div className="grid gap-4">
        <section className="panel panel-pad space-y-4">
          <div className="space-y-1">
            <h2 className="panel-title">{t.account.settings.sections.channels}</h2>
            <p className="panel-sub">{t.account.settings.sections.channelsBody}</p>
          </div>
          {channelList}
          {metaWizard}
          {socialPanels}
          {webhookBlock}
        </section>
      </div>
    );
  }

  return (
    <div className="space-y-4">
      {channelList}
      {metaWizard}
      {socialPanels}
      {webhookBlock}
    </div>
  );
}
