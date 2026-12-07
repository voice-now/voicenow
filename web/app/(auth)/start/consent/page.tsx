'use client';

import Link from 'next/link';
import { useEffect, useRef, useState } from 'react';
import { useRouter } from 'next/navigation';
import { Button } from '@/components/ui/button';
import { StartShell } from '@/components/start/start-shell';
import ConsentCard, { recordConsent } from '@/components/onboarding/consent-card';
import { getSupabase } from '@/lib/supabase';
import { useT } from '@/lib/i18n/use-t';
import { loadMyTenant, type StartTenant } from '@/lib/start/tenant';
import type { AcknowledgedSnapshot } from '@/lib/policy';

/**
 * Fase 0, layar 2: satu consent gabungan.
 *
 * Satu checkbox/aksi mencatat dua bukti yang memang berbeda di backend:
 * `consents` (WhatsApp link) dan `ai_inbox_consent_evidence` (AI Inbox).
 * Tenant baru saja dibuat di layar sebelumnya, jadi consent sudah bisa
 * diikat ke tenant/owner yang tepat — bukan consent yatim sebelum akun ada.
 */
export default function StartConsentPage() {
  const { t, locale } = useT();
  const router = useRouter();
  const [tenant, setTenant] = useState<StartTenant | null>(null);
  const [ready, setReady] = useState(false);
  const [snapshot, setSnapshot] = useState<AcknowledgedSnapshot | null>(null);
  const [saving, setSaving] = useState(false);
  const savingRef = useRef(false);
  const [voiceReturn, setVoiceReturn] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    setVoiceReturn(new URLSearchParams(window.location.search).get('from') === 'voice-preview');
    let cancelled = false;
    (async () => {
      const { data: { session } } = await getSupabase().auth.getSession();
      if (cancelled) return;
      if (!session) {
        router.replace('/login');
        return;
      }
      const current = await loadMyTenant(session.user.id).catch(() => null);
      if (cancelled) return;
      if (!current) {
        router.replace('/start');
        return;
      }
      setTenant(current);
    })();
    return () => { cancelled = true; };
  }, [router]);

  async function agree(destination: '/dashboard' | '/agents/uji?mode=voice' | '/start/preview?voice=1') {
    if (!tenant || !ready || !snapshot || savingRef.current) return;
    savingRef.current = true;
    setError('');
    setSaving(true);
    try {
      await recordConsent(tenant.id, true, snapshot, {
        text: t.onboarding.consent.inboxDisclosure,
        locale: locale === 'en' ? 'en' : 'id',
      });
      router.push(destination);
    } catch (err) {
      console.error(err);
      setError(t.onboarding.start.consentError);
    } finally {
      savingRef.current = false;
      setSaving(false);
    }
  }

  return (
    <StartShell
      stepLabel={t.onboarding.start.stepConsent}
      wide
      title={t.onboarding.start.consentTitle}
      lead={t.onboarding.start.consentLead}
      footer={
        <>
          <Link href="/start/preview" className="text-sm text-[hsl(var(--muted-foreground))] hover:underline">
            {t.onboarding.start.consentBack}
          </Link>
          {!voiceReturn && <Button
            size="lg"
            variant="outline"
            disabled={!tenant || !ready || saving}
            onClick={() => void agree('/agents/uji?mode=voice')}
          >
            {t.onboarding.start.consentAgreeTest}
          </Button>}
          <Button
            size="lg"
            loading={saving}
            disabled={!tenant || !ready}
            onClick={() => void agree(voiceReturn ? '/start/preview?voice=1' : '/dashboard')}
            className="focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[hsl(var(--ring))]"
          >
            {saving ? t.onboarding.start.consentSaving : voiceReturn ? t.onboarding.start.consentAgreeVoice : t.onboarding.start.consentAgree}
          </Button>
        </>
      }
    >
      {tenant ? (
        <ConsentCard
          tenantId={tenant.id}
          onReadyChange={setReady}
          onSnapshotChange={setSnapshot}
          flat
        />
      ) : (
        <p role="status" className="text-sm text-[hsl(var(--muted-foreground))]">
          {t.onboarding.start.saving}
        </p>
      )}
      {error ? (
        <p role="alert" className="mt-4 rounded-md border border-[hsl(var(--destructive)/0.4)] bg-[hsl(var(--destructive)/0.05)] px-3 py-2 text-sm text-[hsl(var(--destructive))]">
          {error}
        </p>
      ) : null}
    </StartShell>
  );
}
