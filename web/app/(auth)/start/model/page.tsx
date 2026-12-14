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
import { cn } from '@/lib/utils';

/**
 * Step 3 of the first-run wizard: optional in-app AI model setup.
 *
 * The form always reaches this screen, including when the bundled local model
 * is already verified: the person sees the active model, can continue with it,
 * or deliberately opens Change model. The form itself is shared with Settings,
 * so both surfaces use one controller and one owner API client.
 *
 * On desktop the step is a two-column workspace: the chat/inbox model form on
 * the left, voice credentials and MCP setup behind one Clean Underline tab
 * strip on the right. Both tab panels stay mounted so half-typed credentials
 * and minted tokens survive a switch; only the inactive panel is hidden.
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
  const [panel, setPanel] = useState<'voice' | 'mcp'>('voice');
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
      wide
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
        <div className="grid gap-8 lg:grid-cols-[minmax(0,1.05fr)_minmax(0,0.95fr)] lg:items-start">
          <div className="min-w-0 space-y-4">
            <ModelSettingsForm
              variant="onboarding"
              forceEdit={forceEdit}
              onAdvance={advance}
              advancing={advancing}
            />
          </div>

          <div className="min-w-0 border-t border-border pt-6 lg:border-l lg:border-t-0 lg:pl-8 lg:pt-0">
            <div
              role="tablist"
              aria-label={`${copy.voice.title} · ${copy.mcp.title}`}
              className="flex items-center gap-2 overflow-x-auto border-b border-border"
            >
              <button
                type="button"
                role="tab"
                id="start-model-tab-voice"
                aria-selected={panel === 'voice'}
                aria-controls="start-model-panel-voice"
                onClick={() => setPanel('voice')}
                className={cn(
                  'whitespace-nowrap border-b-2 px-3 py-2.5 text-sm font-medium transition-colors',
                  'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2',
                  'active:opacity-80 disabled:pointer-events-none disabled:opacity-50',
                  panel === 'voice'
                    ? 'border-primary text-foreground'
                    : 'border-transparent text-muted-foreground hover:text-foreground',
                )}
              >
                {copy.voice.title}
              </button>
              <button
                type="button"
                role="tab"
                id="start-model-tab-mcp"
                aria-selected={panel === 'mcp'}
                aria-controls="start-model-panel-mcp"
                onClick={() => setPanel('mcp')}
                className={cn(
                  'whitespace-nowrap border-b-2 px-3 py-2.5 text-sm font-medium transition-colors',
                  'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2',
                  'active:opacity-80 disabled:pointer-events-none disabled:opacity-50',
                  panel === 'mcp'
                    ? 'border-primary text-foreground'
                    : 'border-transparent text-muted-foreground hover:text-foreground',
                )}
              >
                {copy.mcp.title}
              </button>
            </div>

            <div
              role="tabpanel"
              id="start-model-panel-voice"
              aria-labelledby="start-model-tab-voice"
              className={panel === 'voice' ? 'pt-5' : 'hidden'}
            >
              <VoiceSetup defaultOpen />
            </div>

            <div
              role="tabpanel"
              id="start-model-panel-mcp"
              aria-labelledby="start-model-tab-mcp"
              className={panel === 'mcp' ? 'pt-5' : 'hidden'}
            >
              <ModelMcpConnect defaultOpen />
            </div>
          </div>
        </div>
      )}
    </StartShell>
  );
}
