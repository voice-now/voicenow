'use client';

import { useCallback, useRef, useState } from 'react';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { StartShell } from '@/components/start/start-shell';
import { StartVoicePreview } from '@/components/start/start-voice-preview';
import { StartDraftNotice, useStartDraft } from '@/components/start/start-draft';
import { usePrelaunch } from '@/components/prelaunch-state';
import { ComingSoon } from '@/components/marketing/prelaunch';
import { getSupabase } from '@/lib/supabase';
import { testFlow } from '@/lib/flow/api';
import type { UjiResult } from '@/lib/flow/types';
import { useT } from '@/lib/i18n/use-t';

export default function StartPreviewPage() {
  const { t } = useT();
  const router = useRouter();
  const prelaunch = usePrelaunch();
  const draft = useStartDraft(!prelaunch);
  const copy = t.onboarding.start;
  const [input, setInput] = useState<string | null>(null);
  const [result, setResult] = useState<UjiResult | null>(null);
  const [testing, setTesting] = useState(false);
  const [saving, setSaving] = useState(false);
  const savingRef = useRef(false);
  const [consentConfirmed, setConsentConfirmed] = useState(false);
  const markConsentConfirmed = useCallback(() => setConsentConfirmed(true), []);
  const [error, setError] = useState('');
  const utterance = input ?? copy.previewExample;

  async function tryFlow() {
    if (testing || !utterance.trim()) return;
    setError('');
    setResult(null);
    setTesting(true);
    try {
      setResult(await testFlow([utterance.trim()]));
    } catch {
      setError(copy.previewError);
    } finally {
      setTesting(false);
    }
  }

  const tenantId = draft.tenant?.id;
  const continueToConsent = useCallback(async (forVoice = false) => {
    if (savingRef.current || !tenantId) return;
    if (!forVoice && consentConfirmed) {
      router.push('/dashboard');
      return;
    }
    savingRef.current = true;
    setError('');
    setSaving(true);
    try {
      const tenants = getSupabase().from('tenants');
      const { data, error: readError } = await tenants.select('agent_config').eq('id', tenantId).single();
      if (readError) throw readError;
      const { error: writeError } = await tenants
        .update({ agent_config: { ...(data.agent_config ?? {}), onboarding_step: 5 } })
        .eq('id', tenantId);
      if (writeError) throw writeError;
      router.push(forVoice ? '/start/consent?from=voice-preview' : '/start/consent');
    } catch {
      setError(copy.error);
    } finally {
      savingRef.current = false;
      setSaving(false);
    }
  }, [consentConfirmed, copy.error, router, tenantId]);
  const openVoiceConsent = useCallback(() => continueToConsent(true), [continueToConsent]);

  if (prelaunch) return <ComingSoon resume />;
  return (
    <StartShell stepLabel={copy.step3} title={copy.previewTitle} lead={copy.previewLead} footer={
      <>
        <Link href="/start/voice" className="inline-flex min-h-11 items-center text-sm text-muted-foreground hover:underline">
          {copy.back}
        </Link>
        <Button size="lg" data-testid="trial-next" loading={saving} disabled={!draft.tenant}
          onClick={() => void continueToConsent()}>
          {result || consentConfirmed ? copy.next : copy.previewSkip}
        </Button>
      </>
    }>
      {draft.tenant ? (
        <div className="space-y-4">
          <form data-testid="start-flow-preview" className="space-y-3" onSubmit={event => { event.preventDefault(); void tryFlow(); }}>
            <label htmlFor="start-preview-message" className="block text-sm font-medium">{copy.previewQuestion}</label>
            <Input id="start-preview-message" className="h-11" value={utterance} maxLength={500} onChange={event => setInput(event.target.value)} />
            <Button type="submit" size="lg" loading={testing} disabled={!utterance.trim()}>{copy.previewTry}</Button>
            {result && (
              <div className="space-y-2 rounded-lg border bg-muted/40 p-3 text-sm" role="status">
                <p className="font-medium">{copy.previewSpeaker}</p>
                <p>{result.greeting}</p>
                {result.turns?.map((turn, index) => turn.question ? <p key={index}>{turn.question}</p> : null)}
              </div>
            )}
            {error && <p className="text-sm text-destructive" role="alert">{error}</p>}
          </form>
          <StartVoicePreview onConsentRequired={openVoiceConsent} onConsentConfirmed={markConsentConfirmed} />
        </div>
      ) : <StartDraftNotice status={draft.status} retry={draft.retry} />}
    </StartShell>
  );
}
