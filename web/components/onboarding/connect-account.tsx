'use client';

import { useCallback, useEffect, useState } from 'react';
import { ExternalLink } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { useT } from '@/lib/i18n/use-t';
import {
  bindAccount,
  discoverAccounts,
  problemFrom,
  type Discovery,
  type OnboardingState,
  type WizardProblem,
} from '@/lib/onboarding';
import { Field, InlineProblem, StepFrame, useFieldId } from '@/components/onboarding/wizard-parts';

const WHATSAPP_MANAGER = 'https://business.facebook.com/wa/manage/phone-numbers/';

export function AccountScreen({
  total,
  onBound,
}: {
  total: number;
  onBound: (state: OnboardingState) => void;
}) {
  const { t } = useT();
  const w = t.onboarding.wizard.account;
  const wabaField = useFieldId('waba-id');
  const phoneField = useFieldId('phone-number-id');
  const [discovery, setDiscovery] = useState<Discovery | null>(null);
  const [loading, setLoading] = useState(true);
  const [waba, setWaba] = useState('');
  const [phone, setPhone] = useState('');
  const [problem, setProblem] = useState<WizardProblem | null>(null);
  const [saving, setSaving] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setProblem(null);
    try {
      const found = await discoverAccounts();
      setDiscovery(found);
      const preferred = found.matched_waba_id ?? found.candidates[0]?.waba_id ?? '';
      setWaba(preferred);
    } catch (error) {
      setProblem(problemFrom(error));
      setDiscovery({ ok: false, stage: 'token_verified', candidates: [], path: null, manual_required: true, matched_waba_id: null });
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  async function findWithNumber() {
    const value = phone.trim();
    if (!value) return;
    setLoading(true);
    setProblem(null);
    try {
      const found = await discoverAccounts(value);
      setDiscovery(found);
      if (found.matched_waba_id) setWaba(found.matched_waba_id);
    } catch (error) {
      setProblem(problemFrom(error));
    } finally {
      setLoading(false);
    }
  }

  async function submit() {
    setProblem(null);
    if (!waba.trim() || !phone.trim()) {
      setProblem({ message: w.manualHint, nextStep: w.phoneHint, kind: 'invalid_shape' });
      return;
    }
    setSaving(true);
    try {
      onBound(await bindAccount({ waba_id: waba.trim(), phone_number_id: phone.trim() }));
    } catch (error) {
      setProblem(problemFrom(error));
    } finally {
      setSaving(false);
    }
  }

  const candidates = discovery?.candidates ?? [];
  const manual = discovery?.manual_required ?? false;

  return (
    <StepFrame
      step={3}
      total={total}
      title={w.title}
      lead={w.lead}
      footer={
        <Button type="button" className="min-h-11" loading={saving} disabled={saving || loading} onClick={() => void submit()}>
          {saving ? w.saving : w.submit}
        </Button>
      }
    >
      <div className="max-w-xl space-y-5">
        {loading ? <p role="status" className="text-sm text-muted-foreground">{w.loading}</p> : null}

        {!loading && candidates.length ? (
          <fieldset className="space-y-2">
            <legend className="text-sm font-medium">{w.foundTitle}</legend>
            {candidates.map((candidate) => (
              <label
                key={candidate.waba_id}
                className="flex min-h-11 cursor-pointer items-center gap-3 rounded-md border border-[hsl(var(--border))] px-3 py-2 text-sm"
              >
                <input
                  type="radio"
                  name="waba"
                  value={candidate.waba_id}
                  checked={waba === candidate.waba_id}
                  onChange={() => setWaba(candidate.waba_id)}
                  className="size-4 accent-[hsl(var(--primary))]"
                />
                <span className="min-w-0">
                  <span className="block font-medium">{candidate.name || candidate.masked_id}</span>
                  <span className="block text-xs text-muted-foreground">{candidate.masked_id}</span>
                </span>
              </label>
            ))}
            {discovery?.path ? (
              <p className="text-xs text-muted-foreground">
                {w.foundVia.replace(
                  '{path}',
                  w.paths[discovery.path as keyof typeof w.paths] ?? discovery.path,
                )}
              </p>
            ) : null}
          </fieldset>
        ) : null}

        {!loading && manual ? (
          <div className="space-y-2">
            <p className="text-sm font-medium">{w.emptyTitle}</p>
            <p className="text-sm text-muted-foreground">{w.emptyBody}</p>
            <Field id={wabaField} label={w.manualLabel} hint={w.manualHint} value={waba} onChange={setWaba} inputMode="numeric" />
            <a
              href={WHATSAPP_MANAGER}
              target="_blank"
              rel="noreferrer"
              className="inline-flex min-h-11 items-center gap-1.5 text-sm font-medium text-primary hover:underline"
            >
              {w.openManager}
              <ExternalLink className="size-4" aria-hidden />
            </a>
          </div>
        ) : null}

        <div className="space-y-2">
          <Field id={phoneField} label={w.phoneLabel} hint={w.phoneHint} value={phone} onChange={setPhone} inputMode="numeric" />
          <Button type="button" variant="outline" className="min-h-11" disabled={loading || !phone.trim()} onClick={() => void findWithNumber()}>
            {w.findWithNumber}
          </Button>
        </div>
        <InlineProblem problem={problem} />
      </div>
    </StepFrame>
  );
}
