'use client';

import type { ComponentType } from 'react';
import Link from 'next/link';
import { Skeleton } from '@/components/ui/skeleton';
import { Camera, MessageCircle, MessagesSquare, Mic } from 'lucide-react';
import { GuidedMetaWizard } from '@/components/integrations/guided-meta-wizard';
import { MetaSignup, useMetaSignupStatus } from '@/components/integrations/meta-signup';
import { WebhookSettings } from '@/components/integrations/webhook-settings';
import { ErrorState } from '@/components/ui/error-state';
import { StatusBadge, type StatusBadgeVariant } from '@/components/vn/status-badge';
import { CHANNEL_OPTIONS } from '@/lib/channels';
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
  if (connected || status === 'logged_in') return { variant: 'green', label: w.connected };
  if (status === 'qr_pending') return { variant: 'amber', label: w.qrPending };
  return { variant: 'red', label: w.notConnected };
}

function ChannelRow({
  icon: Icon,
  name,
  desc,
  badge,
  modeBadge,
  action,
}: {
  icon: ComponentType<{ className?: string }>;
  name: string;
  desc: string;
  badge: { variant: StatusBadgeVariant; label: string };
  modeBadge?: { variant: StatusBadgeVariant; label: string };
  action?: React.ReactNode;
}) {
  return (
    <div className="set-row">
      <div className="flex min-w-0 items-start gap-3">
        <span
          aria-hidden
          className="mt-0.5 flex size-9 shrink-0 items-center justify-center rounded-[10px] bg-[hsl(var(--accent))] text-[hsl(var(--primary))]"
        >
          <Icon className="size-[18px]" />
        </span>
        <div className="min-w-0 space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <p className="set-row__label">{name}</p>
            <StatusBadge variant={badge.variant}>{badge.label}</StatusBadge>
            {modeBadge ? <StatusBadge variant={modeBadge.variant}>{modeBadge.label}</StatusBadge> : null}
          </div>
          <p className="set-row__desc">{desc}</p>
        </div>
      </div>
      {action ? <div className="shrink-0">{action}</div> : null}
    </div>
  );
}

/**
 * Permukaan terpadu untuk Kanal, Meta Cloud API, uji WebRTC, dan webhook otomasi.
 * Dipakai langsung di `Pengaturan -> Kanal & Meta` (#set-channels) maupun rute `/integrations`.
 */
