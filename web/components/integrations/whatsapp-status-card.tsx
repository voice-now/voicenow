'use client';

import { useCallback, useEffect, useState } from 'react';
import Link from 'next/link';
import { Check, CircleAlert } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { useT } from '@/lib/i18n/use-t';
import { useFmt } from '@/lib/i18n/use-fmt';
import {
  disconnectChannel,
  fetchOnboardingStatus,
  problemFrom,
  type OnboardingStatus,
  type WizardProblem,
} from '@/lib/onboarding';
import { InlineProblem } from '@/components/onboarding/wizard-parts';

/**
 * D10: one compact card, the single source of truth for the channel.
 *
 * Three honest states: Connected, Not connected, Token expires in X hours.
 * The card also says when the install cannot receive messages yet, which is
 * the persistent badge D5 leaves after "Skip for now".
 */
export function WhatsappStatusCard({
  testId = 'whatsapp-status-card',
  initialStatus = null,
  showAction = true,
}: {
  testId?: string;
  /** Test seam: renders a known state without waiting for the fetch. */
  initialStatus?: OnboardingStatus | null;
  /** The dashboard reminder can own the primary connect link; keep the status detail. */
  showAction?: boolean;
}) {
  const { t } = useT();
  const fmt = useFmt();
  const s = t.onboarding.wizard.status;
  const [status, setStatus] = useState<OnboardingStatus | null>(initialStatus);
  const [problem, setProblem] = useState<WizardProblem | null>(null);
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    setProblem(null);
    try {
      setStatus(await fetchOnboardingStatus());
    } catch (error) {
      setProblem(problemFrom(error));
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  async function disconnect() {
    setBusy(true);
    try {
      await disconnectChannel();
      setConfirming(false);
      await load();
    } catch (error) {
      setProblem(problemFrom(error));
    } finally {
      setBusy(false);
    }
  }

  if (!status && !problem) {
    return <p role="status" className="text-sm text-muted-foreground">{s.retry}</p>;
  }

  if (!status) {
    return (
      <div className="space-y-2">
        <InlineProblem problem={problem} />
        <Button type="button" variant="outline" className="min-h-11 active:opacity-80 disabled:opacity-50" onClick={() => void load()}>
          {s.retry}
        </Button>
      </div>
    );
  }

  const label =
    status.state === 'connected'
      ? s.connected
      : status.state === 'token_expiring'
        ? s.tokenExpiring.replace('{hours}', String(status.hours_remaining ?? 0))
        : s.notConnected;
  const tone =
    status.state === 'connected'
      ? 'text-[hsl(var(--primary))]'
      : status.state === 'token_expiring'
        ? 'text-warning'
        : 'text-muted-foreground';

  return (
    <section className="panel panel-pad" data-testid={testId} data-state={status.state}>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0 space-y-1">
          <h2 className="panel-title">{s.title}</h2>
          <p className={'flex items-center gap-2 text-sm font-medium ' + tone}>
            {status.state === 'connected' ? (
              <Check className="size-4" aria-hidden />
            ) : status.state === 'token_expiring' ? (
              <CircleAlert className="size-4" aria-hidden />
            ) : null}
            {label}
          </p>
          <div className="space-y-0.5 text-xs text-muted-foreground">
            {status.waba_id ? <p>{s.waba.replace('{id}', status.waba_id)}</p> : null}
            {status.phone_number_id ? <p>{s.phone.replace('{id}', status.phone_number_id)}</p> : null}
            {status.expires_at ? <p>{s.expiresAt.replace('{date}', fmt.dateTime(status.expires_at))}</p> : null}
            {status.never_expires ? <p>{s.neverExpires}</p> : null}
            {!status.public_url_ok ? <p className="text-warning">{s.publicUrlMissing}</p> : null}
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {showAction ? (
            <Link href="/connect" className="btn btn--primary min-h-11 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[hsl(var(--ring))] active:opacity-80">
              {status.connected ? s.connect : s.open}
            </Link>
          ) : null}
          {status.connected ? (
            confirming ? (
              <>
                <Button type="button" variant="outline" className="min-h-11 active:opacity-80 disabled:opacity-50" disabled={busy} onClick={() => void disconnect()}>
                  {s.disconnectYes}
                </Button>
                <Button type="button" variant="ghost" className="min-h-11 active:opacity-80 disabled:opacity-50" onClick={() => setConfirming(false)}>
                  {s.disconnectNo}
                </Button>
              </>
            ) : (
              <Button type="button" variant="outline" className="min-h-11 active:opacity-80 disabled:opacity-50" onClick={() => setConfirming(true)}>
                {s.disconnect}
              </Button>
            )
          ) : null}
        </div>
      </div>
      {confirming ? <p className="mt-2 text-sm text-muted-foreground">{s.disconnectConfirm}</p> : null}
      {problem ? (
        <div className="mt-3">
          <InlineProblem problem={problem} />
        </div>
      ) : null}
    </section>
  );
}
