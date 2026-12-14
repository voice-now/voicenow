'use client';

import { useCallback, useEffect, useState } from 'react';
import { Button } from '@/components/ui/button';
import { useT } from '@/lib/i18n/use-t';
import {
  linkApp,
  problemFrom,
  registerWebhook,
  type OnboardingState,
  type PublicUrlReport,
  type WizardProblem,
} from '@/lib/onboarding';
import { CommandBlock, CopyValue, InlineProblem, StepFrame } from '@/components/onboarding/wizard-parts';

export function LinkScreen({
  total,
  onLinked,
}: {
  total: number;
  onLinked: (state: OnboardingState) => void;
}) {
  const { t } = useT();
  const w = t.onboarding.wizard.link;
  const [saving, setSaving] = useState(false);
  const [problem, setProblem] = useState<WizardProblem | null>(null);
  const [done, setDone] = useState(false);

  async function submit() {
    setProblem(null);
    setSaving(true);
    try {
      const state = await linkApp();
      setDone(true);
      onLinked(state);
    } catch (error) {
      setProblem(problemFrom(error));
    } finally {
      setSaving(false);
    }
  }

  return (
    <StepFrame
      step={4}
      total={total}
      title={w.title}
      lead={w.lead}
      footer={
        done ? null : (
          <Button type="button" className="h-10 px-4" loading={saving} disabled={saving} onClick={() => void submit()}>
            {saving ? w.saving : w.submit}
          </Button>
        )
      }
    >
      <div className="max-w-xl space-y-3">
        {done ? <p className="text-sm">{w.success}</p> : null}
        <InlineProblem problem={problem} />
      </div>
    </StepFrame>
  );
}

const BLOCKED_BODY: Record<string, keyof (typeof BLOCKED_COPY)> = {
  empty: 'emptyBody',
  local: 'localBody',
  not_https: 'notHttpsBody',
  unreachable: 'unreachableBody',
  rejected: 'rejectedBody',
  wrong_answer: 'wrongAnswerBody',
};

/** Keys of the dictionary section this map reads, kept in one place for the type. */
const BLOCKED_COPY = {
  emptyBody: '', localBody: '', notHttpsBody: '', unreachableBody: '',
  rejectedBody: '', wrongAnswerBody: '', blockedBody: '',
};

export function WebhookScreen({
  total,
  value,
  onRegistered,
  onSkip,
  initialReport = null,
}: {
  total: number;
  value: string;
  onRegistered: (state: OnboardingState) => void;
  onSkip: () => void;
  /** Test and preview seam: shows a known probe result without a live call. */
  initialReport?: PublicUrlReport | null;
}) {
  const { t } = useT();
  const w = t.onboarding.wizard.webhook;
  const [report, setReport] = useState<PublicUrlReport | null>(initialReport);
  const [saved, setSaved] = useState<OnboardingState | null>(null);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<WizardProblem | null>(null);

  const check = useCallback(async () => {
    setBusy(true);
    setProblem(null);
    try {
      const state = await registerWebhook();
      setSaved(state);
      setReport(state.public_url ?? { ok: Boolean(state.public_url_ok) });
      if (state.ok) onRegistered(state);
    } catch (error) {
      setProblem(problemFrom(error));
    } finally {
      setBusy(false);
    }
  }, [onRegistered]);

  useEffect(() => {
    if (initialReport) return;
    void check();
    // Run once when the step opens; "Check again" repeats it on purpose.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const blocked = report ? report.ok === false : false;
  const callback = report?.callback_url ?? '';
  const bodyKey = report?.reason ? BLOCKED_BODY[report.reason] : undefined;
  const body = bodyKey ? String(w[bodyKey]) : w.blockedBody;

  return (
    <StepFrame
      step={5}
      total={total}
      title={w.title}
      lead={w.lead}
      footer={
        blocked ? (
          <>
            <Button type="button" className="h-10 px-4" loading={busy} disabled={busy} onClick={() => void check()}>
              {busy ? w.checking : w.checkNow}
            </Button>
            <Button type="button" variant="outline" className="h-10 px-4" onClick={onSkip}>
              {w.skip}
            </Button>
          </>
        ) : null
      }
    >
      <div className="min-h-[180px] max-w-xl space-y-4">
        {busy && !report ? <p role="status" className="text-sm text-muted-foreground">{w.checking}</p> : null}

        {report?.ok ? (
          <div className="space-y-1">
            <p className="text-sm font-medium">{w.okTitle}</p>
            <p className="text-sm text-muted-foreground">{w.okBody.replace('{url}', report.url ?? '')}</p>
            <p className="text-sm">{saved?.ok ? w.success : null}</p>
            {callback ? <CopyValue label={w.callbackUrl} value={callback} /> : null}
            {value ? <CopyValue label={w.verifyToken} value={value} /> : null}
          </div>
        ) : null}

        {blocked ? (
          <div className="space-y-3">
            <div className="rounded-lg border border-warning/40 bg-warning-soft px-3 py-2">
              <p className="text-sm font-medium text-warning">{w.blockedTitle}</p>
              <p className="mt-1 text-sm text-muted-foreground">{body}</p>
            </div>
            <div className="space-y-1">
              <p className="text-sm font-medium">{w.cloudflaredTitle}</p>
              <p className="text-sm text-muted-foreground">{w.cloudflaredBody}</p>
              <CommandBlock command={w.cloudflaredCommand} />
            </div>
            <div className="space-y-1">
              <p className="text-sm font-medium">{w.tailscaleTitle}</p>
              <p className="text-sm text-muted-foreground">{w.tailscaleBody}</p>
              <CommandBlock command={w.tailscaleCommand} />
            </div>
            <div className="space-y-1">
              <p className="text-sm font-medium">{w.afterTitle}</p>
              <p className="text-sm text-muted-foreground">{w.afterBody}</p>
            </div>
            <p className="text-sm text-muted-foreground">{w.skipHint}</p>
          </div>
        ) : null}

        <InlineProblem problem={problem} />
      </div>
    </StepFrame>
  );
}
