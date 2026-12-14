'use client';

import { useCallback, useEffect, useState } from 'react';
import Link from 'next/link';
import { Button } from '@/components/ui/button';
import { useT } from '@/lib/i18n/use-t';
import {
  problemFrom,
  proveInbound,
  registerNumber,
  type InboundProof,
  type OnboardingState,
  type WizardProblem,
} from '@/lib/onboarding';
import { Field, InlineProblem, StepFrame, useFieldId } from '@/components/onboarding/wizard-parts';

export function NumberScreen({
  total,
  onRegistered,
}: {
  total: number;
  onRegistered: (state: OnboardingState) => void;
}) {
  const { t } = useT();
  const w = t.onboarding.wizard.number;
  const pinField = useFieldId('pin');
  const [pin, setPin] = useState('');
  const [error, setError] = useState('');
  const [problem, setProblem] = useState<WizardProblem | null>(null);
  const [saving, setSaving] = useState(false);

  async function submit() {
    setProblem(null);
    setError('');
    if (!/^[0-9]{6}$/.test(pin)) {
      setError(w.invalidPin);
      document.getElementById(pinField)?.focus();
      return;
    }
    setSaving(true);
    try {
      const state = await registerNumber(pin);
      // The PIN is not needed again: drop it from memory as soon as Meta answers.
      setPin('');
      onRegistered(state);
    } catch (caught) {
      const parsed = problemFrom(caught);
      if (parsed.kind === 'invalid_pin') setError(parsed.message);
      else setProblem(parsed);
      setPin('');
    } finally {
      setSaving(false);
    }
  }

  return (
    <StepFrame
      step={6}
      total={total}
      title={w.title}
      lead={w.lead}
      footer={
        <Button type="button" className="h-10 px-4" loading={saving} disabled={saving} onClick={() => void submit()}>
          {saving ? w.saving : w.submit}
        </Button>
      }
    >
      <div className="max-w-sm space-y-4">
        <Field
          id={pinField}
          label={w.pinLabel}
          hint={w.pinHint}
          error={error}
          value={pin}
          onChange={(value) => setPin(value.replace(/[^0-9]/g, '').slice(0, 6))}
          type="password"
          inputMode="numeric"
          autoComplete="off"
        />
        <InlineProblem problem={problem} />
      </div>
    </StepFrame>
  );
}

const POLL_MS = 4000;

export function ProofScreen({
  total,
  number,
  initial,
  onReplied,
}: {
  total: number;
  number: string;
  initial?: InboundProof;
  onReplied?: (state: OnboardingState) => void;
}) {
  const { t } = useT();
  const w = t.onboarding.wizard.proof;
  const [proof, setProof] = useState<InboundProof | null>(initial ?? null);
  const [problem, setProblem] = useState<WizardProblem | null>(null);

  const read = useCallback(async () => {
    try {
      const state = await proveInbound();
      setProof(state.proof);
      setProblem(null);
      if (state.proof.replied) onReplied?.(state);
    } catch (error) {
      setProblem(problemFrom(error));
    }
  }, [onReplied]);

  useEffect(() => {
    void read();
    const timer = window.setInterval(() => {
      if (proof?.replied) return;
      void read();
    }, POLL_MS);
    return () => window.clearInterval(timer);
  }, [read, proof?.replied]);

  const stage = proof?.replied ? 'replied' : proof?.received ? 'received' : 'waiting';
  const title = stage === 'replied' ? w.replied : stage === 'received' ? w.received : w.waiting;
  const body = stage === 'replied' ? w.repliedBody : stage === 'received' ? w.receivedBody : w.waitingBody;

  return (
    <StepFrame
      step={7}
      total={total}
      title={w.title}
      lead={w.lead.replace('{number}', number)}
      footer={
        stage === 'replied' ? (
          <>
            <Button asChild className="h-10 px-4">
              <Link href="/inbox">{w.openInbox}</Link>
            </Button>
            <Button asChild variant="outline" className="h-10 px-4">
              <Link href="/dashboard">{w.openDashboard}</Link>
            </Button>
          </>
        ) : null
      }
    >
      <div className="max-w-xl space-y-2">
        <p className="text-sm font-medium">{title}</p>
        <p className="text-sm text-muted-foreground">{body}</p>
        {number ? <p className="text-xs text-muted-foreground">{number}</p> : null}
        <InlineProblem problem={problem} />
      </div>
    </StepFrame>
  );
}