export function SettingsChannelsSection({ layout = 'settings' }: { layout?: 'settings' | 'standalone' }) {
  const { data, isPending, isError, refetch } = useIntegrations();
  const { t, locale } = useT();
  const en = locale === 'en';
  const i = t.account.integrations;
  const s = t.account.settings;
  const w = t.common.waStatus;
  const meta = useMetaSignupStatus();
  const wa = useWaStatus();
  const reconnect = wa.binding === 'reconnect';
  const metaLabel = (key: MetaSignupLabel) => metaSignupLabel(key, locale);
  const activeMode = !reconnect && meta.data?.bound ? meta.data.mode ?? null : null;

  if (isPending) {
    return (
      <div className="space-y-4">
        <Skeleton className="h-14 w-full" />
        <Skeleton className="h-14 w-full" />
      </div>
    );
  }

  if (isError || !data) {
    return <ErrorState message={i.loadError} onRetry={() => void refetch()} />;
  }

  const waInfo = data.whatsapp ?? { status: undefined, connected: false };
  const channelList = (
    <div>
      <ChannelRow
        icon={MessageCircle}
        name={i.wa.name}
        desc={reconnect ? metaLabel('connectReconnect') : waInfo.connected ? i.wa.connected : i.wa.disconnected}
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
          <Link href="/connect" className="btn btn--primary btn--sm">
            {i.wa.cta}
          </Link>
        }
      />

      {!reconnect && meta.data?.bound === true ? (
        <div className="border-b border-[hsl(var(--hairline))] py-4">
          <MetaSignup mode={meta.data.mode} />
        </div>
      ) : null}

      <ChannelRow
        icon={Mic}
        name={i.webrtc.name}
        desc={i.webrtc.desc}
        badge={{ variant: 'green', label: i.webrtc.badge }}
        action={
          <Link href="/realtime" className="btn btn--sm">
            {i.webrtc.cta}
          </Link>
        }
      />

      {CHANNEL_OPTIONS.filter((ch) => ch.id !== 'whatsapp').map((channel) => (
        <ChannelRow
          key={channel.id}
          icon={channel.id === 'messenger' ? MessagesSquare : Camera}
          name={i.channels.channelNames[channel.id]}
          desc={i.channels.plannedDesc}
          badge={{ variant: 'gray', label: i.channels.planned }}
        />
      ))}
    </div>
  );

  const routingFlow = (
    <div className="well space-y-2.5">
      <p className="text-xs font-semibold text-muted-foreground">
        {en ? 'Message and call routing flow' : 'Alur penerusan pesan dan panggilan'}
      </p>
      <ol className="grid gap-2 text-xs text-muted-foreground sm:grid-cols-3">
        <li className="rounded-[var(--radius-sm)] border border-[hsl(var(--hairline))] bg-[hsl(var(--card))] px-3 py-2">
          <span className="block font-medium text-foreground">
            {en ? '1. Meta Cloud API' : '1. Meta Cloud API'}
          </span>
          {en ? 'Receives incoming WhatsApp messages and calls.' : 'Menerima pesan dan panggilan WhatsApp masuk.'}
        </li>
        <li className="rounded-[var(--radius-sm)] border border-[hsl(var(--hairline))] bg-[hsl(var(--card))] px-3 py-2">
          <span className="block font-medium text-foreground">
            {en ? '2. AI Agent' : '2. Agen AI'}
          </span>
          {en ? 'Answers using published SOP and knowledge.' : 'Menjawab sesuai SOP dan pengetahuan yang terbit.'}
        </li>
        <li className="rounded-[var(--radius-sm)] border border-[hsl(var(--hairline))] bg-[hsl(var(--card))] px-3 py-2">
          <span className="block font-medium text-foreground">
            {en ? '3. Team Inbox' : '3. Inbox tim'}
          </span>
          {en ? 'Routes handoffs and bookings for staff review.' : 'Meneruskan eskalasi dan booking ke tim di Inbox.'}
        </li>
      </ol>
    </div>
  );

  const metaWizard = <GuidedMetaWizard compact />;

  const webhookBlock = (
    <div className="border-t border-[hsl(var(--hairline))] pt-4">
      <WebhookSettings embedded />
    </div>
  );

  if (layout === 'standalone') {
    return (
      <div className="studio-split--wide grid gap-4">
        <section className="panel panel-pad space-y-4">
          <div className="panel-head -mx-[var(--panel-pad)] -mt-[var(--panel-pad)] mb-2">
            <div className="panel-head__text">
              <h2 className="panel-title">{s.sections.channels}</h2>
              <p className="panel-sub">{s.sections.channelsBody}</p>
            </div>
          </div>
          {channelList}
          {metaWizard}
          {routingFlow}
          {webhookBlock}
        </section>

        <aside className="space-y-4" aria-label={i.aside}>
          <section className="panel panel-pad space-y-2">
            <h2 className="panel-title">{i.channels.title}</h2>
            <p className="text-xs leading-relaxed text-muted-foreground">{i.channels.sub}</p>
            <ul className="space-y-1.5 pt-1 text-xs leading-5 text-muted-foreground">
              <li>{data.whatsapp.connected ? i.channels.waOn : i.channels.waOff}</li>
              <li>{i.channels.webrtc}</li>
            </ul>
          </section>

          <section className="panel panel-pad space-y-3">
            <h2 className="panel-title">{i.next.title}</h2>
            <p className="text-xs leading-relaxed text-muted-foreground">{i.next.desc}</p>
            <div className="flex flex-wrap gap-2">
              <Link href="/knowledge" className="btn btn--sm">{i.next.cta}</Link>
              <Link href="/agents/config" className="btn btn--quiet btn--sm">{s.sections.openAgentStudio}</Link>
            </div>
          </section>
        </aside>
      </div>
    );
  }

  return (
    <div className="space-y-4">
      {channelList}
      {metaWizard}
      {routingFlow}
      {webhookBlock}
      <div className="well flex flex-wrap items-center justify-between gap-3">
        <div className="min-w-0 space-y-0.5">
          <p className="text-sm font-medium">{s.sections.agentBridgeTitle}</p>
          <p className="text-xs text-muted-foreground">{s.sections.agentBridgeBody}</p>
        </div>
        <Link href="/agents/config" className="btn btn--sm">{s.sections.openAgentStudio}</Link>
      </div>
    </div>
  );
}
