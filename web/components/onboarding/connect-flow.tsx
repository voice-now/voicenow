'use client';

import { useEffect, useRef, useState } from 'react';
import { useRouter } from 'next/navigation';
import { ConnectWizard } from '@/components/onboarding/connect-wizard';
import { ConsentDialog } from '@/components/consent/consent-dialog';
import { usePrelaunch } from '@/components/prelaunch-state';
import { ComingSoon } from '@/components/marketing/prelaunch';
import { useT } from '@/lib/i18n/use-t';
import { getSupabase } from '@/lib/supabase';
import { hasCurrentWhatsAppConsent } from '@/lib/start/consent';
import { resolveConnectGate, type ConnectGate } from '@/lib/start/connect-gate';
import { loadMyTenant } from '@/lib/start/tenant';

/**
 * Shared WhatsApp gate + engine. `/connect` renders it in the console shell;
 * `/start/whatsapp` renders the same component in the onboarding shell. Auth,
 * owned tenant and scoped WhatsApp consent are still resolved before the
 * wizard mounts, so the onboarding route is not a consent bypass.
 */
export function ConnectFlow({
  fromStart = false,
  embedded = false,
  declineTo = '/dashboard',
}: {
  fromStart?: boolean;
  /** The onboarding shell already renders the page title and lead. */
  embedded?: boolean;
  /** Declining the scoped consent goes back to the setup step, not the console. */
  declineTo?: string;
}) {
  const { t } = useT();
  const prelaunch = usePrelaunch();
  const router = useRouter();
  const [gate, setGate] = useState<ConnectGate>({ status: 'loading' });
  const [consentOpen, setConsentOpen] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const accepted = useRef(false);

  useEffect(() => {
    if (prelaunch) return;
    let cancelled = false;
    void (async () => {
      let next: ConnectGate;
      try {
        next = await resolveConnectGate({
          getSession: () => getSupabase().auth.getSession(),
          loadTenant: (userId) => loadMyTenant(userId),
          hasConsent: (tenantId, userId) => hasCurrentWhatsAppConsent(tenantId, userId),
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
        setConsentOpen(!next.consentCurrent);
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

  if (gate.status === 'error') {
    return (
      <div className="space-y-3" role="alert">
        <p className="text-sm text-muted-foreground">{t.onboarding.connect.gateError}</p>
        <button
          type="button"
          className="btn btn--sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 active:translate-y-px disabled:pointer-events-none disabled:opacity-50"
          onClick={retry}
        >
          {t.common.actions.retry}
        </button>
      </div>
    );
  }

  if (gate.status !== 'ready') {
    return <p role="status" className="text-sm text-muted-foreground">{t.onboarding.wizard.loading}</p>;
  }

  return (
    <>
      <ConnectWizard fromStart={fromStart} embedded={embedded} />
      <ConsentDialog
        open={consentOpen}
        tenantId={gate.tenantId}
        onAccepted={() => {
          accepted.current = true;
          setConsentOpen(false);
        }}
        onOpenChange={(open) => {
          if (open) {
            setConsentOpen(true);
          } else if (!accepted.current) {
            // Connecting is optional; declining returns to the step that opened it.
            router.push(declineTo);
          }
        }}
      />
    </>
  );
}
