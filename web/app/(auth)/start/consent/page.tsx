'use client';

import { useEffect } from 'react';
import { useRouter } from 'next/navigation';
import { StartShell } from '@/components/start/start-shell';
import { getSupabase } from '@/lib/supabase';
import { useT } from '@/lib/i18n/use-t';
import { hasCompletedStart, loadMyTenant } from '@/lib/start/tenant';

/**
 * The old generic consent gate is retired.
 *
 * A self-hosted install reaches the dashboard after actual setup; WhatsApp and
 * AI Inbox keep their own scoped consent at the point where those integrations
 * are used. This URL stays as a safe landing for old bookmarks and in-flight
 * links: it writes nothing and resolves to the next honest step.
 *
 * The screen itself is a neutral redirect state. It must not borrow the model
 * step's title, lead or progress label: a consent URL that looks like the model
 * step misstates where the person is, even for the few milliseconds before the
 * router replaces the route.
 */
export default function StartConsentPage() {
  const { t } = useT();
  const router = useRouter();

  useEffect(() => {
    let cancelled = false;
    void (async () => {
      try {
        const { data: { session } } = await getSupabase().auth.getSession();
        if (cancelled) return;
        if (!session) {
          router.replace('/login');
          return;
        }
        const tenant = await loadMyTenant(session.user.id).catch(() => null);
        if (cancelled) return;
        router.replace(tenant && hasCompletedStart(tenant) ? '/dashboard' : tenant ? '/start/model' : '/start');
      } catch {
        // A failed session read must not strand an old link on a loading screen.
        if (!cancelled) router.replace('/start');
      }
    })();
    return () => { cancelled = true; };
  }, [router]);

  return (
    <StartShell
      title={t.onboarding.start.redirectTitle}
      lead={t.onboarding.start.redirectLead}
    >
      <p role="status" aria-live="polite" className="text-sm text-muted-foreground">
        {t.common.state.loading}
      </p>
    </StartShell>
  );
}
