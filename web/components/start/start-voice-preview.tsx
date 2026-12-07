'use client';

import { useCallback, useEffect, useRef, useState } from 'react';
import Link from 'next/link';
import { Button } from '@/components/ui/button';
import { Phone } from 'lucide-react';
import { OrbCallCard } from '@/components/vn/orb-call-card';
import { useCallCtx } from '@/components/marketing/call-session-provider';
import { apiFetch } from '@/lib/api';
import { usePublishAgent } from '@/lib/queries';
import { useT } from '@/lib/i18n/use-t';

type PreviewStatus = {
  error: string | null;
  consent: boolean;
  remaining: number;
};

const browserCall = { preview: {} };

export function StartVoicePreview({
  onConsentRequired,
  onConsentConfirmed,
}: {
  onConsentRequired: () => Promise<void>;
  onConsentConfirmed: () => void;
}) {
  const { t } = useT();
  const copy = t.onboarding.start;
  const [status, setStatus] = useState<PreviewStatus>();
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [publishFailed, setPublishFailed] = useState(false);
  const pending = useRef(false);
  const resumed = useRef(false);
  const demoCall = useCallCtx();
  const publish = usePublishAgent();

  const readStatus = useCallback(async () => {
    const value = await apiFetch<PreviewStatus>('/api/agents/preview/status', { cache: 'no-store' });
    if (value.consent) onConsentConfirmed();
    setStatus(value);
    return value;
  }, [onConsentConfirmed]);

  const check = useCallback(async (openConsent: boolean) => {
    if (pending.current) return;
    pending.current = true;
    setBusy(true);
    setError('');
    try {
      const value = await readStatus();
      if (openConsent && value.error === 'preview_consent_required') await onConsentRequired();
    } catch {
      setError(copy.previewCallUnavailable);
    } finally {
      pending.current = false;
      setBusy(false);
    }
  }, [copy.previewCallUnavailable, onConsentRequired, readStatus]);

  useEffect(() => {
    if (resumed.current || new URLSearchParams(window.location.search).get('voice') !== '1') return;
    resumed.current = true;
    void check(false);
  }, [check]);

  async function publishPreview() {
    if (pending.current) return;
    pending.current = true;
    setBusy(true);
    setError('');
    setPublishFailed(false);
    try {
      await publish.mutateAsync();
      await readStatus();
    } catch {
      setError(copy.previewCallPublishError);
      setPublishFailed(true);
    } finally {
      pending.current = false;
      setBusy(false);
    }
  }

  const requirement = status?.error;
  const mayPublish = requirement === 'preview_publish_required';
  const ready = status && !requirement;
  const guidance = mayPublish ? copy.previewCallPublishLead
    : requirement === 'preview_consent_required' ? copy.previewCallConsentLead
    : requirement ? t.common.browserPreview[requirement as keyof typeof t.common.browserPreview] : null;

  return (
    <div className="space-y-3 border-t border-border pt-4" data-testid="start-voice-preview">
      {guidance && <p className="text-sm text-muted-foreground">{guidance}</p>}
      {ready ? (
        <OrbCallCard
          startParams={browserCall}
          testId="start-voice-orb"
          startLabel={copy.previewCallStart}
          hangupLabel={t.onboarding.trial.hangup}
          idleHint={copy.previewCallStart}
          onStart={() => {
            if (demoCall.state === 'connected' || demoCall.state === 'connecting') demoCall.hangup();
          }}
          onHangup={() => void check(false)}
        />
      ) : mayPublish ? (
        <Button size="lg" loading={busy} onClick={() => void publishPreview()}>
          {copy.previewCallPublish}
        </Button>
      ) : (
        <Button size="lg" variant="outline" loading={busy}
          onClick={() => void check(true)}>
          <Phone size={16} aria-hidden />
          {copy.previewCallAction}
        </Button>
      )}
      {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
      {publishFailed && <Link href="/start/voice" className="inline-flex min-h-11 items-center text-sm font-medium text-primary underline">
        {copy.voiceTitle}
      </Link>}
    </div>
  );
}
