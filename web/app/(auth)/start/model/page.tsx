'use client';

import { useCallback, useRef, useState } from 'react';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { ComingSoon } from '@/components/marketing/prelaunch';
import { usePrelaunch } from '@/components/prelaunch-state';
import { ModelMcpConnect } from '@/components/model/model-mcp-connect';
import { VoiceSetup } from '@/components/start/voice-setup';
import { ModelSettingsForm } from '@/components/model/model-settings-form';
import { StartDraftNotice, useStartDraft } from '@/components/start/start-draft';
import { StartShell } from '@/components/start/start-shell';
import { useT } from '@/lib/i18n/use-t';
import { markModelStep } from '@/lib/start/model';

/**
 * Step 3 of the first-run wizard: optional in-app AI model setup.
 *
 * The form always reaches this screen, including when the bundled local model
 * is already verified: the person sees the active model, can continue with it,
 * or deliberately opens Change model. The form itself is shared with Settings,
 * so both surfaces use one controller and one owner API client.
 *
 * "Skip for now" reaches the WhatsApp step without claiming AI is ready. A key
 * is component state only and is cleared after a save.
 */
export default function StartModelPage() {
  const { t } = useT();
  const router = useRouter();
  const prelaunch = usePrelaunch();
  const draft = useStartDraft(!prelaunch);
  const copy = t.onboarding.start;
  const tenantId = draft.tenant?.id;
  // Legacy consent "Back" links use ?edit=1 to reopen the form deliberately.
  const [forceEdit] = useState(() => (
    typeof window !== 'undefined' && new URLSearchParams(window.location.search).has('edit')
  ));
  const [advancing, setAdvancing] = useState(false);
  const advancingRef = useRef(false);

  const advance = useCallback(async () => {
    if (advancingRef.current) return;
    advancingRef.current = true;
    setAdvancing(true);
    if (tenantId) {
      // Progress is best-effort: a transient write must not trap the person
      // before the dashboard they are entitled to reach.
      await markModelStep(tenantId).catch(() => undefined);
    }
    router.push('/start/whatsapp');
  }, [router, tenantId]);

  if (prelaunch) return <ComingSoon resume />;

  return (
    <StartShell
      stepLabel={copy.stepModel}
      title={copy.modelTitle}
      footer={
        <Link href="/start/template"
          className="inline-flex min-h-11 items-center rounded-sm text-sm text-muted-foreground hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary">
          {copy.back}
        </Link>
      }
    >
      {draft.status !== 'ready' ? (
        <StartDraftNotice status={draft.status} retry={draft.retry} />
      ) : (
        <>
          <ModelSettingsForm
            variant="onboarding"
            forceEdit={forceEdit}
            onAdvance={advance}
            advancing={advancing}
          />
          <VoiceSetup />
          <ModelMcpConnect />
        </>
      )}
    </StartShell>
  );
}
