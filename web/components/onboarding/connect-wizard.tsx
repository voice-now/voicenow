'use client';

import { useCallback, useEffect, useMemo, useState } from 'react';
import { useRouter } from 'next/navigation';
import { Button } from '@/components/ui/button';
import { useT } from '@/lib/i18n/use-t';
import {
  fetchOnboardingState,
  problemFrom,
  skipStep,
  type OnboardingStage,
  type OnboardingState,
  type WizardProblem,
} from '@/lib/onboarding';
import { AppCheckScreen, MetaChecklist } from '@/components/onboarding/connect-app-check';
import { ValuesScreen } from '@/components/onboarding/connect-values';
import { AccountScreen } from '@/components/onboarding/connect-account';
import { LinkScreen, WebhookScreen } from '@/components/onboarding/connect-link-webhook';
import { NumberScreen, ProofScreen } from '@/components/onboarding/connect-number-proof';
import { InlineProblem, Stepper } from '@/components/onboarding/wizard-parts';
import { MetaHubConnect, type HubMetaStatus } from '@/components/integrations/meta-hub-connect';
import { apiFetch } from '@/lib/api';
import { cn } from '@/lib/utils';

/**
 * The stepper D2 and D3 describe: App check, Values, Account, Link, Webhook,
 * Number, Proof. The server's stage decides which screen is current; the only
 * local state is the answer to "do you already have a Meta app?".
 *
 * "Later" is the visible skip after /start: it records the skip on the server
 * and opens the dashboard, so the person is not sent back here.
 */

export type WizardScreen = 'auto' | 'checklist' | 'values';

const TOTAL = 7;

export function screenForStage(stage: OnboardingStage, numberRegistered: boolean): number {
  switch (stage) {
    case 'idle':
      return 0;
    case 'secrets_saved':
    case 'token_verified':
      return 2;
    case 'waba_resolved':
      return 3;
    case 'app_linked':
      return 4;
    case 'webhook_registered':
      return numberRegistered ? 6 : 5;
    case 'number_ready':
    case 'inbound_proven':
      return 6;
    default:
      return 0;
  }
}

