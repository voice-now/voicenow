'use client';

import { SettingsChannelsSection } from '@/components/settings/channels-integrations-section';
import { WhatsappStatusCard } from '@/components/integrations/whatsapp-status-card';
import { useT } from '@/lib/i18n/use-t';

export default function IntegrationsPage() {
  const { t } = useT();
  const i = t.account.integrations;

  return (
    <div className="space-y-4">
      <p className="text-sm text-muted-foreground">{i.sub}</p>
      <WhatsappStatusCard testId="whatsapp-status-card-integrations" />
      <SettingsChannelsSection layout="standalone" />
    </div>
  );
}
