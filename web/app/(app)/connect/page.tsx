'use client';

import Link from 'next/link';
import { Button } from '@/components/ui/button';
import { CheckCircle2 } from 'lucide-react';
import { GuidedMetaWizard } from '@/components/integrations/guided-meta-wizard';
import { McpSetupPanel } from '@/components/integrations/mcp-setup-panel';
import { ConnectWhatsappDialog } from '@/components/integrations/connect-whatsapp-dialog';
import { whatsappLinkText } from '@/components/onboarding/step-whatsapp';
import { useMetaSignupStatus } from '@/components/integrations/meta-signup';
import { usePrelaunch } from '@/components/prelaunch-state';
import { ComingSoon } from '@/components/marketing/prelaunch';
import { StartDraftNotice, useStartDraft } from '@/components/start/start-draft';
import { metaSignupLabel } from '@/lib/i18n/dictionaries/meta-signup';
import { useT } from '@/lib/i18n/use-t';
import { useWaStatus } from '@/lib/use-wa-status';

function WhatsAppConnection({ tenantId }: { tenantId: string }) {
  const { locale, t } = useT();
  const copy = t.onboarding.connect;
  const status = useMetaSignupStatus();
  const channel = useWaStatus();

  if (channel.binding === 'reconnect') return (
    <div className="space-y-4" data-testid="connect-whatsapp-reconnect">
      <p className="text-sm text-muted-foreground">{metaSignupLabel('connectReconnect', locale)}</p>
      {channel.mode ? <ConnectWhatsappDialog key={`${tenantId}-${channel.mode}`} tenantId={tenantId} reconnectMode={channel.mode} />
        : <Button onClick={() => void channel.refresh()}>{t.onboarding.start.retry}</Button>}
    </div>
  );

  if (status.isPending || channel.waStatus === 'loading') return <p role="status" className="text-sm text-muted-foreground">{copy.loading}</p>;

  if ((!status.isError && status.data?.bound === true) || channel.binding === 'linked') {
    const mode = status.data?.mode ?? channel.mode;
    const message = mode === 'coexistence' ? copy.chatOnly
      : status.data?.bound === true ? whatsappLinkText(status.data, copy) : metaSignupLabel('connectLinkedPending', locale);
    return (
      <div className="flex items-start gap-3" data-testid="connect-whatsapp-linked">
        <CheckCircle2 size={20} aria-hidden className="mt-0.5 shrink-0 text-primary" />
        <div className="min-w-0">
          <h2 className="font-semibold">{copy.connectedTitle}</h2>
          <p className="mt-1 text-sm text-muted-foreground">{message}</p>
          <Link href="/integrations" className="mt-3 inline-flex min-h-11 items-center font-medium text-primary hover:underline">
            {metaSignupLabel('connectManage', locale)}
          </Link>
        </div>
      </div>
    );
  }

  if (status.isError) return (
    <div className="space-y-2 text-sm">
      <p role="alert">{copy.statusUnavailable}</p>
      <Button onClick={() => void Promise.all([status.refetch(), channel.refresh()])}>{t.onboarding.start.retry}</Button>
    </div>
  );

  // The chooser is read-only even when Meta configuration makes the binding
  // status unknown. The dialog requires current readiness before writing.
  return (
    <div className="space-y-4" data-testid="connect-whatsapp-entry">
      <p className="text-sm text-muted-foreground">{metaSignupLabel('connectLead', locale)}</p>
      <ConnectWhatsappDialog key={tenantId} tenantId={tenantId} />
    </div>
  );
}

export default function ConnectPage() {
  const { locale, t } = useT();
  const en = locale === 'en';
  const prelaunch = usePrelaunch();
  const draft = useStartDraft(!prelaunch);

  if (prelaunch) return <ComingSoon resume />;
  return (
    <div className="studio-split--wide grid gap-4">
      <section className="panel panel-pad">
        {draft.tenant
          ? <WhatsAppConnection key={draft.tenant.id} tenantId={draft.tenant.id} />
          : <StartDraftNotice status={draft.status} retry={draft.retry} />}
      </section>

      <div className="space-y-4 xl:col-span-2">
        <GuidedMetaWizard />
        <McpSetupPanel />
      </div>

      <aside className="panel panel-pad space-y-3">
        <h2 className="panel-title">
          {en ? 'Channel setup and next steps' : 'Penyiapan kanal dan langkah lanjut'}
        </h2>
        <p className="text-xs leading-relaxed text-muted-foreground">
          {en
            ? 'WhatsApp Business connects directly via Meta Cloud API. Manage channel status and automation webhooks inside Settings.'
            : 'WhatsApp Business terhubung langsung melalui Meta Cloud API. Status kanal dan webhook otomasi dikelola terpusat di Pengaturan.'}
        </p>
        <div className="flex flex-wrap gap-2 pt-1">
          <Link href="/settings#set-channels" className="btn btn--sm">
            {t.account.settings.sections.channels}
          </Link>
          <Link href="/knowledge" className="btn btn--quiet btn--sm">
            {t.account.integrations.next.cta}
          </Link>
        </div>
      </aside>
    </div>
  );
}
