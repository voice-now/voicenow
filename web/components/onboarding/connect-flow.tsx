'use client';

import { useEffect, useState } from 'react';
import { useRouter } from 'next/navigation';
import { ConnectWizard } from '@/components/onboarding/connect-wizard';
import { usePrelaunch } from '@/components/prelaunch-state';
import { ComingSoon } from '@/components/marketing/prelaunch';
import { Button } from '@/components/ui/button';
import { useT } from '@/lib/i18n/use-t';
import { getSupabase } from '@/lib/supabase';
import { resolveConnectGate, type ConnectGate } from '@/lib/start/connect-gate';
import { loadMyTenant } from '@/lib/start/tenant';
import { cn } from '@/lib/utils';

/**
 * Shared WhatsApp gate + engine. `/connect` renders it in the console shell;
 * `/start/whatsapp` renders the same component in the onboarding shell. Auth,
 * and the owned tenant are resolved before the wizard mounts.
 */
export function ConnectFlow({
  fromStart = false,
  embedded = false,
}: {
  fromStart?: boolean;
  /** The onboarding shell already renders the page title and lead. */
  embedded?: boolean;
}) {
  const { t } = useT();
  const prelaunch = usePrelaunch();
  const router = useRouter();
  const [gate, setGate] = useState<ConnectGate>({ status: 'loading' });
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    if (prelaunch) return;
    let cancelled = false;
    void (async () => {
      let next: ConnectGate;
      try {
        next = await resolveConnectGate({
          getSession: () => getSupabase().auth.getSession(),
          loadTenant: (userId) => loadMyTenant(userId),
          teamRole: async () => {
            const { fetchTeamSelf } = await import('@/lib/team');
            const team = await fetchTeamSelf().catch(() => null);
            return team?.actor?.role ?? null;
          },
        });
      } catch {
        // The resolver is written not to throw; this keeps an unexpected bug on
        // the retryable screen instead of an endless loading line.
        next = { status: 'error' };
      }
      if (cancelled) return;
      if (next.status === 'redirect') {
        setGate(next);
        router.replace(next.to);
        return;
      }
      if (next.status === 'ready') {
        setGate(next);
        return;
      }
      setGate(next);
    })();
    return () => { cancelled = true; };
  }, [attempt, prelaunch, router]);

  function retry() {
    setGate({ status: 'loading' });
    setAttempt((value) => value + 1);
  }

  if (prelaunch) return <ComingSoon resume />;

  const stageWrap = embedded ? 'w-full min-h-[360px] sm:min-h-[420px]' : undefined;

  if (gate.status === 'error') {
    return (
      <div className={cn(stageWrap, 'space-y-4')} role="alert">
        {embedded && fromStart ? (
          <div className="flex min-h-10 items-center justify-between gap-3">
            <p className="text-sm text-muted-foreground">{t.onboarding.wizard.lead}</p>
            <span aria-hidden className="h-9 shrink-0" />
          </div>
        ) : null}
        <div className={cn(embedded && 'border-t border-border pt-5', 'space-y-3')}>
          <p className="text-sm text-muted-foreground">{t.onboarding.connect.gateError}</p>
          <Button type="button" variant="outline" className="h-10 px-4" onClick={retry}>
            {t.common.actions.retry}
          </Button>
        </div>
      </div>
    );
  }

  if (gate.status !== 'ready') {
    return (
      <div className={cn(stageWrap, 'space-y-4')}>
        {embedded && fromStart ? (
          <div className="flex min-h-10 items-center justify-between gap-3">
            <p className="text-sm text-muted-foreground">{t.onboarding.wizard.lead}</p>
            <span aria-hidden className="h-9 shrink-0" />
          </div>
        ) : null}
        <div className={cn(embedded && 'border-t border-border pt-5')}>
          <p role="status" className="text-sm text-muted-foreground">{t.onboarding.wizard.loading}</p>
        </div>
      </div>
    );
  }

  return (
    <ConnectWizard fromStart={fromStart} embedded={embedded} />
  );
}
