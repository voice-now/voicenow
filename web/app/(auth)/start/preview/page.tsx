'use client';

import { useCallback, useRef, useState } from 'react';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { StartShell } from '@/components/start/start-shell';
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
  const continueToConsent = useCallback(async () => {
    if (savingRef.current || !tenantId) return;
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
      router.push('/start/consent');
    } catch {
      setError(copy.error);
    } finally {
      savingRef.current = false;
      setSaving(false);
    }
  }, [copy.error, router, tenantId]);

  if (prelaunch) return <ComingSoon resume />;
  return (
    <StartShell stepLabel={copy.step3} title={copy.previewTitle} lead={copy.previewLead} footer={
      <>
        <Link href="/start/template" className="inline-flex min-h-11 items-center text-sm text-muted-foreground hover:underline">
          {copy.back}
        </Link>
        <Button size="lg" data-testid="trial-next" loading={saving} disabled={!draft.tenant}
          onClick={() => void continueToConsent()}>
          {result ? copy.next : copy.previewSkip}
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
        </div>
      ) : <StartDraftNotice status={draft.status} retry={draft.retry} />}
    </StartShell>
  );
}
