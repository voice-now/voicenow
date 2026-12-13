'use client';

import { Suspense } from 'react';
import { useSearchParams } from 'next/navigation';
import { ConnectFlow } from '@/components/onboarding/connect-flow';
import { useT } from '@/lib/i18n/use-t';

/**
 * `/connect` is the console entry to the shared WhatsApp gate and stepper.
 * `?from=start` adds the "Later" action after the business wizard.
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
  const params = useSearchParams();
  return <ConnectFlow fromStart={params?.get('from') === 'start'} />;
}
