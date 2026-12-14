'use client';

import { useCallback, useRef } from 'react';
import { useRouter } from 'next/navigation';
import { ComingSoon } from '@/components/marketing/prelaunch';
import { usePrelaunch } from '@/components/prelaunch-state';
import { StartDraftNotice, useStartDraft } from '@/components/start/start-draft';
import { StartShell } from '@/components/start/start-shell';
import { StartModelWizard } from '@/components/start/model-wizard/start-model-wizard';
import { useT } from '@/lib/i18n/use-t';
import { markModelStep } from '@/lib/start/model';

/**
 * Step 3 of the first-run wizard: model LLM → Voice Call → MCP.
 *
 * The card is one white sheet on the shared StartShell canvas (56px brand bar,
 * the 1 2 [3] 4 progress chips and the three-layer teal wave backdrop). Inside
 * it, the three substeps stay mounted so a half-typed key or a minted token is
 * not lost when the person goes back to revise an earlier answer.
 *
 * Both "skip" and "finish" land on the WhatsApp step; only finish claims the
 * model was saved. Progress is best-effort: a transient write must not trap the
 * person before the dashboard they are entitled to reach.
 */
export default function StartModelPage() {
  const { t } = useT();
  const router = useRouter();
  const prelaunch = usePrelaunch();
  const draft = useStartDraft(!prelaunch);
  const copy = t.onboarding.start;
  const tenantId = draft.tenant?.id;
  const advancingRef = useRef(false);

  const advance = useCallback(async () => {
    if (advancingRef.current) return;
    advancingRef.current = true;
    if (tenantId) await markModelStep(tenantId).catch(() => undefined);
    router.push('/start/whatsapp');
  }, [router, tenantId]);

  if (prelaunch) return <ComingSoon resume />;

  return (
    <StartShell
      size="wide"
      activeStep={3}
      stepLabel={copy.modelWizard.eyebrow}
      title={copy.modelWizard.title}
    >
      {draft.status !== 'ready' ? (
        <StartDraftNotice status={draft.status} retry={draft.retry} />
      ) : (
        <StartModelWizard onSkip={advance} onFinish={advance} />
      )}
    </StartShell>
  );
}
