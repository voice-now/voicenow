'use client';

import { Suspense } from 'react';
import { useSearchParams } from 'next/navigation';
import { ConnectWizard } from '@/components/onboarding/connect-wizard';
import { usePrelaunch } from '@/components/prelaunch-state';
import { ComingSoon } from '@/components/marketing/prelaunch';
import { useT } from '@/lib/i18n/use-t';

/**
 * /connect is the stepper from D3. It replaces the previous manual form: one
 * question, the three values, then the account, link, webhook, number and the
 * inbound proof, each with the current state shown in words.
 *
 * `?from=start` adds the "Later" action D2 asks for after the business wizard.
 */
export default function ConnectPage() {
  const { t } = useT();
  return (
    <Suspense fallback={<p role="status" className="text-sm text-muted-foreground">{t.onboarding.wizard.loading}</p>}>
      <ConnectInner />
    </Suspense>
  );
}

function ConnectInner() {
  const prelaunch = usePrelaunch();
  const params = useSearchParams();
  const fromStart = params?.get('from') === 'start';

  if (prelaunch) return <ComingSoon resume />;
  return <ConnectWizard fromStart={fromStart} />;
}
