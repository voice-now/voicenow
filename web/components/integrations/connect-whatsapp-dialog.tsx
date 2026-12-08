'use client';

import { useEffect, useRef, useState } from 'react';
import { Button } from '@/components/ui/button';
import { Dialog, DialogContent, DialogDescription, DialogTitle, DialogTrigger } from '@/components/ui/dialog';
import { ConsoleIllustration } from '@/components/vn/console-state';
import ConsentCard, { recordConsent } from '@/components/onboarding/consent-card';
import { MetaSignup, metaSignupPublicError, prepareMetaSignup, useMetaSignupStatus, type PreparedMetaSignup } from '@/components/integrations/meta-signup';
import type { MetaSignupMode } from '@/components/integrations/meta-channel-mode';
import { ApiError, apiFetch, getAuthHeader } from '@/lib/api';
import { PLAN_ORDER_D24 } from '@/lib/d24';
import { metaSignupError, metaSignupLabel, type MetaSignupLabel } from '@/lib/i18n/dictionaries/meta-signup';
import { useT } from '@/lib/i18n/use-t';
import type { AcknowledgedSnapshot } from '@/lib/policy';
import type { AgentMe } from '@/lib/queries';
import { getSupabase } from '@/lib/supabase';

type Step = 'choose' | 'prepare' | 'meta';
type Preparation = {
  tenant_id: string;
  consent_current: boolean;
  binding: 'unbound' | 'linked' | 'reconnect';
  reconnect_mode?: MetaSignupMode | null;
  mode_ready: Record<MetaSignupMode, boolean>;
};
type Setup = {
  consentCurrent: boolean;
  isDraft: boolean;
  publishRequired: boolean;
  binding: Preparation['binding'];
  reconnectMode: MetaSignupMode | null;
  modeReady: boolean;
  headers: Record<string, string>;
};

class SetupError extends Error {
  constructor(readonly label: MetaSignupLabel) {
    super(label);
  }
}

async function readSetup(tenantId: string, mode: MetaSignupMode): Promise<Setup> {
  const headers = await getAuthHeader();
  const [preparation, agent] = await Promise.all([
    apiFetch<Preparation>('/api/integrations/meta/signup/preparation', { cache: 'no-store', headers }),
    apiFetch<AgentMe>('/api/agents/me', { cache: 'no-store', headers }),
  ]);
  if (preparation.tenant_id !== tenantId || agent.tenant_id !== tenantId
      || typeof preparation.consent_current !== 'boolean'
      || typeof preparation.mode_ready?.[mode] !== 'boolean'
      || !['unbound', 'linked', 'reconnect'].includes(preparation.binding)) throw new SetupError('connectUncertain');
  return {
    consentCurrent: preparation.consent_current,
    isDraft: agent.status === 'draft',
    publishRequired: agent.status === 'draft' && !agent.provider_published_at,
    binding: preparation.binding,
    reconnectMode: preparation.reconnect_mode ?? null,
    modeReady: preparation.mode_ready[mode],
    headers,
  };
}

function matchesBinding(info: Setup, reconnectMode?: MetaSignupMode) {
  return reconnectMode ? info.binding === 'reconnect' && info.reconnectMode === reconnectMode : info.binding === 'unbound';
}

async function saveMarketingPlanIntent(tenantId: string) {
  let stored: string | null;
  try {
    stored = localStorage.getItem('plan_intent');
  } catch {
    return;
  }
  const intent = PLAN_ORDER_D24.find(plan => plan === stored);
  if (!intent) return;
  const { error } = await getSupabase().from('tenants').update({ plan_intent: intent })
    .eq('id', tenantId).eq('status', 'draft').is('plan_intent', null);
  if (error) throw new SetupError('connectPlanRetry');
}

const modeCopy = [
  { value: 'coexistence', app: 'connectCoexistApp', calls: 'connectCoexistCalls' },
  { value: 'standard', app: 'connectStandardApp', calls: 'connectStandardCalls' },
] as const;

