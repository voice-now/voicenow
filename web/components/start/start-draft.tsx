'use client';

import { useEffect, useState } from 'react';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { Button } from '@/components/ui/button';
import { getSupabase } from '@/lib/supabase';
import { useT } from '@/lib/i18n/use-t';
import { hasCompletedStart, loadMyTenant, type StartTenant } from '@/lib/start/tenant';

type DraftState = { status: 'loading' | 'failed' | 'ready'; tenant: StartTenant | null };

export function useStartDraft(enabled: boolean, { redirectCompleted = false } = {}) {
  const router = useRouter();
  const [state, setState] = useState<DraftState>({ status: 'loading', tenant: null });
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    if (!enabled) return;
    let current = true;
    void (async () => {
      try {
        const { data, error } = await getSupabase().auth.getSession();
        if (!current) return;
        if (error) throw error;
        if (!data.session) {
          router.replace('/login');
          return;
        }
        const ownerId = data.session.user.id;
        const tenant = await loadMyTenant(ownerId);
        if (!current) return;
        if (redirectCompleted && tenant && await hasCompletedStart(tenant, ownerId)) {
          if (current) router.replace('/dashboard');
          return;
        }
        if (current) setState({ status: 'ready', tenant });
      } catch {
        if (current) setState({ status: 'failed', tenant: null });
      }
    })();
    return () => { current = false; };
  }, [attempt, enabled, redirectCompleted, router]);

  function retry() {
    setState({ status: 'loading', tenant: null });
    setAttempt(value => value + 1);
  }

  return { ...state, retry };
}

export function StartDraftNotice({ status, retry }: { status: DraftState['status']; retry: () => void }) {
  const { t } = useT();
  const copy = t.onboarding.start;
  return (
    <div className="space-y-2 text-sm text-muted-foreground">
      <p role={status === 'failed' ? 'alert' : 'status'}>
        {status === 'loading' ? copy.loadingDraft : status === 'failed' ? copy.draftUnavailable : copy.draftMissing}
      </p>
      {status === 'failed' && <Button variant="outline" onClick={retry}>{copy.retry}</Button>}
      {status === 'ready' && <Link href="/start" className="inline-flex min-h-11 items-center font-semibold text-primary hover:underline">
        {t.onboarding.connect.startSetup}
      </Link>}
    </div>
  );
}
