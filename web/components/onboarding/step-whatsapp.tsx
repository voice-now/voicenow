'use client';

import Link from 'next/link';
import { Check } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { useT } from '@/lib/i18n/use-t';
import type { OnboardingDict } from '@/lib/i18n/dictionaries/onboarding.id';
import { useMetaSignupStatus } from '@/components/integrations/meta-signup';
import { metaSignupLabel } from '@/lib/i18n/dictionaries/meta-signup';
import { ChannelCards } from '@/components/channels/channel-cards';
import { useWaStatus } from '@/lib/use-wa-status';

export function whatsappLinkText(
  status: ReturnType<typeof useMetaSignupStatus>['data'],
  copy: OnboardingDict['connect'],
) {
  if (status?.mode === 'coexistence') return copy.chatOnly;
  if (status?.calling_supported === false || status?.checks?.calling === 'DISABLED') return copy.callingNotAvailable;
  if (status?.calling_supported === true && status?.checks?.calling === 'ENABLED') return copy.callingEnabled;
  return copy.connectedBody;
}

export default function StepWhatsapp({ tenant }: { tenant?: { name?: string | null } | null }) {
  const { t, locale } = useT();
  const tw = t.onboarding.whatsapp;
  const tp = t.onboarding.publish;
  const status = useMetaSignupStatus();
  const channel = useWaStatus();
  const bound =
    (channel.binding === 'linked' || (status.isSuccess && status.data.bound === true)) &&
    channel.binding !== 'reconnect';
  const bizName = tenant?.name || 'Voice Now';

  if (bound) {
    return (
      <div data-testid="wizard-step-wa-success" className="flex flex-col items-center gap-3 px-6 py-10 text-center sm:px-8">
        <span className="flex h-16 w-16 items-center justify-center rounded-full bg-primary text-primary-foreground">
          <Check className="h-8 w-8" strokeWidth={2.5} aria-hidden />
        </span>
        <h2 className="text-xl font-bold tracking-tight">{tw.successTitle}</h2>
        <p className="max-w-sm text-sm leading-relaxed text-muted-foreground">
          {tw.successBody.replace('{name}', bizName)}{' '}{whatsappLinkText(status.data, t.onboarding.connect)}
        </p>
        <div className="w-full max-w-md text-left">
          <ChannelCards connected />
        </div>
        <Link
          href="/dashboard"
          data-testid="publish-to-dashboard"
          className="mt-2 inline-flex min-h-[44px] items-center justify-center rounded-md bg-primary px-6 text-sm font-semibold text-primary-foreground transition-colors hover:bg-primary/90 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2"
        >
          {tp.toDashboard}
        </Link>
      </div>
    );
  }

  return (
    <div data-testid="wizard-step-whatsapp" className="flex flex-col flex-1 min-h-0">
      <div className="flex-1 space-y-4 px-6 pb-6 sm:px-8 sm:pb-7">
        <h2 className="text-base font-semibold">{t.common.nav.items.whatsapp}</h2>
        <p className="text-sm text-muted-foreground">{metaSignupLabel('connectLead', locale)}</p>
        <Button asChild className="min-h-11"><Link href="/connect">{metaSignupLabel('connectAction', locale)}</Link></Button>
      </div>
      <div className="sticky bottom-0 flex items-center justify-center rounded-b-[var(--radius-card)] border-t bg-card px-6 py-3 pb-[calc(0.75rem+env(safe-area-inset-bottom))] sm:px-8">
        <Link href="/dashboard" className="text-sm text-muted-foreground hover:text-foreground hover:underline">
          {tw.laterLink}
        </Link>
      </div>
    </div>
  );
}