export function ConnectWhatsappDialog({ tenantId, reconnectMode }: { tenantId: string; reconnectMode?: MetaSignupMode }) {
  const { locale, t } = useT();
  const label = (key: MetaSignupLabel) => metaSignupLabel(key, locale);
  const status = useMetaSignupStatus();
  const [open, setOpen] = useState(false);
  const [step, setStep] = useState<Step>('choose');
  const [mode, setMode] = useState<MetaSignupMode | null>(null);
  const [details, setDetails] = useState<Setup | null>(null);
  const [checking, setChecking] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [consentReady, setConsentReady] = useState(false);
  const [acknowledged, setAcknowledged] = useState<AcknowledgedSnapshot | null>(null);
  const [recovery, setRecovery] = useState(0);
  const [retryNotice, setRetryNotice] = useState(false);
  const [prepared, setPrepared] = useState<PreparedMetaSignup>();
  const writeLock = useRef(false);
  const generation = useRef(0);
  const title = useRef<HTMLHeadingElement>(null);
  const panel = useRef<HTMLDivElement>(null);
  const mayPrepare = details && matchesBinding(details, reconnectMode) && details.modeReady
    && status.isSuccess && (reconnectMode || status.data.bound === false) && status.data.available === true;
  const needsConsent = !details?.consentCurrent || retryNotice;

  useEffect(() => {
    if (!open) return;
    if (panel.current) panel.current.scrollTop = 0;
    title.current?.focus({ preventScroll: true });
  }, [open, step]);

  function resetAcknowledgement() {
    setAcknowledged(null);
    setConsentReady(false);
    setRecovery(n => n + 1);
  }

  function changeOpen(next: boolean) {
    if (writeLock.current) return;
    generation.current++;
    setStep(next && reconnectMode ? 'prepare' : 'choose');
    setMode(next && reconnectMode ? reconnectMode : null);
    setDetails(null);
    setPrepared(undefined);
    setChecking(false);
    setError('');
    setRetryNotice(false);
    resetAcknowledgement();
    setOpen(next);
    if (next && reconnectMode) void checkSetup(reconnectMode);
  }

  async function checkSetup(selectedMode = mode) {
    if (!selectedMode) return;
    const current = ++generation.current;
    setChecking(true);
    setDetails(null);
    setError('');
    try {
      const [info] = await Promise.all([readSetup(tenantId, selectedMode), status.refetch()]);
      if (current === generation.current) setDetails(info);
    } catch (err) {
      if (current === generation.current) {
        setError(label(err instanceof SetupError ? err.label : 'connectUncertain'));
      }
    } finally {
      if (current === generation.current) setChecking(false);
    }
  }

  function next() {
    if (!mode) return;
    setStep('prepare');
    resetAcknowledgement();
    void checkSetup();
  }

  function back() {
    if (writeLock.current) return;
    generation.current++;
    setError('');
    setPrepared(undefined);
    if (step === 'meta') {
      setStep('prepare');
      void checkSetup();
    } else {
      setChecking(false);
      setDetails(null);
      resetAcknowledgement();
      setStep('choose');
    }
  }

  async function confirmPreparation() {
    if (!mode || !mayPrepare || checking || writeLock.current) return;
    if (needsConsent && (!consentReady || !acknowledged)) return;
    writeLock.current = true;
    setBusy(true);
    setError('');
    let phase: 'check' | 'consent' | 'publish' | 'meta' = 'check';
    try {
      const [info, latest] = await Promise.all([readSetup(tenantId, mode), status.refetch()]);
      setDetails(info);
      if (!latest.isSuccess || (!reconnectMode && latest.data.bound !== false) || !matchesBinding(info, reconnectMode)) {
        throw new SetupError('connectUncertain');
      }
      if (!latest.data.available || !info.modeReady) throw new SetupError('connectSetupBlocked');
      if (!info.consentCurrent || retryNotice) {
        phase = 'consent';
        if (!acknowledged || !consentReady) throw new SetupError('connectConsentRetry');
        await recordConsent(tenantId, true, acknowledged, {
          text: t.onboarding.consent.inboxDisclosure,
          locale,
        }, { linkAlreadyCurrent: info.consentCurrent });
        setRetryNotice(false);
        setDetails({ ...info, consentCurrent: true });
      }
      phase = 'check';
      if (!reconnectMode && info.isDraft) await saveMarketingPlanIntent(tenantId);
      if (!reconnectMode && info.publishRequired) {
        phase = 'publish';
        const receipt = await apiFetch<{ ok: boolean; provider_synced?: boolean; published_at?: string }>('/api/agents/me/publish', {
          method: 'POST', headers: info.headers,
        });
        // Local publication without a realtime provider is valid: require the
        // receipt (ok + published_at), not the provider hand-off.
        if (!receipt.ok || !receipt.published_at) throw new SetupError('connectPublishFailed');
        setDetails(previous => previous ? { ...previous, publishRequired: false } : null);
      }
      phase = 'meta';
      const stillUnbound = await status.refetch();
      if (!stillUnbound.isSuccess || (!reconnectMode && stillUnbound.data.bound !== false)) throw new SetupError('connectUncertain');
      if (!stillUnbound.data.available) throw new SetupError('connectSetupBlocked');
      const nextSession = await prepareMetaSignup(mode, { headers: info.headers, reconnect: !!reconnectMode });
      setPrepared(nextSession);
      setStep('meta');
    } catch (err) {
      const stale = err instanceof ApiError && err.status === 409 && err.detail.includes('consent_required');
      if (phase === 'consent' || stale) {
        if (phase === 'consent') setRetryNotice(true);
        resetAcknowledgement();
        await checkSetup();
        setError(label('connectConsentRetry'));
      } else if (err instanceof SetupError) setError(label(err.label));
      else if (phase === 'publish') setError(label('connectPublishFailed'));
      else if (phase === 'meta') setError(metaSignupError(metaSignupPublicError(err), locale));
      else setError(label('connectUncertain'));
    } finally {
      writeLock.current = false;
      setBusy(false);
    }
  }

  const modeLabel = mode === 'coexistence' ? label('modeCoexistenceBadge') : 'Cloud API Standard';
  const choose = step === 'choose';
  const readyToPrepare = mayPrepare && !checking && (!needsConsent || (consentReady && !!acknowledged));
  return (
    <Dialog open={open} onOpenChange={changeOpen}>
      <DialogTrigger asChild>
        <Button type="button" className="min-h-11 w-fit">{label(reconnectMode ? 'connectReconnectAction' : 'connectAction')}</Button>
      </DialogTrigger>
      <DialogContent
        data-testid="connect-whatsapp-dialog"
        overlayClassName="z-[var(--z-modal)]"
        className="z-[var(--z-modal)] flex w-[calc(100%-1.5rem)] max-w-[38rem] max-h-[calc(100dvh-1.5rem)] flex-col gap-0 overflow-hidden rounded-xl p-0"
        onOpenAutoFocus={event => { event.preventDefault(); title.current?.focus({ preventScroll: true }); }}
        onEscapeKeyDown={event => { if (writeLock.current) event.preventDefault(); }}
        onInteractOutside={event => event.preventDefault()}
      >
        <header className="flex shrink-0 items-center gap-3 border-b border-border px-4 py-3 pr-12 sm:px-6 sm:py-4 sm:pr-12">
          <div className="min-w-0 flex-1">
            <DialogTitle ref={title} tabIndex={-1} className="text-[1.15rem] leading-snug outline-none">
              {choose ? label('connectChoose') : step === 'prepare' ? label('connectPrepare') : label('connectOpen')}
            </DialogTitle>
            <DialogDescription className="mt-1">
              {choose ? label('connectChooseHint') : modeLabel}
            </DialogDescription>
          </div>
          {choose && <ConsoleIllustration kind="connect" className="w-16 sm:w-20"
            sizes="(min-width: 640px) 80px, 64px" />}
        </header>
        <div ref={panel} className="min-h-0 overflow-y-auto overscroll-contain px-4 py-4 sm:px-6">
          {choose ? (
            <fieldset className="space-y-2">
              <legend className="sr-only">{label('connectChoose')}</legend>
              {modeCopy.map(option => (
                <label key={option.value} className="flex cursor-pointer gap-3 rounded-lg border border-border p-3 transition-colors hover:bg-muted/40 has-checked:border-primary has-checked:bg-accent">
                  <input type="radio" name="whatsapp-connect-mode" value={option.value} checked={mode === option.value}
                    onChange={() => setMode(option.value)} className="mt-1 size-4 shrink-0 accent-primary" />
                  <span className="min-w-0 space-y-1.5">
                    <span className="flex flex-wrap items-center gap-x-2 gap-y-1 font-semibold">
                      {option.value === 'coexistence' ? label('modeCoexistenceBadge') : 'Cloud API Standard'}
                      {option.value === 'coexistence' && <span className="rounded-full border border-border bg-background px-2 py-0.5 text-[11px] font-medium text-muted-foreground">
                        {label('connectRecommended')}
                      </span>}
                    </span>
                    <span className="block text-[13px] leading-5 text-muted-foreground">{label(option.app)}</span>
                    <span className="block text-[13px] leading-5 text-muted-foreground">{label(option.calls)}</span>
                  </span>
                </label>
              ))}
            </fieldset>
          ) : step === 'prepare' ? (
            <div className="space-y-3">
              {checking && <p role="status" className="text-sm text-muted-foreground">{label('connectChecking')}</p>}
              {!checking && details && matchesBinding(details, reconnectMode) && !details.modeReady &&
                <p role="status" className="text-sm text-muted-foreground">{label('connectSetupBlocked')}</p>}
              {!checking && details && (!matchesBinding(details, reconnectMode) || (details.modeReady && !mayPrepare)) &&
                <p role="status" className="text-sm text-muted-foreground">{label('connectUncertain')}</p>}
              {mayPrepare && !reconnectMode && details.publishRequired && <p className="text-sm text-muted-foreground">{label('connectPublishHint')}</p>}
              {needsConsent
                ? <ConsentCard tenantId={tenantId} onReadyChange={setConsentReady} onSnapshotChange={setAcknowledged}
                    readOnly={!mayPrepare || checking || busy} recoveryNonce={recovery} flat />
                : <p className="text-sm text-muted-foreground">{label('connectConsentCurrent')}</p>}
              {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
            </div>
          ) : mode && prepared ? <MetaSignup mode={mode} prepared={prepared} compact reconnect={!!reconnectMode} /> : null}
        </div>
        <footer className="flex shrink-0 flex-wrap items-center justify-between gap-2 border-t border-border bg-card px-4 py-3 sm:px-6">
          <div className="flex flex-wrap gap-2">
            {(step === 'meta' || (step === 'prepare' && !reconnectMode)) &&
              <Button type="button" variant="outline" disabled={busy} onClick={back}>{label('connectBack')}</Button>}
            <Button type="button" variant="ghost" disabled={busy} onClick={() => changeOpen(false)}>{label('connectCancel')}</Button>
          </div>
          {choose ? <Button type="button" disabled={!mode} onClick={next}>{label('connectNext')}</Button>
            : step === 'prepare' && (checking || details && matchesBinding(details, reconnectMode)) ? (
              <Button type="button" disabled={!readyToPrepare || busy} onClick={() => void confirmPreparation()}>
                {busy ? label('connectPending') : label(needsConsent ? 'connectAgreePrepare' : 'connectPrepare')}
              </Button>
            ) : step === 'prepare' ? <Button type="button" variant="outline" onClick={() => void checkSetup()}>{label('retry')}</Button> : null}
        </footer>
      </DialogContent>
    </Dialog>
  );
}