export function ConnectWizard({
  initial = null,
  initialHub = null,
  fromStart = false,
  embedded = false,
  initialScreen = 'auto',
}: {
  initial?: OnboardingState | null;
  initialHub?: HubMetaStatus | null;
  fromStart?: boolean;
  /** The onboarding shell already renders the page title and lead. */
  embedded?: boolean;
  /** Test seam: renders a specific branch of the same tree without a click. */
  initialScreen?: WizardScreen;
}) {
  const { t } = useT();
  const w = t.onboarding.wizard;
  const router = useRouter();
  const [state, setState] = useState<OnboardingState | null>(initial);
  const [hubStatus, setHubStatus] = useState<HubMetaStatus | null>(initialHub);
  const [screen, setScreen] = useState<WizardScreen>(initialScreen);
  const [problem, setProblem] = useState<WizardProblem | null>(null);
  const [loading, setLoading] = useState(!initial && !initialHub?.hub_configured);

  const refresh = useCallback(async () => {
    setLoading(true);
    setProblem(null);
    try {
      const [nextState, nextHub] = await Promise.all([
        fetchOnboardingState(),
        apiFetch<HubMetaStatus>('/api/integrations/meta').catch(() => null),
      ]);
      setState(nextState);
      setHubStatus(nextHub);
      setScreen('auto');
    } catch (error) {
      setProblem(problemFrom(error));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (!initial && !initialHub?.hub_configured) void refresh();
  }, [initial, initialHub?.hub_configured, refresh]);

  const stepLabels = useMemo(
    () => [
      w.steps.appCheck,
      w.steps.values,
      w.steps.waba,
      w.steps.link,
      w.steps.webhook,
      w.steps.number,
      w.steps.proof,
    ],
    [w.steps],
  );

  const current = screen === 'checklist' ? 0 : screen === 'values' ? 1 : screenForStage(state?.stage ?? 'idle', Boolean(state?.number_registered));

  const blocked = useMemo(() => {
    if (state?.skips?.public_url && !state?.public_url_ok && current < 5) {
      return { 4: w.webhook.badge };
    }
    return undefined;
  }, [state?.skips, state?.public_url_ok, current, w.webhook.badge]);

  async function later() {
    try {
      await skipStep('whatsapp');
    } catch {
      // The skip is a convenience: a failed write must not trap the person.
    }
    router.push('/dashboard');
  }

  function apply(next: OnboardingState) {
    setState(next);
    setScreen('auto');
  }

  const total = TOTAL;
  const verifiedConnected = Boolean(
    hubStatus && !hubStatus.hub_configured && hubStatus.connected && hubStatus.verified,
  );
  let body: React.ReactNode = null;
  if (!loading && state) {
    if (screen === 'auto' && state.stage === 'idle' && verifiedConnected) {
      body = (
        <div className="space-y-3" data-testid="connect-verified">
          <p className="text-sm font-semibold text-[hsl(var(--foreground))]">{w.verifiedTitle}</p>
          <p className="max-w-prose text-sm text-muted-foreground">{w.verifiedBody}</p>
          <div className="flex flex-wrap gap-2">
            <Button type="button" className="h-10 px-4" onClick={() => router.push('/dashboard')}>
              {w.verifiedCta}
            </Button>
            <Button
              type="button"
              variant="outline"
              className="h-10 px-4"
              onClick={() => router.push('/settings#set-channels')}
            >
              {t.common.nav.items.settings}
            </Button>
          </div>
        </div>
      );
    } else if (screen === 'checklist') {
      body = <MetaChecklist onDone={() => setScreen('values')} />;
    } else if (screen === 'values') {
      body = <ValuesScreen initial={undefined} total={total} onSaved={(next) => apply(next)} />;
    } else {
      switch (state.stage) {
        case 'idle':
          body = (
            <AppCheckScreen
              onAnswer={(hasMetaApp) => setScreen(hasMetaApp ? 'values' : 'checklist')}
            />
          );
          break;
        case 'secrets_saved':
        case 'token_verified':
          body = <AccountScreen total={total} onBound={(next) => apply(next)} />;
          break;
        case 'waba_resolved':
          body = <LinkScreen total={total} onLinked={(next) => apply(next)} />;
          break;
        case 'app_linked':
          body = (
            <WebhookScreen
              total={total}
              value={state.verify_token ?? ''}
              onRegistered={(next) => apply(next)}
              onSkip={() => void later()}
            />
          );
          break;
        case 'webhook_registered':
          body = state.number_registered ? (
            <ProofScreen
              total={total}
              number={state.display_phone_number || state.phone_number_id || ''}
              initial={state.proof}
              onReplied={(next) => apply(next)}
            />
          ) : (
            <NumberScreen total={total} onRegistered={(next) => apply(next)} />
          );
          break;
        default:
          body = (
            <ProofScreen
              total={total}
              number={state.display_phone_number || state.phone_number_id || ''}
              initial={state.proof}
              onReplied={(next) => apply(next)}
            />
          );
      }
    }
  }

  const embeddedStageClass = embedded
    ? 'border-t border-border pt-5 min-h-[300px] sm:min-h-[360px]'
    : undefined;

  return (
    <div
      className={cn('space-y-4', embedded && 'w-full min-h-[360px] sm:min-h-[420px]')}
      data-testid="connect-wizard"
    >
      <header className={embedded ? 'space-y-3' : 'panel panel-pad'}>
        {!embedded || fromStart ? (
          <div className={embedded ? 'flex min-h-10 flex-wrap items-center justify-between gap-3' : 'flex flex-wrap items-start justify-between gap-3'}>
            {!embedded ? (
              <div className="min-w-0">
                <h1 className="text-xl font-semibold tracking-tight">{w.title}</h1>
                <p className="mt-1 max-w-prose text-sm text-muted-foreground">{w.lead}</p>
              </div>
            ) : (
              <p className="min-w-0 text-sm text-muted-foreground">{w.lead}</p>
            )}
            {fromStart ? (
              <Button
                type="button"
                variant="outline"
                className="h-9 shrink-0 px-4"
                onClick={() => void later()}
              >
                {w.later}
              </Button>
            ) : null}
          </div>
        ) : null}
        {!embedded && !hubStatus?.hub_configured ? (
          <div className="mt-4">
            <Stepper steps={stepLabels} current={current} blocked={blocked} />
          </div>
        ) : null}
      </header>
      <div className={embeddedStageClass}>
        {loading ? (
          <p role="status" className="text-sm text-muted-foreground">{w.loading}</p>
        ) : hubStatus?.hub_configured ? (
          <MetaHubConnect status={hubStatus} flat={embedded} onRefresh={refresh} />
        ) : !state ? (
          <div className="space-y-3">
            <InlineProblem problem={problem ?? { message: w.loadFailed, nextStep: '', kind: 'load_failed' }} />
            <Button type="button" variant="outline" className="h-10 px-4" onClick={() => void refresh()}>
              {w.retry}
            </Button>
          </div>
        ) : (
          <div data-testid={`connect-screen-${screen === 'auto' ? state.stage : screen}`}>{body}</div>
        )}
      </div>
    </div>
  );
}
