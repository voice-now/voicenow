'use client';

import Link from 'next/link';
import { ComingSoon } from '@/components/marketing/prelaunch';
import { ConnectFlow } from '@/components/onboarding/connect-flow';
import { usePrelaunch } from '@/components/prelaunch-state';
import { StartShell } from '@/components/start/start-shell';
import { useT } from '@/lib/i18n/use-t';

/**
 * The WhatsApp step inside the first-run wizard. It reuses the console gate,
 * scoped consent and seven-screen engine; only the shell changes. It writes no
 * new onboarding step id, so completion and resume semantics stay untouched.
 */
export default function StartWhatsAppPage() {
  const { t } = useT();
  const prelaunch = usePrelaunch();
  const copy = t.onboarding.start;

  if (prelaunch) return <ComingSoon resume />;

  return (
    <StartShell
      title={copy.whatsappTitle}
      wide
      size="wide"
      activeStep={4}
      footer={
        <Link
          href="/start/model"
          className="inline-flex h-10 items-center rounded-sm px-2 text-sm text-muted-foreground hover:text-foreground hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2"
        >
          {copy.back}
        </Link>
      }
    >
      <ConnectFlow fromStart embedded declineTo="/start/model" />
    </StartShell>
  );
}
